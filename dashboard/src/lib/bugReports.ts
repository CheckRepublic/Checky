import { monthName } from "./insightsFacts";
import { num, rec, recList, str } from "./payload";
import { joinClauses, plainNumber, seriesSummary } from "./chartSummary";

// "Bug reports over time" on the page "Insights": the field "bugs" of the work.facts note, one note for the
// repository over its whole history. The thinker counts the issues with the bug label by month: opened,
// closed, open at the end of the month and the median days to close. The note holds counts only, no person
// (docs/adr/0314, 0326). This file reads the field and builds the figures and sentences; it loads nothing, so a
// test can run it. bugs is null when the board has no github.issue note: then the page draws no panel.

/** The months the chart shows by default. A longer history opens in a fold. */
export const RECENT_MONTHS = 24;

/** One month of bug reports. */
export interface BugMonth {
  /** "2025-03" */
  month: string;
  opened: number;
  closed: number;
  /** Open at the end of the month. */
  openEnd: number;
  /** The median days to close over the reports closed in this month. null with fewer than 5. */
  medianDays: number | null;
}

export interface BugReports {
  label: string;
  total: number | null;
  openNow: number | null;
  /** In the order of the months, oldest first. */
  rows: BugMonth[];
  /** "2026-11", the month of the newest merged change; usually not over yet. "" when the note does not say. */
  lastMonth: string;
}

const MONTH = /^\d{4}-\d{2}$/;

/** The field "bugs" of a work.facts payload, or null when it is missing or holds no month. */
export function parseBugReports(payload: unknown): BugReports | null {
  const data = rec(payload);
  const bugs = data.bugs;
  if (typeof bugs !== "object" || bugs === null || Array.isArray(bugs)) return null;
  const raw = rec(bugs);
  const rows = recList(raw.rows)
    .map((row) => ({
      month: str(row.month),
      opened: num(row.opened) ?? 0,
      closed: num(row.closed) ?? 0,
      openEnd: num(row.open_end) ?? 0,
      medianDays: num(row.median_days_to_close),
    }))
    .filter((row) => MONTH.test(row.month))
    .sort((a, b) => a.month.localeCompare(b.month));
  if (rows.length === 0) return null;
  const windowTo = str(data.window_to);
  return {
    label: str(raw.label, "bug") || "bug",
    total: num(raw.total),
    openNow: num(raw.open_now),
    rows,
    lastMonth: MONTH.test(windowTo.slice(0, 7)) ? windowTo.slice(0, 7) : "",
  };
}

/** The months the chart draws: the last RECENT_MONTHS, or all of them. */
export function shownRows(bugs: BugReports, all = false): BugMonth[] {
  return all ? bugs.rows : bugs.rows.slice(-RECENT_MONTHS);
}

/**
 * The newest month that is over: the newest row before the month of the newest merged change, which is
 * usually not over yet. Without that month, the row before the last one. null with fewer than two rows.
 */
export function lastFullMonth(bugs: BugReports): BugMonth | null {
  if (bugs.lastMonth) return bugs.rows.filter((row) => row.month < bugs.lastMonth).at(-1) ?? null;
  return bugs.rows.length >= 2 ? (bugs.rows.at(-2) ?? null) : null;
}

/** The newest month with a median days to close, over the whole history. */
export function lastMedian(bugs: BugReports): BugMonth | null {
  return bugs.rows.filter((row) => row.medianDays !== null).at(-1) ?? null;
}

/** "1 report", "3 reports". */
export function reports(count: number): string {
  return `${plainNumber(count)} ${count === 1 ? "report" : "reports"}`;
}

/** "Mar 2025 to Nov 2026", or one month. */
export function rangeWords(rows: readonly BugMonth[]): string {
  const first = rows[0];
  const last = rows.at(-1);
  if (!first || !last) return "";
  return first.month === last.month ? monthName(first.month, true) : `${monthName(first.month, true)} to ${monthName(last.month, true)}`;
}

function totals(rows: readonly BugMonth[]): { opened: number; closed: number } {
  return rows.reduce((sum, row) => ({ opened: sum.opened + row.opened, closed: sum.closed + row.closed }), { opened: 0, closed: 0 });
}

/** What Checky reads of the chart (docs/adr/0301): the line of open reports, then the bars. */
export function bugSummary(rows: readonly BugMonth[]): string {
  if (rows.length === 0) return "";
  const sum = totals(rows);
  return joinClauses([
    seriesSummary(
      "Open bug reports",
      rows.map((row) => ({ at: monthName(row.month, true), value: row.openEnd })),
      plainNumber,
      "in",
    ),
    `${plainNumber(sum.opened)} opened and ${plainNumber(sum.closed)} closed from ${rangeWords(rows)}`,
  ]);
}

/** The label of the chart for a screen reader: the line from its first to its last month, its peak, the bars. */
export function bugAria(rows: readonly BugMonth[]): string {
  const first = rows[0];
  const last = rows.at(-1);
  if (!first || !last) return "";
  const sum = totals(rows);
  const peak = rows.reduce((best, row) => (row.openEnd >= best.openEnd ? row : best), first);
  return `Open bug reports at the end of each month, ${rangeWords(rows)}: ${plainNumber(first.openEnd)} to ${plainNumber(last.openEnd)}, highest ${plainNumber(peak.openEnd)} in ${monthName(peak.month, true)}. Bars: ${plainNumber(sum.opened)} opened and ${plainNumber(sum.closed)} closed in these months.`;
}

/** The words of one month, for the hover of its column. */
export function monthWords(row: BugMonth): string {
  const median = row.medianDays === null ? "" : `, median ${plainNumber(Math.round(row.medianDays))} days to close`;
  return `${monthName(row.month, true)}: ${plainNumber(row.opened)} opened, ${plainNumber(row.closed)} closed, ${plainNumber(row.openEnd)} open at the end${median}`;
}
