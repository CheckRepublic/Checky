import { joinClauses, plainNumber } from "./chartSummary";
import { num, rec, recList, str, strList, type Dict } from "./payload";

// What the merged changes were, month by month: the mix block of a work.facts note (thinker work.facts,
// deterministic, one note per repository). This file reads the payload and computes what the page
// "Before/after" draws and says; it loads nothing, so a test can run it in Node.

/** The name of the kind that holds everything not named. The thinker always puts it last. */
export const OTHER = "other";

export interface MixRow {
  /** "2025-03". */
  month: string;
  /** Merged changes of the month. */
  changes: number;
  /** Bug fixes among them, or null when bugs are not measured. */
  bugFixes: number | null;
  /** Merged changes of the month per kind; every kind of the mix has a number. */
  counts: Record<string, number>;
}

export interface WorkMix {
  by: "title_prefix" | "label";
  /** The kinds, most frequent first, "other" last when it is there. */
  kinds: string[];
  rows: MixRow[];
  rule: string;
  bugRule: string;
  bugsMeasured: boolean;
}

const MONTH = /^\d{4}-\d{2}$/;
const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const count = (value: unknown): number => {
  const n = num(value);
  return n !== null && n > 0 ? n : 0;
};

/** The mix of a work.facts payload, or null when the note has none to draw: no kind was read, or no month has a change. */
export function parseWorkMix(payload: Dict): WorkMix | null {
  const mix = rec(payload.mix);
  const by = str(mix.by);
  if (by !== "title_prefix" && by !== "label") return null;
  const named = [...new Set(strList(mix.kinds).filter(Boolean))];
  const kinds = [...named.filter((kind) => kind !== OTHER), ...(named.includes(OTHER) ? [OTHER] : [])];
  if (kinds.length === 0) return null;
  const bugsMeasured = mix.bugs_measured === true;
  const rows = recList(mix.rows)
    .filter((row) => MONTH.test(str(row.month)))
    .map((row): MixRow => {
      const counts = rec(row.counts);
      const bugs = num(row.bug_fixes);
      return {
        month: str(row.month),
        changes: count(row.changes),
        bugFixes: bugsMeasured && bugs !== null && bugs >= 0 ? bugs : null,
        counts: Object.fromEntries(kinds.map((kind) => [kind, count(counts[kind])])),
      };
    })
    .sort((a, b) => a.month.localeCompare(b.month));
  if (!rows.some((row) => row.changes > 0)) return null;
  return { by, kinds, rows, rule: str(mix.rule), bugRule: str(mix.bug_rule), bugsMeasured };
}

/** "2025-03" -> "Mar 2025". */
export function monthLabel(month: string): string {
  const [year, index] = month.split("-");
  const name = MONTH_NAMES[Number(index) - 1];
  return name && year ? `${name} ${year}` : month;
}

/** The share of bug fixes of a month, or null without a measure or without a change. */
export function bugShare(row: MixRow): number | null {
  return row.bugFixes === null || row.changes === 0 ? null : row.bugFixes / row.changes;
}

/** "34%", "4.5%": whole percents from 10% on, as the page prints its shares. */
export function sharePercent(share: number): string {
  const percent = share * 100;
  return `${percent.toFixed(percent >= 10 || percent === 0 ? 0 : 1)}%`;
}

/** The first named kind: the most frequent over the whole history, as the thinker orders them. */
export function largestKind(mix: WorkMix): string | null {
  return mix.kinds.find((kind) => kind !== OTHER) ?? null;
}

export interface PeriodPair {
  before: number | null;
  from: number | null;
}

export interface MixComparison {
  /** "2025-03": the month of the cutoff, the first month counted as "from". */
  cutoffMonth: string;
  /** Merged changes in the months before the cutoff month and from it. */
  changes: { before: number; from: number };
  largest: { kind: string; share: PeriodPair } | null;
  /** Null when bugs are not measured. */
  bugs: PeriodPair | null;
}

const shareOf = (part: number, whole: number): number | null => (whole > 0 ? part / whole : null);

/**
 * The months before the month of the cutoff against the months from it on: the share of the largest kind
 * and of bug fixes in each. Null without a cutoff date, or when either side holds no merged change.
 */
export function compareAtCutoff(mix: WorkMix, cutoff: string): MixComparison | null {
  const cutoffMonth = /^(\d{4}-\d{2})/.exec(cutoff)?.[1];
  if (!cutoffMonth) return null;
  const before = mix.rows.filter((row) => row.month < cutoffMonth);
  const from = mix.rows.filter((row) => row.month >= cutoffMonth);
  const total = (rows: readonly MixRow[], value: (row: MixRow) => number) => rows.reduce((sum, row) => sum + value(row), 0);
  const changes = { before: total(before, (row) => row.changes), from: total(from, (row) => row.changes) };
  if (changes.before === 0 || changes.from === 0) return null;

  const kind = largestKind(mix);
  const largest = kind
    ? { kind, share: { before: shareOf(total(before, (row) => row.counts[kind] ?? 0), changes.before), from: shareOf(total(from, (row) => row.counts[kind] ?? 0), changes.from) } }
    : null;
  // Only months with a bug measure count, on both sides of the fraction.
  const measured = (rows: readonly MixRow[]) => rows.filter((row) => row.bugFixes !== null);
  const bugShareOf = (rows: readonly MixRow[]) =>
    shareOf(
      total(measured(rows), (row) => row.bugFixes ?? 0),
      total(measured(rows), (row) => row.changes),
    );
  const bugs = mix.bugsMeasured ? { before: bugShareOf(before), from: bugShareOf(from) } : null;
  return { cutoffMonth, changes, largest, bugs };
}

/** Every kind with its merged changes over the whole history, in the order of the mix. */
export function kindTotals(mix: WorkMix): { kind: string; changes: number; share: number }[] {
  const all = mix.rows.reduce((sum, row) => sum + row.changes, 0);
  return mix.kinds.map((kind) => {
    const changes = mix.rows.reduce((sum, row) => sum + (row.counts[kind] ?? 0), 0);
    return { kind, changes, share: all > 0 ? changes / all : 0 };
  });
}

/** "bug fixes 22% before Mar 2025, 18% from it": one side of a comparison as words. */
function pairWords(name: string, pair: PeriodPair, month: string): string {
  if (pair.before === null || pair.from === null) return "";
  return `${name} ${sharePercent(pair.before)} before ${month}, ${sharePercent(pair.from)} from it`;
}

/** The label of the chart for a screen reader: the span, the total and the share of each kind, and the range of the bug share. */
export function mixLabel(mix: WorkMix): string {
  const first = mix.rows[0];
  const last = mix.rows.at(-1);
  if (!first || !last) return "Merged changes per month by kind";
  const all = mix.rows.reduce((sum, row) => sum + row.changes, 0);
  const kinds = kindTotals(mix)
    .map((entry) => `${entry.kind} ${sharePercent(entry.share)}`)
    .join(", ");
  const shares = mix.rows.map(bugShare).filter((share): share is number => share !== null);
  const bugs = shares.length > 0 ? ` Share of bug fixes per month from ${sharePercent(Math.min(...shares))} to ${sharePercent(Math.max(...shares))}.` : "";
  return `Merged changes per month by kind, ${monthLabel(first.month)} to ${monthLabel(last.month)}, ${plainNumber(all)} in all: ${kinds}.${bugs}`;
}

/** What Checky reads of the chart (docs/adr/0301): the busiest month, then the comparison at the cutoff. */
export function mixSummary(mix: WorkMix, comparison: MixComparison | null): string {
  const busiest = mix.rows.reduce((top, row) => (row.changes > top.changes ? row : top), mix.rows[0] as MixRow);
  const month = comparison ? monthLabel(comparison.cutoffMonth) : "";
  return joinClauses([
    `most merged changes in ${monthLabel(busiest.month)}: ${plainNumber(busiest.changes)}`,
    comparison?.largest ? pairWords(comparison.largest.kind, comparison.largest.share, month) : "",
    comparison?.bugs ? pairWords("bug fixes", comparison.bugs, month) : "",
  ]);
}
