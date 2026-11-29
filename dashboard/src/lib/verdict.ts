import { formatInt } from "./format";
import { findingsHref } from "./links";
import { isRecord, num, rec, recList, str } from "./payload";
import type { Note } from "./types";

// The verdict ledger: the project now against before, read from one verdict.balance note per
// repository. Every number comes from the note; this module only reads and words it. It imports nothing
// server-only, so the wording can be tested with plain node.

export type BalanceVerdict = "better" | "worse" | "mixed" | "unchanged" | "not_measured";
export type RowStatus = "better" | "same" | "worse" | "not_comparable" | "not_measured";
export type RowBasis = "per_kloc" | "share" | "raw";

const VERDICTS: readonly BalanceVerdict[] = ["better", "worse", "mixed", "unchanged", "not_measured"];
const STATUSES: readonly RowStatus[] = ["better", "same", "worse", "not_comparable", "not_measured"];
const BASES: readonly RowBasis[] = ["per_kloc", "share", "raw"];

export interface LedgerEnd {
  label: string;
  commit: string;
  date: string;
}

/** One side of a row. Both numbers are null when the side was not measured. */
export interface LedgerValue {
  count: number | null;
  value: number | null;
  /** The count hit the cap of the detector, so it is a lower bound. */
  atLeast: boolean;
}

export interface LedgerVerdict {
  note: string;
  driftItem: string;
  title: string;
  verdict: string;
}

export interface LedgerRow {
  id: string;
  label: string;
  basis: RowBasis;
  good: "lower" | "higher";
  from: LedgerValue;
  to: LedgerValue;
  status: RowStatus;
  reason: string;
  detector: string | null;
  verdicts: LedgerVerdict[];
}

export interface Ledger {
  note: Pick<Note, "id" | "thinker" | "frame">;
  from: LedgerEnd;
  to: LedgerEnd;
  cutoff: string;
  loc: { from: number | null; to: number | null };
  /** A change smaller than this share of the earlier value counts as the same. */
  sameBand: number | null;
  verdict: BalanceVerdict;
  counts: Record<RowStatus, number>;
  /** null: the note does not say. */
  worseWithDecision: number | null;
  rows: LedgerRow[];
}

const oneOf = <T extends string>(allowed: readonly T[], value: unknown): T | null => (allowed.includes(value as T) ? (value as T) : null);

function end(value: unknown): LedgerEnd {
  const entry = rec(value);
  return { label: str(entry.label), commit: str(entry.commit), date: str(entry.date) };
}

function side(value: unknown): LedgerValue {
  const entry = rec(value);
  return { count: num(entry.count), value: num(entry.value), atLeast: entry.at_least === true };
}

function row(value: Record<string, unknown>): LedgerRow | null {
  const status = oneOf(STATUSES, value.status);
  const id = str(value.id);
  if (!status || !id) return null;
  return {
    id,
    label: str(value.label) || id,
    basis: oneOf(BASES, value.basis) ?? "raw",
    good: value.good === "higher" ? "higher" : "lower",
    from: side(value.from),
    to: side(value.to),
    status,
    reason: str(value.reason),
    detector: str(value.detector) || null,
    verdicts: recList(value.verdicts)
      .map((entry) => ({ note: str(entry.note), driftItem: str(entry.drift_item), title: str(entry.title), verdict: str(entry.verdict) }))
      .filter((entry) => entry.verdict !== ""),
  };
}

/** The ledger of one verdict.balance note. null when the note is missing or its payload has no verdict or no rows. */
export function toLedger(note: Note | null | undefined): Ledger | null {
  if (!note || !isRecord(note.payload)) return null;
  const payload = note.payload;
  const verdict = oneOf(VERDICTS, payload.verdict);
  const rows = recList(payload.rows).flatMap((entry) => row(entry) ?? []);
  if (!verdict || rows.length === 0) return null;
  const counts = rec(payload.counts);
  const loc = rec(payload.loc);
  return {
    note: { id: note.id, thinker: note.thinker, frame: note.frame },
    from: end(payload.from),
    to: end(payload.to),
    cutoff: str(payload.cutoff),
    loc: { from: num(loc.from), to: num(loc.to) },
    sameBand: num(payload.same_band),
    verdict,
    counts: Object.fromEntries(STATUSES.map((status) => [status, Math.max(0, num(counts[status]) ?? 0)])) as Record<RowStatus, number>,
    worseWithDecision: num(payload.worse_with_decision),
    rows,
  };
}

/** The note the card shows: the newest live one, the pair from t0 first, as the thinker writes one per repository. */
export function pickBalance(notes: readonly Note[]): Note | null {
  const live = notes.filter((note) => note.status !== "rejected" && note.status !== "superseded");
  return live.find((note) => rec(rec(note.payload).from).label === "t0") ?? live[0] ?? null;
}

export interface LedgerLinks {
  /** The findings list of the row's detector at head: the "›" marks only this link, so the footnote holds for every mark. */
  findings: string | null;
  /** The page that measures the median files per change the same way, for that one row. */
  compare: string | null;
}

/** The links of one ledger row. A row links its findings only when head has some: a count of 0 opens nothing. */
export function ledgerLinks(repo: string, row: LedgerRow, kinds: Record<string, number>, detectorsAtHead: ReadonlySet<string>): LedgerLinks {
  const findings = row.detector && (row.to.count ?? 0) > 0 && detectorsAtHead.has(row.detector) ? findingsHref(repo, { detector: row.detector }) : null;
  const compare = row.id === "files_per_change" && row.to.value !== null && (kinds["cohort.report"] ?? 0) > 0 ? `/${encodeURIComponent(repo)}/bonus` : null;
  return { findings, compare };
}

// ---------------------------------------------------------------------------
// Wording
// ---------------------------------------------------------------------------

const ANSWER: Record<BalanceVerdict, string> = {
  better: "Better",
  worse: "Worse",
  mixed: "Mixed",
  unchanged: "Unchanged",
  not_measured: "Not measured",
};

/**
 * The verdict under the title: a loud word and, when some rows were left open, the qualifier that keeps a plain
 * "Better." or "Worse." from claiming more than was measured. "Mixed." needs none.
 */
export function answer(verdict: BalanceVerdict, counts: Record<RowStatus, number>): { word: string; rest: string } {
  const open = counts.not_comparable + counts.not_measured > 0;
  if (open && (verdict === "better" || verdict === "worse" || verdict === "unchanged")) return { word: `${ANSWER[verdict]},`, rest: "on what was measured." };
  return { word: `${ANSWER[verdict]}.`, rest: "" };
}

/** The reason every row gives, when every row was left open for the same one. Empty otherwise. */
export function sharedReason(rows: readonly Pick<LedgerRow, "status" | "reason">[]): string {
  if (rows.length < 2 || !rows.every((row) => row.status === "not_measured")) return "";
  const reasons = new Set(rows.map((row) => row.reason));
  return reasons.size === 1 ? (rows[0]?.reason ?? "") : "";
}

const MONTH_LONG = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
const MONTH_SHORT = new Intl.DateTimeFormat("en-GB", { month: "short", year: "numeric", timeZone: "UTC" });

function month(format: Intl.DateTimeFormat, date: string): string {
  const time = Date.parse(date);
  return Number.isNaN(time) ? "" : format.format(time);
}

/** "Feb 2025" for a column head. Falls back to the label of the snapshot. */
export function columnHead(endpoint: LedgerEnd): string {
  return month(MONTH_SHORT, endpoint.date) || endpoint.label || "?";
}

/** "Artemis since February 2025": the title, with the verdict word below it as the finding. */
export function question(name: string, from: LedgerEnd): string {
  const when = month(MONTH_LONG, from.date);
  return when ? `${name} since ${when}` : `${name} since ${from.label || "the start"}`;
}

const WORDS = ["none", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
const spelled = (count: number): string => WORDS[count] ?? formatInt(count);
const capital = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);

/**
 * "Better on 2 counts, worse on 3, unchanged on 1." A part with zero rows is left out, and the noun goes with the
 * first part that is there.
 */
export function countSentence(counts: Record<RowStatus, number>): string {
  const parts = (
    [
      ["better", counts.better],
      ["worse", counts.worse],
      ["unchanged", counts.same],
    ] as const
  ).filter(([, count]) => count > 0);
  if (parts.length === 0) return "";
  const text = parts.map(([word, count], index) => (index === 0 ? `${word} on ${formatInt(count)} ${count === 1 ? "count" : "counts"}` : `${word} on ${formatInt(count)}`)).join(", ");
  return `${capital(text)}.`;
}

/** "1 measure could not be compared and 2 could not be measured." Empty when every row was compared. */
export function openSentence(counts: Record<RowStatus, number>): string {
  const { not_comparable: apart, not_measured: missing } = counts;
  const measures = (count: number) => `${formatInt(count)} ${count === 1 ? "measure" : "measures"}`;
  if (apart > 0 && missing > 0) return `${measures(apart)} could not be compared and ${formatInt(missing)} could not be measured.`;
  if (apart > 0) return `${measures(apart)} could not be compared.`;
  if (missing > 0) return `${measures(missing)} could not be measured.`;
  return "";
}

/**
 * "Two of the three changes for the worse were intended, by the decision model's reading." The verdicts are the
 * decision model's, so the sentence names it. Empty when none was intended or the note does not say.
 */
export function decisionSentence(worse: number, withDecision: number | null): string {
  if (withDecision === null || withDecision <= 0 || worse <= 0) return "";
  const shown = Math.min(withDecision, worse);
  const reading = "by the decision model's reading.";
  if (worse === 1) return `The change for the worse was intended, ${reading}`;
  if (shown === worse) return `${worse === 2 ? "Both" : `All ${spelled(worse)}`} changes for the worse were intended, ${reading}`;
  return `${capital(spelled(shown))} of the ${spelled(worse)} changes for the worse ${shown === 1 ? "was" : "were"} intended, ${reading}`;
}

/** The line under the question: the counts, the decisions behind the changes for the worse, then what was left open. */
export function subLine(ledger: Pick<Ledger, "counts" | "worseWithDecision">): string {
  return [countSentence(ledger.counts), decisionSentence(ledger.counts.worse, ledger.worseWithDecision), openSentence(ledger.counts)].filter(Boolean).join(" ");
}

/** A rate per 1,000 lines: two decimals below 1, so a small rate does not round to zero. */
function perKloc(value: number): string {
  if (value === 0) return "0";
  if (value < 0.01) return "<0.01";
  if (value < 1) return value.toFixed(2);
  if (value < 100) return value.toFixed(1);
  return formatInt(value);
}

/** A share from 0 to 1 as a percentage that never rounds a small share down to zero. */
function percent(value: number): string {
  const share = Math.max(0, value) * 100;
  if (share === 0) return "0%";
  if (share < 0.1) return "<0.1%";
  return `${share >= 10 ? share.toFixed(0) : share.toFixed(1)}%`;
}

/** The shown value of one side, without the "at least". Empty when the side was not measured. */
export function formatValue(basis: RowBasis, value: number | null): string {
  if (value === null) return "";
  if (basis === "per_kloc") return perKloc(value);
  if (basis === "share") return percent(value);
  return Number.isInteger(value) ? formatInt(value) : value.toFixed(1);
}

/** The unit of a row, short, under its label. Empty when the value carries its unit (a percentage). */
export function unitLine(row: Pick<LedgerRow, "id" | "basis">): string {
  if (row.id === "files_per_change") return "before the cutoff and from it on";
  if (row.basis === "per_kloc") return "per 1,000 lines";
  if (row.basis === "share") return row.id === "modules_in_cycle" ? "share of all modules" : "share";
  return "";
}

/** The tooltip of one value: the raw count behind it, and that it is a lower bound when it is. */
export function valueTitle(basis: RowBasis, side: LedgerValue, loc: number | null, at: string): string {
  if (side.value === null) return `Not measured at ${at}`;
  const count = side.count === null ? "" : `${side.atLeast ? "at least " : ""}${formatInt(side.count)}`;
  const base = basis === "per_kloc" && count && loc !== null ? `${count} in ${formatInt(loc)} lines` : count;
  const cap = side.atLeast ? ". The detector stopped at its cap, so the count is a lower bound" : "";
  return base ? `${base} at ${at}${cap}` : `${formatValue(basis, side.value)} at ${at}`;
}

/** The word of the status pill. */
export const STATUS_WORD: Record<RowStatus, string> = {
  better: "better",
  same: "same",
  worse: "worse",
  not_comparable: "not comparable",
  not_measured: "not measured",
};
