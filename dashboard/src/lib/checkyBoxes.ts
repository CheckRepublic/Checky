// The boxes of a page as Checky knows them: their titles, the one sentence he says about each, and
// the order he walks them in (docs/adr/0287). The DOM is read inside the functions only, and nothing is
// imported, so the tests run the pure helpers in Node.

/**
 * What counts as a box: a titled panel (Panel sets data-checky-box) and every named target of a page.
 * Must stay the same as BOX_SELECTOR of components/checky/stage.ts.
 */
const BOXES = "[data-checky-box], [data-checky-target]";

/** What he says at a box whose text gives him nothing. */
const NOTHING = "Right here.";
/** The most a line may be long, in characters. Longer facts are cut at a word. */
const MAX_LINE = 200;
/** The most box text the agent gets as context, in characters. */
const MAX_CONTEXT = 600;
/** Two boxes whose tops are this close stand in one row: the left one comes first. */
const ROW_PX = 16;

/** Lines that are controls, not content. A line of a box never quotes them. */
const CONTROL = /^(source note|details|evidence|fit to view|reset|(open|show|see) .+)$/i;
/** Words that carry on the number before them: "11%" + "of the tokens". */
const CARRY_ON = /^(of|to|per|out of|in|from)\s/;

function clean(text: string): string {
  // No em dash in anything he says (the house style); the arrows behind a link are no words.
  return text.replace(/\s*\u2014\s*/g, ", ").replace(/\s+/g, " ").replace(/\s*[›»→↗]+\s*$/u, "").trim();
}

const words = (text: string) => (text ? text.split(" ").length : 0);
const hasDigit = (text: string) => /\d/.test(text);

/** A short line that is a measured value: "6", "3 of 7 pull requests", "$0.1665", "95.06 to 68.45". */
function isValue(line: string): boolean {
  return /^[~<>≈+\-−$€£]?\d/.test(line) && words(line) <= 5;
}

/** A value that is only a number, without a word: "6", "11%", "$0.17". */
const BARE = /^[~<>≈+\-−$€£]?[\d.,]+%?$/;
/** A date alone: the tick of a time axis, no fact. "2024-04", "20 Nov", "Mar 2025". */
const DATE = /^(\d{4}(-\d{2}){0,2}|\d{1,2} [A-Z][a-z]{2}( \d{4})?|[A-Z][a-z]{2} \d{4})$/;
/** How many lines of a box he reads for a number. Further down are tables and the ticks of charts. */
const LOOK_LINES = 8;

/** A name above a value: "Merged changes". Not a sentence, no number, capitalised. */
function isLabel(line: string | undefined): line is string {
  return line !== undefined && !hasDigit(line) && /^[A-Z]/.test(line) && words(line) <= 6 && !/[.!?]$/.test(line) && !CONTROL.test(line);
}

/** The first sentence of a line, or the first two when the first is only a few words ("14 modules."). */
function firstSentence(line: string): string {
  const sentences = line.split(/(?<=[.!?])\s+/);
  const [first = "", second] = sentences;
  return words(first) < 4 && second ? `${first} ${second}` : first;
}

function withoutStop(text: string): string {
  return text.replace(/[.;,:]+$/, "");
}

/**
 * The fact of a box: its first value with the name above it and the words after it ("Merged changes: 6,
 * usual 5 a day"), or its first sentence with a number. `all` holds the title lines too, so a line next
 * to the title is never taken for its label.
 */
function factOf(all: readonly string[], isTitle: (line: string) => boolean): string {
  let read = 0;
  for (let at = 0; at < all.length && read < LOOK_LINES; at += 1) {
    const line = all[at] ?? "";
    if (isTitle(line)) continue;
    read += 1;
    if (!hasDigit(line) || DATE.test(line)) continue;
    if (!isValue(line)) {
      if (words(line) >= 4) return withoutStop(firstSentence(line));
      continue;
    }
    const before = all[at - 1];
    const after = all[at + 1];
    const label = before !== undefined && !isTitle(before) && isLabel(before.replace(/:$/, "")) ? before.replace(/:$/, "") : "";
    // The words after a value: a short phrase, not a sentence of its own and not a control.
    const next = after !== undefined && !isTitle(after) && !CONTROL.test(after) && !/[.!?]$/.test(after) && !/[.!?]\s/.test(after) ? after : "";
    const base = label ? `${label}: ${line}` : line;
    if (next && CARRY_ON.test(next) && words(next) <= 16) return `${base} ${next}`;
    const phrase = words(next) >= 2 && words(next) <= 8 ? next : "";
    if (BARE.test(line)) {
      // A number without a name above it or words after it is the tick of a chart axis.
      if (!label && !phrase) continue;
      // "1" + "made things worse": one phrase. "6" + "usual 5 a day" are two: a value and its usual one.
      if (!label && /^[a-z]/.test(phrase) && !/^usual\b/.test(phrase)) return `${line} ${phrase}`;
    }
    return phrase ? `${base}, ${phrase}` : base;
  }
  return "";
}

/** The first line that reads like a description (four words or more, no control), else a short caption right under the title. */
function descriptionOf(lines: readonly string[]): string {
  const line = lines.find((entry) => words(entry) >= 4 && !CONTROL.test(entry));
  if (line) return withoutStop(firstSentence(line));
  const [first = ""] = lines;
  return words(first) >= 2 && !hasDigit(first) && !CONTROL.test(first) ? withoutStop(first) : "";
}

function cut(text: string, max: number): string {
  if (text.length <= max) return text;
  const head = text.slice(0, max - 1);
  return `${head.slice(0, Math.max(head.lastIndexOf(" "), 1)).replace(/[\s,;:]+$/, "")}…`;
}

/** The visible lines of a box without its title, each cleaned. */
export function contentLines(title: string, lines: readonly string[]): string[] {
  const name = clean(title).toLowerCase();
  return lines.map(clean).filter((line) => line !== "" && line.toLowerCase() !== name);
}

/**
 * The first clause of a chart summary (lib/chartSummary.ts: the most notable fact comes first), without
 * the name in front when the sentence uses it as a label already: "Merged changes: highest 8 on 12 Nov"
 * after "Merged changes: 6" becomes "highest 8 on 12 Nov". A name that is only a word of the sentence
 * stays: "worse: Rule violations ..." after "Better on 1 count, worse on 2".
 */
function chartClause(summary: string, said: string, fact: string): string {
  const [first = ""] = clean(summary).split("; ");
  const named = /^([^:]{2,80}): (.+)$/.exec(first);
  if (!named) return first;
  const label = named[1]!.toLowerCase();
  const used = said.toLowerCase().includes(`${label}:`) || said.toLowerCase().includes(`"${label}"`) || fact.toLowerCase().startsWith(label);
  return used ? named[2]! : first;
}

/**
 * The one sentence Checky says about a box, from its title, its visible lines and the data summaries of
 * its charts (data-checky-data), without a model: 'This is "Merged changes": 6, usual 5 a day; highest 8
 * on 12 Nov.' The first chart adds its first clause when it fits, after the first sentence of the fact,
 * so the line stays one sentence; a box with no fact of its own is told by its chart. Only words of the
 * box are used. Pure, for the tests.
 */
export function boxLine(title: string, lines: readonly string[], charts: readonly string[] = []): string {
  const name = clean(title);
  const isTitle = (line: string) => name !== "" && line.toLowerCase() === name.toLowerCase();
  const fact = factOf(lines.map(clean).filter(Boolean), isTitle) || descriptionOf(contentLines(name, lines));
  const chart = charts.map(clean).find(Boolean);
  if (!name && !fact && !chart) return NOTHING;
  if (!fact && !chart) return `This is "${name}".`;
  let said = name ? `This is "${name}"${fact ? `: ${fact}` : ""}` : fact;
  if (chart) {
    // "14 modules. Size is lines of code": the clause goes after the first sentence, not after the second.
    const short = withoutStop(fact.split(/(?<=[.!?])\s+/)[0] ?? "");
    const base = name ? `This is "${name}"${short ? `: ${short}` : ""}` : short;
    const clause = chartClause(chart, base, short);
    const joined = !base ? clause : short ? `${base}; ${clause}` : `${base}: ${clause}`;
    // A fact of the box comes first: the chart only adds to it when both fit.
    if (!fact || joined.length <= MAX_LINE) said = joined;
  }
  const line = cut(said, MAX_LINE);
  return /[.!?…]$/.test(line) ? line : `${line}.`;
}

/** The most chart text in the context: after the first chart, the others give their first clause only. */
const MAX_CHART_CONTEXT = 300;

/** The text of a box for the agent: its title, the data of its charts, then its lines, at most 600 characters. */
export function boxContext(title: string, lines: readonly string[], charts: readonly string[] = []): string {
  const name = clean(title);
  // The charts first: their axis ticks in the lines say little, their summary much. Several charts keep
  // room for the words of the box: the first one whole, the others by their first clause.
  const all = charts.map(clean).filter(Boolean);
  const long = all.join("\n").length > MAX_CHART_CONTEXT;
  const data = all.map((summary, at) => `Chart: ${long && at > 0 ? (summary.split("; ")[0] ?? "") : summary}`);
  return cut([name, ...data, ...contentLines(name, lines)].filter(Boolean).join("\n"), MAX_CONTEXT);
}

/** The index of the title that `text` names, the longest one when several do, or -1. Whole words only. */
export function matchTitle(text: string, titles: readonly string[]): number {
  const haystack = ` ${text.toLowerCase().replace(/\s+/g, " ")} `;
  let best = -1;
  let bestLength = 0;
  titles.forEach((title, index) => {
    const name = clean(title).toLowerCase();
    // A title of one short word ("Map") would match half of all answers.
    if (name.length < 5 || name.length <= bestLength) return;
    let from = haystack.indexOf(name);
    while (from >= 0) {
      const before = haystack[from - 1] ?? " ";
      const after = haystack[from + name.length] ?? " ";
      if (!/[\p{L}\p{N}]/u.test(before) && !/[\p{L}\p{N}]/u.test(after)) {
        best = index;
        bestLength = name.length;
        return;
      }
      from = haystack.indexOf(name, from + 1);
    }
  });
  return best;
}

/** Boxes in reading order: by their top edge, and left to right within one row. */
export function readingOrder<T extends { top: number; left: number }>(boxes: readonly T[]): T[] {
  return [...boxes].sort((a, b) => (Math.abs(a.top - b.top) > ROW_PX ? a.top - b.top : a.left - b.left));
}

// ---- the page ------------------------------------------------------------------------------------

function rendered(element: HTMLElement): boolean {
  if (!element.isConnected || element.getClientRects().length === 0) return false;
  const box = element.getBoundingClientRect();
  return box.width > 0 && box.height > 0 && getComputedStyle(element).visibility !== "hidden";
}

/** Controls inside a box: their words ("Fit to view", "Show all", the tabs, the value of a slider) say nothing about it. */
const CONTROLS = 'button, select, input, textarea, label, output, [role="button"], [role="tab"], [role="slider"]';
/** The most text nodes of a box he reads: a box with a big table or graph has thousands. */
const MAX_NODES = 600;

/**
 * The visible lines of a box as the reader sees them: one line per block, flex item, grid cell or
 * drawing text. innerText would glue two items of a flex row together ("Bug reports2 new bug reports").
 */
function linesOf(element: HTMLElement): string[] {
  const blocks = new Map<Element, Element>();
  const blockOf = (start: Element): Element => {
    const known = blocks.get(start);
    if (known) return known;
    let found: Element = element;
    for (let at: Element | null = start; at && at !== element; at = at.parentElement) {
      // Every text of a drawing is a line of its own: the ticks of an axis are no sentence.
      if (at instanceof SVGElement) {
        found = at;
        break;
      }
      const display = getComputedStyle(at).display;
      if (!display.startsWith("inline") && display !== "contents") {
        found = at;
        break;
      }
    }
    blocks.set(start, found);
    return found;
  };
  /** A margin or padding between two inline elements is the only space between their words ("Bug reports" "2 new"). */
  const spaced = (left: Element, right: Element) => {
    const a = getComputedStyle(left);
    const b = getComputedStyle(right);
    return [a.marginRight, a.paddingRight, b.marginLeft, b.paddingLeft].some((value) => value !== "0px");
  };
  const lines: string[] = [];
  let block: Element | null = null;
  let last: Element | null = null;
  let line = "";
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  for (let read = 0, node = walker.nextNode(); node && read < MAX_NODES; read += 1, node = walker.nextNode()) {
    const parent = node.parentElement;
    const text = node.textContent ?? "";
    // Hidden text (a closed fold, a hidden tab) has no boxes; the words of controls are no content.
    if (!parent || text.trim() === "" || parent.getClientRects().length === 0 || parent.closest(CONTROLS)) continue;
    const owner = blockOf(parent);
    if (owner !== block) {
      lines.push(line);
      line = "";
      block = owner;
    } else if (last && last !== parent && /\S$/.test(line) && /^\S/.test(text) && spaced(last, parent)) {
      line += " ";
    }
    line += text;
    last = parent;
  }
  lines.push(line);
  return lines;
}

function firstLine(element: Element | null): string {
  if (!(element instanceof HTMLElement)) return "";
  return clean(element.innerText.split("\n").find((line) => line.trim() !== "") ?? "");
}

/** The title of a box: data-checky-title, its aria label, or its first heading. "" without one. */
export function boxTitle(element: HTMLElement): string {
  const named = element.dataset.checkyTitle ?? element.getAttribute("aria-label");
  if (named) return clean(named);
  const labelledBy = element.getAttribute("aria-labelledby");
  const label = labelledBy ? firstLine(document.getElementById(labelledBy.split(" ")[0] ?? "")) : "";
  if (label) return label;
  return firstLine(element.querySelector("h1, h2, h3"));
}

/** What a chart root carries: a summary of the data it draws (lib/chartSummary.ts, docs/adr/0301). */
const CHARTS = "[data-checky-data]";

/**
 * The data summaries of the charts of a box that the reader sees, in page order, each once. A chart drawn
 * twice for two widths (a hidden layout has no boxes) counts once.
 */
function chartsOf(element: HTMLElement): string[] {
  const roots = [...(element.matches(CHARTS) ? [element] : []), ...Array.from(element.querySelectorAll<HTMLElement>(CHARTS))];
  const shown = roots.filter((root) => root.getClientRects().length > 0).map((root) => clean(root.dataset.checkyData ?? ""));
  return [...new Set(shown.filter(Boolean))];
}

/**
 * What Checky says about a box and what the agent gets with a question about it. `line` is one sentence
 * from the title, the description, the first numbers and the first chart of the box (data-checky-say wins
 * when it is set); `context` is up to 600 characters of its chart summaries and visible text; `charts` are
 * the summaries alone.
 */
export function describeBox(element: HTMLElement): { title: string; line: string; context: string; charts: string[] } {
  const title = boxTitle(element);
  const lines = linesOf(element);
  const charts = chartsOf(element);
  const said = element.dataset.checkySay;
  return { title, line: said ? clean(said) : boxLine(title, lines, charts), context: boxContext(title, lines, charts), charts };
}

/**
 * The visible boxes of the page in reading order. Only boxes in <main>: Checky's board shows answer
 * views with panels of their own. A box inside another box is a part of it.
 */
export function findBoxes(): HTMLElement[] {
  const all = Array.from(document.querySelectorAll<HTMLElement>(`main :is(${BOXES})`)).filter(rendered);
  const outer = all.filter((box) => !all.some((other) => other !== box && other.contains(box)));
  const placed = outer.map((box) => {
    const rect = box.getBoundingClientRect();
    return { box, top: rect.top, left: rect.left };
  });
  return readingOrder(placed).map((entry) => entry.box);
}

/** The box of this page whose title `text` names (an answer, a question), or null. */
export function matchBox(text: string): HTMLElement | null {
  const boxes = findBoxes();
  return boxes[matchTitle(text, boxes.map(boxTitle))] ?? null;
}

/** The box a newcomer should see first on this page: its first named target, else its first box. */
export function mainBox(): HTMLElement | null {
  const boxes = findBoxes();
  return boxes.find((box) => box.hasAttribute("data-checky-target")) ?? boxes[0] ?? null;
}
