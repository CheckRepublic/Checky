import { joinClauses } from "./chartSummary";

// Several repo metrics on one plot, each as an index of its own value at one snapshot (= 100), for the
// growth panel of the page "Before/after" (docs/adr/0315). Pure and free of drift.ts, so the tests run it in Node.

/** Fewer snapshots than this make no line worth indexing; two points are a before and an after, which bars show. */
export const MIN_INDEX_SNAPSHOTS = 3;
/** One line on its own is the small chart again, with a worse axis; the plot is for setting measures side by side. */
export const MIN_INDEX_LINES = 2;
/**
 * A count this small makes its index jump by 50 or 100 for one more item, which would dominate the plot and flatten
 * every other line. Below it the count is left out of the indexed chart; the drift page draws its absolute value.
 */
export const MIN_COUNT_BASE = 5;
/** Metrics that are small counts, held to MIN_COUNT_BASE. */
const SMALL_COUNTS = new Set(["repo.cycle_count"]);

/** A point as repoTrend writes it: a structural type, so this module needs nothing of drift.ts. */
export interface IndexInputPoint {
  label: string;
  date: string;
  value: number;
  key: boolean;
  noteId: string;
}

export interface IndexInput {
  metric: string;
  title: string;
  points: readonly IndexInputPoint[];
}

export interface IndexedPoint extends IndexInputPoint {
  /** The value relative to the base, base = 100. */
  index: number;
}

export interface IndexedLine {
  metric: string;
  title: string;
  /** The absolute value at the base snapshot. */
  base: number;
  points: IndexedPoint[];
  /** The index at the last point. */
  last: number;
  /** "+126%", "+2.9%", "0%": the last value against the base, from indexChange. */
  change: string;
  /** Distance of the last index from 100, the order of the lines. */
  movement: number;
  /** The line that moved most: drawn in the full hue with a heavier stroke. */
  lead: boolean;
}

/**
 * "+126%", "+2.9%", "-0.4%", "0%": the change of `value` against a non-zero `base`. One decimal under 10%, as the
 * captions of the small charts round, so the end label and the caption of the same measure never disagree.
 */
export function indexChange(base: number, value: number): string {
  if (value === base) return "0%";
  const percent = ((value - base) / Math.abs(base)) * 100;
  const rounded = Math.abs(percent) >= 10 ? percent.toFixed(0) : percent.toFixed(1);
  return `${percent > 0 ? "+" : ""}${rounded}%`;
}

/** The point of a series at the base snapshot, by its label; null when the series has none. */
export function basePoint<P extends { label: string }>(points: readonly P[], label: string): P | null {
  return points.find((point) => point.label === label) ?? null;
}

/** Every point of the series as an index of `base` (= 100). Null when the base is missing, zero or not finite. */
export function indexPoints(points: readonly IndexInputPoint[], base: number | null | undefined): IndexedPoint[] | null {
  if (base === null || base === undefined || !Number.isFinite(base) || base === 0) return null;
  return points.map((point) => ({ ...point, index: (point.value / base) * 100 }));
}

/**
 * The lines the indexed chart draws, the one that moved most first and marked `lead`. A series is left out when it
 * has fewer than MIN_INDEX_SNAPSHOTS points, no point at the base snapshot, a base of zero (no index exists), or is a
 * small count under MIN_COUNT_BASE at the base. Equal movements keep the order given.
 */
export function indexedLines(series: readonly IndexInput[], baseLabel: string): IndexedLine[] {
  const lines = series.flatMap((entry): IndexedLine[] => {
    if (entry.points.length < MIN_INDEX_SNAPSHOTS) return [];
    const base = basePoint(entry.points, baseLabel)?.value ?? null;
    if (base === null || (SMALL_COUNTS.has(entry.metric) && Math.abs(base) < MIN_COUNT_BASE)) return [];
    const points = indexPoints(entry.points, base);
    const end = points?.at(-1);
    if (!points || !end) return [];
    return [{ metric: entry.metric, title: entry.title, base, points, last: end.index, change: indexChange(base, end.value), movement: Math.abs(end.index - 100), lead: false }];
  });
  const ordered = lines.map((line, order) => ({ line, order })).sort((a, b) => b.line.movement - a.line.movement || a.order - b.order).map(({ line }) => line);
  return ordered.map((line, index) => ({ ...line, lead: index === 0 }));
}

/**
 * Positions for labels that want to sit at `wanted` (any order) on an axis that grows downwards, at least `gap`
 * apart and inside top..bottom, each moved as little as the others allow. Returned in the order given.
 * When they cannot all fit, they are spread evenly over the range rather than overflow it.
 */
export function spreadLabels(wanted: readonly number[], gap: number, top: number, bottom: number): number[] {
  const order = wanted.map((at, index) => ({ at, index })).sort((a, b) => a.at - b.at || a.index - b.index);
  const n = order.length;
  if (n === 0) return [];
  const result = new Array<number>(n);
  if ((n - 1) * gap > bottom - top) {
    const step = n > 1 ? (bottom - top) / (n - 1) : 0;
    order.forEach((entry, rank) => (result[entry.index] = top + rank * step));
    return result;
  }
  // Clusters of labels that touch are moved as one block to the mean of what they want, then merged with the block
  // above while they overlap it: the least total movement for labels kept in their order.
  const blocks: { start: number; size: number; sum: number }[] = [];
  for (const entry of order) {
    blocks.push({ start: entry.at, size: 1, sum: entry.at });
    for (;;) {
      const last = blocks[blocks.length - 1]!;
      last.start = Math.min(Math.max(last.sum / last.size - ((last.size - 1) * gap) / 2, top), bottom - (last.size - 1) * gap);
      const previous = blocks[blocks.length - 2];
      if (!previous || previous.start + previous.size * gap <= last.start) break;
      previous.size += last.size;
      previous.sum += last.sum;
      blocks.pop();
    }
  }
  let rank = 0;
  for (const block of blocks) {
    for (let k = 0; k < block.size; k++) result[order[rank++]!.index] = block.start + k * gap;
  }
  return result;
}

/** What Checky reads of the chart: "Module edges +126% since t0; Lines of code +109%; ...; cutoff 2025-03-01; 3 changepoints shaded". */
export function indexedSummary(lines: readonly IndexedLine[], baseLabel: string, cutoff: string, changepoints: number): string {
  return joinClauses([
    ...lines.map((line, index) => `${line.title} ${line.change}${index === 0 ? ` since ${baseLabel}` : ""}`),
    cutoff ? `cutoff ${cutoff}` : "",
    changepoints > 0 ? `${changepoints} ${changepoints === 1 ? "changepoint" : "changepoints"} shaded` : "",
  ]);
}
