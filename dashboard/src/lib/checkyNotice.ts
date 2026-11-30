// What Checky notices on a page by himself (docs/adr/0302): the most notable box, the row in it that stands
// out and why, read from the marks the page sets. The page picks without a model; the sentence he says is
// written by a model from the box and that row (docs/adr/0305), and `noticeLine` is its fallback. The DOM is
// read inside `seeBox` only, so the tests run the pure part in Node.

import { NOTICE_LEADS } from "./checkyLines";

/** The tones a mark of the page states with data-checky-tone. */
export type CheckyTone = "worse" | "alert" | "better" | "same" | "new";
/** A red badge without a tone reads as "alert"; a yellow one as "warning". */
export type MarkTone = CheckyTone | "warning";

/** One mark in a box: its tone, its own words, and the lines of the row it stands in. */
export interface SeenMark {
  tone: MarkTone;
  /** The visible words of the mark: "worse", "against the goal", "usual 5 a day", "2". */
  word: string;
  /** The visible lines of the smallest row, list item or figure around the mark, the mark's words included. */
  row: readonly string[];
  /** No row around the mark: `row` is the whole box, and its title is the name. */
  whole: boolean;
  /** The group of comparable rows the row belongs to (the rows of one table body or list), an index into `SeenBox.groups`. */
  group?: number;
  /** Which row of the box the mark stands in: two marks of one row count once. */
  rowId?: number;
  /** The header of the table column the mark stands in ("Findings"), else "". */
  column?: string;
  /** The cells of a table row with their headers ("Module: exam", "Findings: 8"), for the model. */
  fields?: readonly string[];
}

export interface SeenBox {
  title: string;
  /** The top edge on the page, for ties: the box higher up wins. */
  top: number;
  marks: readonly SeenMark[];
  /** How many comparable rows each group of the box has. */
  groups?: readonly number[];
}

/** What he noticed: the box, the fallback sentence, and the row and its reason as the model gets them. */
export interface Notable {
  index: number;
  /** The sentence without a model, from the words of the row: said when the model line fails. */
  line: string;
  /** The row that stands out and why, for the model ("Row: ...\nWhy it stands out: ..."). */
  notable: string;
}

/** How much a mark calls for attention. better and same never do. */
const WEIGHT: Record<MarkTone, number> = { worse: 5, alert: 4, new: 4, warning: 2, better: 0, same: 0 };
/** The top of a ranking that stands out: above a warning, below a value marked worse or red. */
const TOP_WEIGHT = 3;
/** A group needs this many rows before a mark on most of them is ordinary, or its largest value a ranking. */
const MIN_ROWS = 4;
/** The top of a ranking stands out when it is alone at the top and at least this many times the middle value. */
const TOP_FACTOR = 2;
/** A value marked worse and something new stay notable however many rows carry them. */
const ALWAYS = new Set<MarkTone>(["worse", "new"]);
/** The longest sentence he says unasked, in characters. */
const MAX_LINE = 200;
/** The longest name he quotes, in characters. A row title longer than this is cut at a word. */
const MAX_NAME = 90;
/** The longest row the model gets, in characters (the command takes 600 for row and reason). */
const MAX_ROW = 400;
/** Lines that are controls, not content (the same idea as CONTROL in checkyBoxes.ts). */
const CONTROL = /^(source note|details|evidence|fit to view|reset|(open|show|see) .+)$/i;

function clean(text: string): string {
  // No em dash in anything he says; the arrows of a link or a step are no words.
  return text
    .replace(/\s*\u2014\s*/g, ", ")
    .replace(/[›»→↗]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

const words = (text: string) => (text ? text.split(" ").length : 0);
const hasLetter = (text: string) => /\p{L}/u.test(text);

/** A short line that is a measured value: "6", "3 of 7", "14%", "$0.17". */
function isValue(line: string): boolean {
  return /^[~<>≈+\-−$€£]?\d/.test(line) && words(line) <= 5;
}

/** The number a mark starts with ("2 violations" is 2), or null. */
function leadingNumber(word: string): number | null {
  const match = /^[~<>≈+]?(\d[\d,]*(\.\d+)?)/.exec(word);
  return match?.[1] ? Number(match[1].replace(/,/g, "")) : null;
}

/** The tone a mark counts with: a red badge whose word is "worse" says worse. */
function toneOf(mark: SeenMark): MarkTone {
  const word = clean(mark.word).toLowerCase();
  return (mark.tone === "alert" || mark.tone === "warning") && word === "worse" ? "worse" : mark.tone;
}

/**
 * How much a mark calls for attention, 0 for none. A mark that counts zero ("0 worse") or only a bare
 * number in red says nothing he could put into words, and "new" counts only above zero.
 */
export function markWeight(mark: SeenMark): number {
  const tone = toneOf(mark);
  const weight = WEIGHT[tone] ?? 0;
  if (weight === 0) return 0;
  const word = clean(mark.word);
  const count = leadingNumber(word);
  if (tone === "new") return count !== null && count > 0 ? weight : 0;
  if (count === 0) return 0;
  if ((tone === "alert" || tone === "warning") && !hasLetter(word)) return 0;
  return weight;
}

function withoutStop(text: string): string {
  return text.replace(/[.;,:]+$/, "");
}

function cut(text: string, max: number): string {
  if (text.length <= max) return text;
  const head = text.slice(0, max - 1);
  return `${head.slice(0, Math.max(head.lastIndexOf(" "), 1)).replace(/[\s,;:]+$/, "")}…`;
}

/**
 * The name of the row: its first line with words that is no value and no control, without its unit
 * ("Rule violations · per 1,000 lines"). A unit "per ..." is kept for the values, which mean little without it.
 */
function nameOf(lines: readonly string[], title: string, whole: boolean): { name: string; per: string } {
  const name = clean(title);
  if (whole && name) return { name, per: "" };
  const label = lines.find((line) => hasLetter(line) && !isValue(line) && line.toLowerCase() !== name.toLowerCase());
  const [own = "", unit = ""] = label ? label.split(" · ") : [];
  return { name: cut(withoutStop(own) || name, MAX_NAME), per: /^per \S/.test(unit) ? withoutStop(unit) : "" };
}

/** Why a mark stands out beyond its own words: the top of a ranking, or a mark only a few rows carry. */
export type Standing =
  | { kind: "top"; column: string; value: number; next: number; median: number; rows: number }
  | { kind: "rare"; count: number; rows: number }
  | { kind: "mark" };

/** The parts of a row a sentence is made of: its name, its values and a step between two of them. */
function partsOf(title: string, mark: SeenMark) {
  const word = clean(mark.word);
  const lines = mark.row.map(clean).filter((line) => line !== "" && line !== word && !CONTROL.test(line));
  const { name, per } = nameOf(lines, title, mark.whole);
  const values = lines.filter(isValue);
  // A step reads as two values next to each other (the ledger, a slope): "0%" then "14%".
  const pair = lines.findIndex((entry, index) => isValue(entry) && isValue(lines[index + 1] ?? ""));
  // A name that says the step already ("became a hotspot: 0.41 to 0.93") is not followed by it again.
  const at = pair >= 0 && !(name.includes(lines[pair] ?? "") && name.includes(lines[pair + 1] ?? "")) ? pair : -1;
  const step = at >= 0 ? `${lines[at]} to ${lines[at + 1]}${per ? ` ${per}` : ""}` : "";
  return { word, name, values, step };
}

const finish = (said: string) => {
  const line = cut(said, MAX_LINE);
  return /[.!?…]$/.test(line) ? line : `${line}.`;
};

/**
 * The one sentence for a mark, only from the words of its row and box:
 * 'Heads up: "Modules inside a cycle" got worse, 0% to 14%.' The model line replaces it when one comes.
 */
export function noticeLine(title: string, mark: SeenMark, standing: Standing = { kind: "mark" }): string {
  const tone = toneOf(mark);
  const { word, name, values, step } = partsOf(title, mark);
  const who = name ? `"${name}"` : "this";
  if (standing.kind === "top") {
    const what = standing.column ? standing.column.toLowerCase() : "of this";
    return finish(`${NOTICE_LEADS.top} ${who} has the most ${what} here, ${word}, where the middle of the ${standing.rows} rows has ${standing.median}`);
  }
  const lead = NOTICE_LEADS[tone === "better" || tone === "same" ? "warning" : tone];
  if (standing.kind === "rare" && tone !== "worse" && tone !== "new") {
    const mark = `"${withoutStop(word)}"`;
    return finish(
      standing.count === 1
        ? `${lead} ${who} is the only one of the ${standing.rows} rows here marked ${mark}`
        : `${lead} only ${standing.count} of the ${standing.rows} rows here are marked ${mark}, and ${who} is one of them`,
    );
  }
  let said: string;
  if (tone === "worse") {
    said = `${lead} ${who} got worse${step ? `, ${step}` : ""}`;
  } else if (tone === "new") {
    said = `${lead} ${who} is at ${word}`;
  } else if (/^usual\b/i.test(word) && values[0]) {
    // A number marked against its usual value: "is at 12, usual 5 a day".
    said = `${lead} ${who} is at ${values[0]}, ${word}`;
  } else if (words(word) >= 4) {
    said = `${lead} ${who}: ${withoutStop(word)}`;
  } else if (words(word) >= 2 || /\d/.test(word)) {
    said = `${lead} ${who}, ${word}`;
  } else {
    said = `${lead} ${who} is marked "${word}"`;
  }
  return finish(said);
}

/** Why the row stands out, in plain words for the model, with the number that makes the point. */
function reasonOf(title: string, mark: SeenMark, standing: Standing): string {
  const tone = toneOf(mark);
  const { word, values, step } = partsOf(title, mark);
  if (standing.kind === "top") {
    return `It has the highest ${standing.column || "value"} of the ${standing.rows} rows, ${standing.value}; the next row has ${standing.next}, the middle row ${standing.median}.`;
  }
  if (tone === "worse") return `It is marked worse${step ? `: ${step}` : ""}.`;
  if (tone === "new") return `It is marked new: ${word}.`;
  const rare =
    standing.kind !== "rare" ? "" : standing.count === 1 ? ` It is the only one of the ${standing.rows} rows with this mark.` : ` Only ${standing.count} of the ${standing.rows} rows carry this mark.`;
  if (/^usual\b/i.test(word) && values[0]) return `It is at ${values[0]}, ${word}.${rare}`;
  return `It is marked "${withoutStop(word)}"${tone === "alert" ? " in red" : ""}.${rare}`;
}

/** The row as the model gets it: the cells with their headers, else the lines of the row. */
function rowText(title: string, mark: SeenMark): string {
  const parts = mark.fields?.length ? mark.fields.map(clean) : mark.row.map(clean).filter((line) => line !== "" && !CONTROL.test(line));
  const text = cut(parts.join(" · "), MAX_ROW);
  return mark.whole ? `the whole box "${clean(title)}"${text ? `: ${text}` : ""}` : text;
}

/** What a mark says, with its numbers as "#": "cycle 2" and "cycle 1" are one kind of mark. */
const patternOf = (mark: SeenMark) => `${toneOf(mark)}\u0000${clean(mark.word).toLowerCase().replace(/\d[\d,.]*/g, "#")}`;

/** The middle of some values: the lower one of the two in the middle for an even count. */
function median(values: readonly number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.floor((sorted.length - 1) / 2)] ?? 0;
}

/**
 * How each mark of a box stands among the comparable rows: ordinary (on more than half of at least MIN_ROWS
 * rows, or of the boxes of the page), the top of a ranking (a bare number alone at the top of its column, at
 * least TOP_FACTOR times the middle value), rare (a mark on at most half of them), or only its own words.
 */
function standings(box: SeenBox, onBoxes: ReadonlyMap<string, number>, boxCount: number): Array<Standing | null> {
  const groups = box.groups ?? [];
  const carriers = new Map<string, Set<number>>();
  const columns = new Map<string, Array<{ at: number; value: number }>>();
  for (const [at, mark] of box.marks.entries()) {
    const group = mark.group ?? -1;
    if (group < 0 || mark.whole) continue;
    const key = `${group}\u0000${patternOf(mark)}`;
    const rows = carriers.get(key) ?? new Set<number>();
    rows.add(mark.rowId ?? at);
    carriers.set(key, rows);
    const value = leadingNumber(clean(mark.word));
    if (mark.column && value !== null && !hasLetter(clean(mark.word))) {
      const column = `${group}\u0000${mark.column}`;
      columns.set(column, [...(columns.get(column) ?? []), { at, value }]);
    }
  }
  const tops = new Map<number, Standing>();
  for (const [key, entries] of columns) {
    if (entries.length < MIN_ROWS) continue;
    const sorted = [...entries].sort((a, b) => b.value - a.value);
    const [first, second] = sorted;
    const middle = median(entries.map((entry) => entry.value));
    if (!first || !second || first.value <= second.value || first.value < TOP_FACTOR * middle || first.value <= 0) continue;
    const column = key.split("\u0000")[1] ?? "";
    tops.set(first.at, { kind: "top", column, value: first.value, next: second.value, median: middle, rows: entries.length });
  }
  return box.marks.map((mark, at) => {
    const top = tops.get(at);
    if (top && toneOf(mark) !== "better") return top;
    const tone = toneOf(mark);
    if (ALWAYS.has(tone)) return { kind: "mark" };
    const pattern = patternOf(mark);
    // A label most boxes of the page carry is the page's way of showing things.
    if (boxCount >= MIN_ROWS && (onBoxes.get(pattern) ?? 0) * 2 > boxCount) return null;
    const group = mark.group ?? -1;
    const rows = group >= 0 && !mark.whole ? (groups[group] ?? 0) : 0;
    if (rows < MIN_ROWS) return { kind: "mark" };
    const count = carriers.get(`${group}\u0000${pattern}`)?.size ?? 0;
    // "cycle 2" on 64 of 68 modules is the normal state of this page, not something to point at.
    if (count * 2 > rows) return null;
    return { kind: "rare", count, rows };
  });
}

/**
 * The most notable box: the one with the heaviest mark, the box higher on the page on a tie, and the first
 * such mark in it. A mark most comparable rows carry weighs nothing; the top of a ranking that stands out
 * weighs TOP_WEIGHT. null when nothing on the page calls for attention: then he says nothing.
 */
export function pickNotable(boxes: readonly SeenBox[]): Notable | null {
  // On how many boxes of the page each kind of mark stands.
  const onBoxes = new Map<string, number>();
  for (const box of boxes) for (const pattern of new Set(box.marks.map(patternOf))) onBoxes.set(pattern, (onBoxes.get(pattern) ?? 0) + 1);
  let best: { index: number; weight: number; top: number; mark: SeenMark; standing: Standing } | null = null;
  for (const [index, box] of boxes.entries()) {
    const stand = standings(box, onBoxes, boxes.length);
    for (const [at, mark] of box.marks.entries()) {
      const standing = stand[at];
      if (!standing) continue;
      const weight = standing.kind === "top" ? Math.max(TOP_WEIGHT, markWeight(mark)) : markWeight(mark);
      if (weight === 0) continue;
      if (!best || weight > best.weight || (weight === best.weight && box.top < best.top)) best = { index, weight, top: box.top, mark, standing };
    }
  }
  if (!best) return null;
  const title = boxes[best.index]?.title ?? "";
  const notable = `Row: ${rowText(title, best.mark)}\nWhy it stands out: ${reasonOf(title, best.mark, best.standing)}`;
  return { index: best.index, line: noticeLine(title, best.mark, best.standing), notable };
}

// ---- the page ------------------------------------------------------------------------------------

/** The marks of a page: a stated tone, or a red or yellow badge. */
const MARKS =
  '[data-checky-tone], [data-slot="badge"][data-variant="danger"], [data-slot="badge"][data-variant="destructive"], [data-slot="badge"][data-variant="warning"]';
/** What counts as the row of a mark: a table row, a list item, a figure, or a part a page names. */
const ROWS = '[role="row"], tr, li, dl, [data-checky-row]';
const TONES = new Set<string>(["worse", "alert", "better", "same", "new"]);
/** Controls and text no reader sees: their words are no content of a row. */
const SKIP = 'button, select, input, textarea, label, output, [role="button"], [role="tab"], [role="slider"], .sr-only, [aria-hidden="true"]';
/**
 * The most marks and text nodes read per box. Every mark of a table is read, so a share or a ranking counts
 * the whole column: the module map of Artemis has 68 rows with two marks each.
 */
const MAX_MARKS = 400;
const MAX_NODES = 300;

/**
 * Whether the reader sees the element. A closed <details> keeps the boxes of its content in Chrome
 * (content-visibility), so the client rects alone would count it.
 */
const visible = (element: Element) =>
  element.getClientRects().length > 0 && (typeof element.checkVisibility !== "function" || element.checkVisibility({ visibilityProperty: true }));

/** The visible lines of an element, one per block, flex item or drawing text. */
function readLines(root: Element): string[] {
  const lines: string[] = [];
  let block: Element | null = null;
  let line = "";
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let read = 0, node = walker.nextNode(); node && read < MAX_NODES; read += 1, node = walker.nextNode()) {
    const parent = node.parentElement;
    const text = node.textContent ?? "";
    if (!parent || text.trim() === "" || !visible(parent) || parent.closest(SKIP)) continue;
    let owner: Element = root;
    for (let at: Element | null = parent; at && at !== root; at = at.parentElement) {
      if (at instanceof SVGElement || !getComputedStyle(at).display.startsWith("inline")) {
        owner = at;
        break;
      }
    }
    if (owner !== block) {
      lines.push(line);
      line = "";
      block = owner;
    }
    line += text;
  }
  lines.push(line);
  return lines.map(clean).filter(Boolean);
}

function toneOfElement(element: HTMLElement): MarkTone | null {
  const stated = element.dataset.checkyTone;
  if (stated !== undefined) return TONES.has(stated) ? (stated as CheckyTone) : null;
  const variant = element.dataset.variant;
  return variant === "warning" ? "warning" : variant === "danger" || variant === "destructive" ? "alert" : null;
}

/** The header of the table column a cell stands in, "" outside a table. */
function columnOf(element: HTMLElement): string {
  const cell = element.closest<HTMLTableCellElement>("td, th");
  const head = cell?.closest("table")?.tHead?.rows[0];
  return cell && head ? clean(head.cells[cell.cellIndex]?.textContent ?? "") : "";
}

/** The cells of a table row with their headers ("Findings: 8"); empty for other rows. */
function fieldsOf(row: Element): string[] {
  if (!(row instanceof HTMLTableRowElement)) return [];
  const head = row.closest("table")?.tHead?.rows[0];
  return Array.from(row.cells)
    .map((cell, at) => {
      const text = clean(cell.textContent ?? "");
      const header = clean(head?.cells[at]?.textContent ?? "");
      return text ? (header ? `${header}: ${text}` : text) : "";
    })
    .filter(Boolean);
}

/**
 * What Checky sees in a box: its title, its top edge on the page, and its visible marks with their rows.
 * The rows of one table body or list are comparable: they count together for a share or a ranking.
 */
export function seeBox(box: HTMLElement, title: string): SeenBox {
  const marks: SeenMark[] = [];
  // Read once: several marks without a row of their own share the lines of the box, two marks of a row its lines.
  let boxLines: string[] | null = null;
  const rows = new Map<Element, { id: number; group: number; lines: string[]; fields: string[] }>();
  const groupOf = new Map<Element, number>();
  const groups: number[] = [];
  for (const element of Array.from(box.querySelectorAll<HTMLElement>(MARKS)).slice(0, MAX_MARKS)) {
    const tone = toneOfElement(element);
    // A mark in a closed fold or a hidden tab has no boxes: the reader does not see it.
    const word = clean(element.innerText || "");
    if (!tone || !word || !visible(element)) continue;
    const row = element.parentElement?.closest(ROWS);
    const inside = row && row !== box && box.contains(row) ? row : null;
    if (!inside) {
      marks.push({ tone, word, row: (boxLines ??= readLines(box)), whole: true });
      continue;
    }
    let seen = rows.get(inside);
    if (!seen) {
      const parent = inside.parentElement;
      let group = parent ? groupOf.get(parent) : undefined;
      if (parent && group === undefined) {
        // The rows beside it of the same kind: a table body, the items of one list.
        group = groups.push(Array.from(parent.children).filter((child) => child.tagName === inside.tagName && child.matches(ROWS) && visible(child)).length) - 1;
        groupOf.set(parent, group);
      }
      seen = { id: rows.size, group: group ?? -1, lines: readLines(inside), fields: fieldsOf(inside) };
      rows.set(inside, seen);
    }
    marks.push({ tone, word, row: seen.lines, whole: false, group: seen.group, rowId: seen.id, column: columnOf(element), fields: seen.fields });
  }
  return { title, top: box.getBoundingClientRect().top + window.scrollY, marks, groups };
}
