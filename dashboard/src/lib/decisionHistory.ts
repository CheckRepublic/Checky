// The decisions of a repository counted per span of time, for the history chart of the decisions page.
// Pure, so the chart and its test share it.

export interface HistoryEntry {
  id: string;
  title: string;
  /** ISO day, "2025-03-14". */
  date: string;
  /** A draft Checky derived from the history, not confirmed by a person. */
  draft: boolean;
}

export type HistoryUnit = "day" | "month" | "quarter" | "year";

export interface HistoryBucket {
  key: string;
  /** First and last day of the span, ISO days. The list below filters by them. */
  from: string;
  to: string;
  /** The span in words: "14 Mar 2025", "Mar 2025", "Q1 2025", "2025". */
  label: string;
  /** The label on the axis below this bucket, or null: only some buckets carry one. */
  tick: string | null;
  entries: HistoryEntry[];
  drafts: number;
}

export interface History {
  unit: HistoryUnit;
  buckets: HistoryBucket[];
  /** The largest count of one bucket, at least 1. */
  max: number;
}

const DAY = 86_400_000;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sept", "Oct", "Nov", "Dec"];

const iso = (time: number) => new Date(time).toISOString().slice(0, 10);

/**
 * The span one bar stands for. Hundreds of drafts can come from one month (a first run over a young
 * repository) or from many years, so the span follows the time the decisions cover: the chart keeps a
 * readable number of bars either way.
 */
function unitFor(days: number): HistoryUnit {
  if (days <= 62) return "day";
  if (days <= 2000) return "month";
  if (days <= 6600) return "quarter";
  return "year";
}

/** Start of the bucket that holds `time`, and the start of the next one. */
function bounds(time: number, unit: HistoryUnit): [number, number] {
  const date = new Date(time);
  const year = date.getUTCFullYear();
  const month = date.getUTCMonth();
  if (unit === "day") {
    const start = Date.UTC(year, month, date.getUTCDate());
    return [start, start + DAY];
  }
  if (unit === "month") return [Date.UTC(year, month, 1), Date.UTC(year, month + 1, 1)];
  if (unit === "quarter") {
    const first = month - (month % 3);
    return [Date.UTC(year, first, 1), Date.UTC(year, first + 3, 1)];
  }
  return [Date.UTC(year, 0, 1), Date.UTC(year + 1, 0, 1)];
}

function label(start: number, unit: HistoryUnit): string {
  const date = new Date(start);
  const year = date.getUTCFullYear();
  const month = MONTHS[date.getUTCMonth()];
  if (unit === "day") return `${date.getUTCDate()} ${month} ${year}`;
  if (unit === "month") return `${month} ${year}`;
  if (unit === "quarter") return `Q${date.getUTCMonth() / 3 + 1} ${year}`;
  return String(year);
}

/**
 * The label under a bucket. A long history names its years, a short one its months or weeks, so the
 * axis carries a handful of labels and none of them overlap.
 */
function tick(start: number, unit: HistoryUnit, index: number, count: number, years: number): string | null {
  const date = new Date(start);
  const month = date.getUTCMonth();
  if (unit === "year") return count <= 12 || date.getUTCFullYear() % 5 === 0 ? String(date.getUTCFullYear()) : null;
  // A history that starts in the middle of a year names that year at its start, unless January follows so
  // soon that the two labels would touch.
  if (unit === "quarter") return month === 0 || (index === 0 && month <= 3) ? String(date.getUTCFullYear()) : null;
  if (unit === "month") {
    if (years >= 2) return month === 0 || (index === 0 && month <= 8) ? String(date.getUTCFullYear()) : null;
    return month % 3 === 0 || (index === 0 && count <= 3) ? `${MONTHS[month]} ${date.getUTCFullYear()}` : null;
  }
  // Days: the first one and every Monday, or every day of a short span.
  return count <= 10 || index === 0 || date.getUTCDay() === 1 ? `${date.getUTCDate()} ${MONTHS[month]}` : null;
}

/** The decisions in buckets of time, from the first decision to the last, empty buckets included. */
export function decisionHistory(entries: readonly HistoryEntry[]): History {
  const dated = entries.filter((entry) => !Number.isNaN(Date.parse(entry.date))).sort((a, b) => a.date.localeCompare(b.date) || a.title.localeCompare(b.title));
  if (dated.length === 0) return { unit: "month", buckets: [], max: 1 };
  const first = Date.parse(dated[0]!.date);
  const last = Date.parse(dated.at(-1)!.date);
  const unit = unitFor((last - first) / DAY);

  const starts: Array<[number, number]> = [];
  for (let [start, next] = bounds(first, unit); start <= last; [start, next] = bounds(next, unit)) starts.push([start, next]);
  const years = new Set(starts.map(([start]) => new Date(start).getUTCFullYear())).size;

  const buckets = starts.map(([start, next], index): HistoryBucket => ({
    key: iso(start),
    from: iso(start),
    to: iso(next - DAY),
    label: label(start, unit),
    tick: tick(start, unit, index, starts.length, years),
    entries: [],
    drafts: 0,
  }));
  let at = 0;
  for (const entry of dated) {
    const day = entry.date.slice(0, 10);
    while (at < buckets.length - 1 && day > buckets[at]!.to) at += 1;
    const bucket = buckets[at]!;
    bucket.entries.push(entry);
    if (entry.draft) bucket.drafts += 1;
  }
  return { unit, buckets, max: Math.max(1, ...buckets.map((bucket) => bucket.entries.length)) };
}

/** Where a day lies on the axis of the buckets, from 0 to 1, or null outside of it. */
export function historyPosition(day: string, buckets: readonly HistoryBucket[]): number | null {
  const time = Date.parse(day);
  if (Number.isNaN(time) || buckets.length === 0) return null;
  const index = buckets.findIndex((bucket) => day.slice(0, 10) >= bucket.from && day.slice(0, 10) <= bucket.to);
  if (index < 0) return null;
  const from = Date.parse(buckets[index]!.from);
  const to = Date.parse(buckets[index]!.to) + DAY;
  return (index + (time - from) / (to - from)) / buckets.length;
}
