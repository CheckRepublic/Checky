import type { ReactNode } from "react";

import { formatDate } from "@/lib/format";

import { isIsoDate } from "./values";

const INT = new Intl.NumberFormat("en-US");

/** A measured value as text. Numbers keep at most four decimals. */
export function formatMeasure(value: unknown): string {
  if (value === null || value === undefined) return "none";
  if (typeof value === "number") return Number.isInteger(value) ? INT.format(value) : String(Number(value.toFixed(4)));
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "string") return isIsoDate(value) ? formatDate(value) : value;
  if (Array.isArray(value)) {
    if (value.length === 0) return "none";
    // A list of records is a small table. Here it shows as a count, and the finding page draws the table.
    if (value.some(isStructured)) return `${value.length} ${value.length === 1 ? "entry" : "entries"}`;
    return value.map((item) => formatMeasure(item)).join(", ");
  }
  const fields = Object.keys(value).length;
  return `${fields} ${fields === 1 ? "field" : "fields"}`;
}

/** True for a measured value that is a record or a list with records: it needs more room than one table cell. */
export function isStructured(value: unknown): boolean {
  return typeof value === "object" && value !== null && (!Array.isArray(value) || value.some((item) => typeof item === "object" && item !== null));
}

/**
 * Names of measures whose field name alone misleads. Per detector, as the same field can mean another thing
 * elsewhere: "modules" counts the modules of a cycle there and the modules ranked by fan-in here.
 */
const HOTSPOT_MEASURE_LABEL: Record<string, string> = {
  commits_12m: "commits in twelve months",
  churn_12m: "commits in twelve months",
  non_blank_lines: "non-blank lines",
  highest_complexity: "complexity of the most complex function",
  // the field keeps its name; it counts the functions of the file plus its decision points (docs/adr/0322)
  complexity: "functions plus decision points",
  complexity_percentile: "percentile of functions plus decision points",
};

const DETECTOR_MEASURE_LABEL: Record<string, Record<string, string>> = {
  hotspot: HOTSPOT_MEASURE_LABEL,
  untested_hotspot: HOTSPOT_MEASURE_LABEL,
  thin_review: {
    thin_lines: "thinly reviewed lines",
    thin_pull_requests: "thinly reviewed pull requests",
    thin_share: "share of the lines added with a review record",
    added_lines: "lines added with a review record",
    without_approval: "pull requests without approval",
    self_merged: "pull requests merged by the author",
    review_comments: "review comments on them",
    fan_in: "modules that depend on it",
    fan_in_rank: "rank by fan-in",
    modules: "modules ranked",
    // percentile_ranks counts the modules with a strictly lower fan-in against all the others
    reach_percentile: "other modules with a lower fan-in",
    window: "window",
  },
};

export const measureLabel = (key: string, detector?: string): string => (detector ? DETECTOR_MEASURE_LABEL[detector]?.[key] : undefined) ?? key.replace(/_/g, " ");

const percentOf = (value: unknown): string | null => (typeof value === "number" && Number.isFinite(value) ? `${Math.round(value * 100)}%` : null);
const dayOf = (value: unknown): string => (typeof value === "string" && value ? formatDate(value) : "?");

/**
 * How a detector's measures are read: the headline ones first, shares as percents, and fields that only make
 * sense together (a rank and what it ranks among, the two ends of a window) as one row. Fields it does not name
 * follow under their own names, so a measure added later still shows.
 */
const DETECTOR_MEASURES: Record<string, { order: readonly string[]; format?: Record<string, (value: unknown, all: Record<string, unknown>) => string | null>; merged?: Record<string, readonly string[]> }> = {
  // the numbers of the title first: commits, lines, functions and the most complex function
  hotspot: { order: ["commits_12m", "non_blank_lines", "functions", "highest_complexity", "complexity"] },
  untested_hotspot: { order: ["churn_12m", "non_blank_lines", "functions", "highest_complexity", "complexity"] },
  thin_review: {
    order: ["thin_lines", "thin_pull_requests", "thin_share", "added_lines", "without_approval", "self_merged", "review_comments", "fan_in", "fan_in_rank", "reach_percentile", "window"],
    format: {
      thin_share: percentOf,
      reach_percentile: percentOf,
      fan_in_rank: (value, all) => (typeof value === "number" && typeof all.modules === "number" ? `${INT.format(value)} of ${INT.format(all.modules)}` : null),
      window: (_value, all) => `${dayOf(all.window_from)} to ${dayOf(all.window_to)}`,
    },
    merged: { fan_in_rank: ["modules"], window: ["window_from", "window_to"] },
  },
  disabled_tests: {
    order: ["tests", "markers", "test_files", "without_text", "oldest_since"],
    // a date that is only a lower bound says so where it stands, not in a field of its own
    format: { oldest_since: (value, all) => `${all.oldest_is_lower_bound === true ? "at least " : ""}${dayOf(value)}` },
    merged: { oldest_since: ["oldest_is_lower_bound"] },
  },
};

/** The measures of a finding as rows of name and text, in the order and the form its detector reads best. */
export function measureRows(measures: Record<string, unknown>, detector?: string): { key: string; label: string; value: string }[] {
  const spec = detector ? DETECTOR_MEASURES[detector] : undefined;
  const entries = Object.entries(measures);
  if (!spec) return entries.map(([key, value]) => ({ key, label: measureLabel(key, detector), value: formatMeasure(value) }));
  const merged = Object.entries(spec.merged ?? {});
  // a merged row needs all of its parts: an export without one of them keeps the fields as they are
  const complete = new Set(merged.filter(([, parts]) => parts.every((part) => part in measures)).map(([key]) => key));
  const hidden = new Set(merged.filter(([key]) => complete.has(key)).flatMap(([, parts]) => parts));
  const keys = [
    ...spec.order.filter((key) => key in measures || complete.has(key)),
    ...entries.map(([key]) => key).filter((key) => !spec.order.includes(key)),
  ].filter((key) => !hidden.has(key));
  return keys.map((key) => ({
    key,
    label: measureLabel(key, detector),
    value: spec.format?.[key]?.(measures[key], measures) ?? formatMeasure(measures[key]),
  }));
}

interface MeasuresProps {
  measures: Record<string, unknown>;
  /** The detector that measured them, for the names of its measures. */
  detector?: string;
  /** Shows at most this many values and says how many are left out. */
  limit?: number;
  empty?: ReactNode;
}

/** The values a detector measured, as name and value. Mono digits: these are measurements. */
export function Measures({ measures, detector, limit, empty = "No measured value." }: MeasuresProps) {
  const entries = measureRows(measures, detector);
  if (entries.length === 0) return <p className="text-xs text-faint">{empty}</p>;
  const shown = limit ? entries.slice(0, limit) : entries;
  return (
    // Subgrid rows keep every value in one column however long the names are.
    <dl className="m-0 grid min-w-0 grid-cols-[minmax(0,max-content)_minmax(0,1fr)] gap-x-3.5">
      {shown.map(({ key, label, value }) => (
        <div key={key} className="col-span-full grid grid-cols-subgrid items-baseline border-b border-border py-1 last:border-b-0">
          <dt className="text-xs text-muted-foreground">{label}</dt>
          <dd className="m-0 min-w-0 font-mono text-[12.5px] tabular-nums [overflow-wrap:anywhere]">{value}</dd>
        </div>
      ))}
      {entries.length > shown.length ? <div className="col-span-full pt-1 text-xs text-faint">{entries.length - shown.length} more on the finding page</div> : null}
    </dl>
  );
}
