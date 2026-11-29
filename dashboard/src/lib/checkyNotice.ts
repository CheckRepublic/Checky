// What Checky notices on a page by himself (docs/adr/0302): the most notable box and one sentence about it,
// read from the marks the page sets, without a model. The DOM is read inside `seeBox` only, so the tests
// run the pure part in Node.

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
  /**
   * The title of the box inside the box that carries the mark: the card "New bug reports" in the row of key
   * figures. He stands at that card and talks about it (docs/adr/0324). Not set when the mark is in no inner box.
   */
  inner?: string;
}

export interface SeenBox {
  title: string;
  /** The top edge on the page, for ties: the box higher up wins. */
  top: number;
  marks: readonly SeenMark[];
}

/** How much a mark calls for attention. better and same never do. */
const WEIGHT: Record<MarkTone, number> = { worse: 5, alert: 4, new: 4, warning: 2, better: 0, same: 0 };
/** The longest sentence he says unasked, in characters. */
const MAX_LINE = 200;
/** The longest name he quotes, in characters. A row title longer than this is cut at a word. */
const MAX_NAME = 90;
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

/**
 * The one sentence for a mark, only from the words of its row and box:
 * 'Heads up: "Modules inside a cycle" got worse, 0% to 14%.'
 */
export function noticeLine(title: string, mark: SeenMark): string {
  const tone = toneOf(mark);
  const word = clean(mark.word);
  const lines = mark.row.map(clean).filter((line) => line !== "" && line !== word && !CONTROL.test(line));
  const { name, per } = nameOf(lines, title, mark.whole);
  const who = name ? `"${name}"` : "this";
  const values = lines.filter(isValue);
  // A step reads as two values next to each other (the ledger, a slope): "0%" then "14%".
  const pair = lines.findIndex((entry, index) => isValue(entry) && isValue(lines[index + 1] ?? ""));
  // A name that says the step already ("became a hotspot: 0.41 to 0.93") is not followed by it again.
  const at = pair >= 0 && !(name.includes(lines[pair] ?? "") && name.includes(lines[pair + 1] ?? "")) ? pair : -1;
  const lead = NOTICE_LEADS[tone === "better" || tone === "same" ? "warning" : tone];
  let said: string;
  if (tone === "worse") {
    said = `${lead} ${who} got worse${at >= 0 ? `, ${lines[at]} to ${lines[at + 1]}${per ? ` ${per}` : ""}` : ""}`;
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
  const line = cut(said, MAX_LINE);
  return /[.!?…]$/.test(line) ? line : `${line}.`;
}

/**
 * The most notable box: the one with the heaviest mark, the box higher on the page on a tie, and the first
 * such mark in it. `mark` is that mark: when it stands in a box inside the box (`inner`), the sentence names
 * that inner box, and `homeOf(mark)` is where he stands. null when nothing on the page calls for attention:
 * then he says nothing.
 */
/** A label with its numbers taken out: "cycle 2" and "cycle 5" are the same kind of label. */
function labelKind(mark: SeenMark): string {
  return clean(mark.word).toLowerCase().replace(/\d+([.,]\d+)?/g, "#");
}

/**
 * The labels most marked rows of a box carry: their normal state, not news. On Artemis 64 of 68 modules carry
 * a "cycle N" badge, so one of them is nothing a colleague would point at. A stated change (worse, new) always counts.
 */
function ordinaryLabels(box: SeenBox): Set<string> {
  const counts = new Map<string, number>();
  for (const mark of box.marks) {
    const tone = toneOf(mark);
    if (tone !== "alert" && tone !== "warning") continue;
    const kind = labelKind(mark);
    counts.set(kind, (counts.get(kind) ?? 0) + 1);
  }
  return new Set([...counts].filter(([, count]) => count >= 3 && count * 2 > box.marks.length).map(([kind]) => kind));
}

export function pickNotable(boxes: readonly SeenBox[]): { index: number; line: string; mark: SeenMark } | null {
  let best: { index: number; weight: number; top: number; mark: SeenMark } | null = null;
  for (const [index, box] of boxes.entries()) {
    const ordinary = ordinaryLabels(box);
    for (const mark of box.marks) {
      const tone = toneOf(mark);
      if ((tone === "alert" || tone === "warning") && ordinary.has(labelKind(mark))) continue;
      const weight = markWeight(mark);
      if (weight === 0) continue;
      if (!best || weight > best.weight || (weight === best.weight && box.top < best.top)) best = { index, weight, top: box.top, mark };
    }
  }
  return best ? { index: best.index, line: noticeLine(best.mark.inner ?? boxes[best.index]?.title ?? "", best.mark), mark: best.mark } : null;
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
/** The most marks and text nodes read per box: a big table has hundreds. */
const MAX_MARKS = 60;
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

/** What counts as a box (BOXES of checkyBoxes.ts). A mark can stand in a box inside the box he looks at. */
const BOXES = "[data-checky-box], [data-checky-target]";

/** The inner box of each mark that stands in one: where he walks to for it. */
const homes = new WeakMap<SeenMark, HTMLElement>();

/** The box inside the seen box that carries this mark, or null when the mark stands in the box itself. */
export function homeOf(mark: SeenMark): HTMLElement | null {
  return homes.get(mark) ?? null;
}

/**
 * What Checky sees in a box: its title, its top edge on the page, and its visible marks with their rows.
 * `titleOf` names a box inside the box (boxTitle of checkyBoxes.ts): a mark in a card of a row of cards
 * belongs to that card, so its row is read inside the card and `inner` is the card's title.
 */
export function seeBox(box: HTMLElement, title: string, titleOf?: (inner: HTMLElement) => string): SeenBox {
  const marks: SeenMark[] = [];
  // Read once per box: several marks without a row of their own share the lines of their box.
  const boxLines = new Map<HTMLElement, string[]>();
  const linesOf = (root: HTMLElement) => boxLines.get(root) ?? boxLines.set(root, readLines(root)).get(root)!;
  for (const element of Array.from(box.querySelectorAll<HTMLElement>(MARKS)).slice(0, MAX_MARKS)) {
    const tone = toneOfElement(element);
    // A mark in a closed fold or a hidden tab has no boxes: the reader does not see it.
    const word = clean(element.innerText || "");
    if (!tone || !word || !visible(element)) continue;
    const closest = titleOf ? element.closest<HTMLElement>(BOXES) : null;
    const innerTitle = closest && closest !== box && box.contains(closest) ? titleOf!(closest) : "";
    const home = innerTitle && closest ? closest : box;
    const row = element.parentElement?.closest(ROWS);
    const inside = row && row !== home && home.contains(row) ? row : null;
    const mark: SeenMark = { tone, word, row: inside ? readLines(inside) : linesOf(home), whole: inside === null, ...(home !== box ? { inner: innerTitle } : {}) };
    if (home !== box) homes.set(mark, home);
    marks.push(mark);
  }
  return { title, top: box.getBoundingClientRect().top + window.scrollY, marks };
}
