// Where each decision sits on the time strip of the decisions page. Pure geometry: no data access, so the
// server lays the strip out once and the browser only draws it.

/** How far a decision can be trusted. Each has a lane of its own on the strip. */
export type StripLane = "reviewed" | "reasoned" | "guess";
export const STRIP_LANES: readonly StripLane[] = ["reviewed", "reasoned", "guess"];

export interface StripInput {
  id: string;
  /** "YYYY-MM-DD" */
  date: string;
  lane: StripLane;
}

export interface StripDot {
  id: string;
  x: number;
  y: number;
  lane: StripLane;
}

export interface StripLaneBox {
  lane: StripLane;
  top: number;
  bottom: number;
  /** Where the lowest dots of the lane sit. */
  baseline: number;
  count: number;
}

export interface StripLayout {
  width: number;
  height: number;
  /** The plot area between the lane labels and the right edge. */
  left: number;
  right: number;
  top: number;
  axisY: number;
  dots: StripDot[];
  /** Columns that hold more decisions than fit: how many are not drawn, and where the count stands. */
  more: Array<{ x: number; y: number; count: number; lane: StripLane }>;
  lanes: StripLaneBox[];
  ticks: Array<{ x: number; label: string }>;
  /** Time windows in which the module structure changed most, clipped to the strip. */
  bands: Array<{ x: number; width: number }>;
  /** The span of time the strip shows, in milliseconds since the epoch. */
  start: number;
  end: number;
  /** Decisions outside the shown span, when the reader zoomed in. */
  earlier: number;
  later: number;
}

/** A span of time, in milliseconds since the epoch. */
export interface StripRange {
  from: number;
  to: number;
}

/** The event that tells the list below a strip which span of time the strip shows. Its detail is null for the whole span. */
export const RANGE_EVENT = "checky:decision-range";

/** The confidence values a list of decisions holds, lowest first. They are the steps its confidence filter offers. */
export function confidenceLevels(values: ReadonlyArray<number | null>): number[] {
  return [...new Set(values.filter((value): value is number => value !== null))].sort((a, b) => a - b);
}

/**
 * Whether a decision passes the confidence filter. Only a draft carries a confidence here: a documented or
 * confirmed decision is no guess, so it always passes.
 */
export function atLeastConfident(confidence: number | null, least: number): boolean {
  return confidence === null || confidence >= least;
}

/** The shortest span a reader can zoom to. */
export const MIN_SPAN = 14 * 86_400_000;

export const DOT_RADIUS = 6;
const LEFT = 96;
const RIGHT = 20;
const TOP = 8;
const LANE_PAD = 11;
const MIN_LANE = 36;
/** Two dots closer than this on the time axis stack on top of each other. */
const MIN_GAP = 14;
const STACK_STEP = 15;
/** The most rows of a column. What does not fit is counted above it, and a zoom pulls it apart. */
const MAX_ROWS = 6;
const COUNT_WIDTH = 28;
const AXIS_ROOM = 26;
const DAY = 86_400_000;

const time = (date: string) => Date.parse(`${date.slice(0, 10)}T00:00:00Z`);

/** The span that shows every decision, with a little air on both sides. */
export function fullRange(decisions: readonly StripInput[]): StripRange {
  const times = decisions.map((decision) => time(decision.date)).filter(Number.isFinite);
  const first = times.length > 0 ? Math.min(...times) : 0;
  const last = times.length > 0 ? Math.max(...times) : DAY;
  // one decision, or several on one day, still get an axis: a quarter around them
  const span = Math.max(last - first, 90 * DAY);
  const air = span * 0.04 + (last === first ? 45 * DAY : 0);
  return { from: first - air, to: last + air };
}

/**
 * The span after a zoom by `factor` (below 1 zooms in) around `anchor`, a share of the width from 0 to 1,
 * kept inside `full` and no shorter than MIN_SPAN. Zoomed out to the whole span it is `full` itself.
 */
export function zoomRange(range: StripRange, full: StripRange, factor: number, anchor = 0.5): StripRange {
  const whole = full.to - full.from;
  const span = Math.min(whole, Math.max(MIN_SPAN, (range.to - range.from) * factor));
  if (span >= whole) return full;
  const at = range.from + (range.to - range.from) * anchor;
  return clampRange({ from: at - span * anchor, to: at + span * (1 - anchor) }, full);
}

/** The span moved by `delta` milliseconds, kept inside `full`. */
export function panRange(range: StripRange, full: StripRange, delta: number): StripRange {
  return clampRange({ from: range.from + delta, to: range.to + delta }, full);
}

function clampRange(range: StripRange, full: StripRange): StripRange {
  const span = range.to - range.from;
  if (range.from < full.from) return { from: full.from, to: full.from + span };
  if (range.to > full.to) return { from: full.to - span, to: full.to };
  return range;
}

/**
 * Lay the decisions out on a true time axis that always fits `width`. Decisions close in time stack
 * upwards inside their lane, so a busy month reads as a tall column and nothing overlaps.
 */
export function layoutStrip(
  decisions: readonly StripInput[],
  windows: ReadonlyArray<{ from: string; to: string }> = [],
  width = 1000,
  range?: StripRange,
  /** The least height of each lane. A zoomed strip gets the heights of the whole one, so it does not change its size. */
  heights?: Partial<Record<StripLane, number>>,
): StripLayout {
  const all = decisions.filter((decision) => Number.isFinite(time(decision.date)));
  const { from: start, to: end } = range ?? fullRange(all);
  // a zoomed strip shows the decisions of its span, and says how many lie before and after it
  const dated = all.filter((decision) => time(decision.date) >= start && time(decision.date) <= end);
  const earlier = all.filter((decision) => time(decision.date) < start).length;
  const later = all.filter((decision) => time(decision.date) > end).length;
  const right = width - RIGHT;
  const scale = (t: number) => LEFT + ((t - start) / (end - start)) * (right - LEFT);

  // levels: per lane, the lowest row in which no earlier dot is closer than MIN_GAP
  const placed = new Map<StripLane, Array<{ x: number; level: number }>>();
  const levels = new Map<string, number>();
  const counts = new Map<StripLane, number>();
  // lane and column -> decisions that found no row
  const crowded = new Map<string, { lane: StripLane; x: number; count: number }>();
  const ordered = [...dated].sort((a, b) => time(a.date) - time(b.date) || a.id.localeCompare(b.id));
  for (const decision of ordered) {
    const x = scale(time(decision.date));
    const row = placed.get(decision.lane) ?? [];
    counts.set(decision.lane, (counts.get(decision.lane) ?? 0) + 1);
    let level = 0;
    while (level < MAX_ROWS && row.some((other) => other.level === level && Math.abs(other.x - x) < MIN_GAP)) level += 1;
    if (level >= MAX_ROWS) {
      // a count is wider than a mark, so two columns share one
      const column = Math.round(x / COUNT_WIDTH);
      const key = `${decision.lane}:${column}`;
      const entry = crowded.get(key) ?? { lane: decision.lane, x: column * COUNT_WIDTH, count: 0 };
      entry.count += 1;
      crowded.set(key, entry);
      continue;
    }
    row.push({ x, level });
    placed.set(decision.lane, row);
    levels.set(decision.id, level);
  }
  const overfull = new Set([...crowded.values()].map((entry) => entry.lane));

  const lanes: StripLaneBox[] = [];
  let cursor = TOP;
  for (const lane of STRIP_LANES) {
    const row = placed.get(lane) ?? [];
    // a lane with a crowded column has one more row, for the counts
    const tallest = overfull.has(lane) ? MAX_ROWS : row.reduce((most, entry) => Math.max(most, entry.level), 0);
    const height = Math.max(MIN_LANE, heights?.[lane] ?? 0, tallest * STACK_STEP + DOT_RADIUS * 2 + LANE_PAD * 2);
    lanes.push({ lane, top: cursor, bottom: cursor + height, baseline: cursor + height - LANE_PAD - DOT_RADIUS, count: counts.get(lane) ?? 0 });
    cursor += height;
  }
  const baseline = new Map(lanes.map((box) => [box.lane, box.baseline]));
  const dots = ordered
    .filter((decision) => levels.has(decision.id))
    .map((decision) => ({
      id: decision.id,
      lane: decision.lane,
      x: round(scale(time(decision.date))),
      y: (baseline.get(decision.lane) ?? 0) - (levels.get(decision.id) ?? 0) * STACK_STEP,
    }));
  const more = [...crowded.values()]
    .sort((a, b) => a.x - b.x)
    .map((entry) => ({ lane: entry.lane, count: entry.count, x: round(entry.x), y: (baseline.get(entry.lane) ?? 0) - MAX_ROWS * STACK_STEP }));

  return {
    width,
    height: cursor + AXIS_ROOM,
    left: LEFT,
    right,
    top: TOP,
    axisY: cursor,
    dots,
    more,
    lanes,
    ticks: ticks(start, end).map((tick) => ({ x: round(scale(tick.at)), label: tick.label })),
    bands: windows
      .map((window) => ({ from: Math.max(time(window.from), start), to: Math.min(time(window.to), end) }))
      .filter((window) => Number.isFinite(window.from) && Number.isFinite(window.to) && window.to > window.from)
      .map((window) => ({ x: round(scale(window.from)), width: round(scale(window.to) - scale(window.from)) })),
    start,
    end,
    earlier,
    later,
  };
}

const round = (value: number) => Math.round(value * 10) / 10;

/**
 * Year starts inside the span. A span with fewer than two of them gets quarter starts, a shorter one month
 * starts, and a span inside one month the first days of its weeks.
 */
function ticks(start: number, end: number): Array<{ at: number; label: string }> {
  const years: Array<{ at: number; label: string }> = [];
  const quarters: Array<{ at: number; label: string }> = [];
  const months: Array<{ at: number; label: string }> = [];
  for (let year = new Date(start).getUTCFullYear(); year <= new Date(end).getUTCFullYear(); year += 1) {
    for (let month = 0; month < 12; month += 1) {
      const at = Date.UTC(year, month, 1);
      if (at < start || at > end) continue;
      const label = `${year}-${String(month + 1).padStart(2, "0")}`;
      if (month === 0) years.push({ at, label: String(year) });
      if (month % 3 === 0) quarters.push({ at, label });
      months.push({ at, label });
    }
  }
  if (years.length >= 2) return years;
  if (quarters.length >= 2) return quarters;
  if (months.length >= 2) return months;
  const days: Array<{ at: number; label: string }> = [];
  for (let at = Math.ceil(start / DAY) * DAY; at <= end; at += 7 * DAY) days.push({ at, label: new Date(at).toISOString().slice(0, 10) });
  return days;
}
