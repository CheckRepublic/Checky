import { joinClauses, seriesSummary } from "./chartSummary";
import { formatDate, formatInt } from "./format";
import { isRecord, num, rec, recList, str } from "./payload";
import { formatQuarter } from "./reviewDepth";
import type { Note } from "./types";

// "From merge to release" on the Team page: the release part of the one flow.facts note per repository. Per
// calendar quarter of the merge, how many days a merged change waited for the first release that contains it,
// and how many releases the quarter published. All counted by the thinker; this module only reads and words it.
// Nothing here names a person. Like harmony.ts it imports nothing server-only, so the node test can run it.

export interface ReleaseRow {
  /** "2026-Q3". */
  quarter: string;
  /** Merged changes of the quarter that are in a release. */
  changes: number;
  medianDays: number | null;
  p90Days: number | null;
  /** Releases published in the quarter. */
  releases: number;
  /** The current quarter, which is not over. */
  partial: boolean;
}

export interface ReleaseLead {
  note: Note;
  releases: number;
  last: { name: string; date: string } | null;
  /** Merged changes in no release yet, or null when the note does not say. */
  unreleased: number | null;
  rows: ReleaseRow[];
}

const QUARTER = /^\d{4}-Q[1-4]$/;

/** The newest live flow.facts note, as the page picks its team.harmony note. */
export function pickFlowFacts(notes: readonly Note[]): Note | null {
  const live = notes.filter((note) => note.status !== "rejected" && note.status !== "superseded");
  return [...live].sort((a, b) => str(b.valid_from).localeCompare(str(a.valid_from)) || a.id.localeCompare(b.id))[0] ?? null;
}

const count = (value: unknown) => {
  const read = num(value);
  return read === null || read < 0 ? 0 : Math.round(read);
};

const days = (value: unknown) => {
  const read = num(value);
  return read === null || read < 0 ? null : read;
};

/** The release part of a flow.facts note, or null when the note or the part is missing. */
export function toReleaseLead(note: Note | null | undefined): ReleaseLead | null {
  if (!note || !isRecord(note.payload)) return null;
  const release = note.payload.release;
  if (!isRecord(release)) return null;
  const last = rec(release.last);
  const name = str(last.name);
  const seen = new Set<string>();
  const rows = recList(release.rows)
    .map((row) => ({
      quarter: str(row.quarter),
      changes: count(row.changes),
      medianDays: days(row.median_days),
      p90Days: days(row.p90_days),
      releases: count(row.releases),
      partial: row.partial === true,
    }))
    .filter((row) => QUARTER.test(row.quarter) && !seen.has(row.quarter) && seen.add(row.quarter))
    .sort((a, b) => a.quarter.localeCompare(b.quarter));
  const unreleased = num(release.unreleased);
  return {
    note,
    releases: count(release.releases),
    last: name ? { name, date: str(last.date) } : null,
    unreleased: unreleased === null || unreleased < 0 ? null : Math.round(unreleased),
    rows,
  };
}

/** The last quarter that is over and has a median: the one the figures state. */
export function lastFull(rows: readonly ReleaseRow[]): ReleaseRow | null {
  return rows.findLast((row) => !row.partial && row.medianDays !== null) ?? null;
}

/** "0.4 days", "1 day", "12 days". Under ten days one decimal, since most releases come within a week or two. */
export function formatDays(value: number): string {
  const shown = value < 10 ? Math.round(value * 10) / 10 : Math.round(value);
  const text = value < 10 ? shown.toFixed(shown % 1 === 0 ? 0 : 1) : formatInt(shown);
  return `${text} ${shown === 1 ? "day" : "days"}`;
}

export const releaseWord = (value: number) => `${formatInt(value)} ${value === 1 ? "release" : "releases"}`;

/** "4 merged changes are not in a release yet". */
export function unreleasedSentence(value: number): string {
  if (value === 0) return "Every merged change is in a release.";
  return `${formatInt(value)} merged ${value === 1 ? "change is" : "changes are"} not in a release yet`;
}

/** "newest release 7.6.2 on 2026-11-20". */
export function lastSentence(last: ReleaseLead["last"]): string {
  if (!last) return "";
  const date = formatDate(last.date);
  return date ? `newest release ${last.name} on ${date}` : `newest release ${last.name}`;
}

const TITLE = "Median days from merge to release";

/** The aria label of the chart: its range and the numbers at both ends. */
export function chartLabel(rows: readonly ReleaseRow[]): string {
  const drawn = rows.filter((row) => row.medianDays !== null);
  const first = drawn[0];
  const end = drawn.at(-1);
  if (!first || !end || !rows[0]) return TITLE;
  const at = (row: ReleaseRow) =>
    `${formatDays(row.medianDays ?? 0)}${row.p90Days !== null ? ` (90th percentile ${formatDays(row.p90Days)})` : ""} in ${formatQuarter(row.quarter)}${row.partial ? " (partial)" : ""}, ${releaseWord(row.releases)}`;
  return `${TITLE}, ${formatQuarter(rows[0].quarter)} to ${formatQuarter(rows.at(-1)!.quarter)}: ${first === end ? at(first) : `${at(first)}; ${at(end)}`}`;
}

/** What Checky reads of the chart, as of a QuarterChart: the whole quarters, then the partial one in its own clause. */
export function chartData(rows: readonly ReleaseRow[]): string {
  const full = rows.flatMap((row) => (row.medianDays === null || row.partial ? [] : [{ at: formatQuarter(row.quarter), value: row.medianDays }]));
  const partial = rows.filter((row) => row.medianDays !== null && row.partial).map((row) => `${formatQuarter(row.quarter)} so far: ${formatDays(row.medianDays!)}, partial`);
  return joinClauses([seriesSummary(TITLE, full, formatDays, "in"), ...partial]);
}

/** The tooltip of one quarter. */
export function rowTooltip(row: ReleaseRow): string {
  const head = `${formatQuarter(row.quarter)}${row.partial ? " (partial, not over yet)" : ""}`;
  const lead =
    row.medianDays === null
      ? "no released change to measure"
      : `median ${formatDays(row.medianDays)}${row.p90Days !== null ? `, 90th percentile ${formatDays(row.p90Days)}` : ""}, over ${formatInt(row.changes)} released ${row.changes === 1 ? "change" : "changes"}`;
  return `${head}: ${lead}; ${releaseWord(row.releases)} published`;
}
