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
  lanes: StripLaneBox[];
  ticks: Array<{ x: number; label: string }>;
  /** Time windows in which the module structure changed most, clipped to the strip. */
  bands: Array<{ x: number; width: number }>;
}

export const DOT_RADIUS = 6;
const LEFT = 96;
const RIGHT = 20;
const TOP = 8;
const LANE_PAD = 11;
const MIN_LANE = 36;
/** Two dots closer than this on the time axis stack on top of each other. */
const MIN_GAP = 14;
const STACK_STEP = 15;
const AXIS_ROOM = 26;
const DAY = 86_400_000;

const time = (date: string) => Date.parse(`${date.slice(0, 10)}T00:00:00Z`);

/**
 * Lay the decisions out on a true time axis that always fits `width`. Decisions close in time stack
 * upwards inside their lane, so a busy month reads as a tall column and nothing overlaps.
 */
export function layoutStrip(decisions: readonly StripInput[], windows: ReadonlyArray<{ from: string; to: string }> = [], width = 1000): StripLayout {
  const dated = decisions.filter((decision) => Number.isFinite(time(decision.date)));
  const times = dated.map((decision) => time(decision.date));
  const first = times.length > 0 ? Math.min(...times) : 0;
  const last = times.length > 0 ? Math.max(...times) : DAY;
  // one decision, or several on one day, still get an axis: a quarter around them
  const span = Math.max(last - first, 90 * DAY);
  const start = first - span * 0.04 - (last === first ? 45 * DAY : 0);
  const end = last + span * 0.04 + (last === first ? 45 * DAY : 0);
  const right = width - RIGHT;
  const scale = (t: number) => LEFT + ((t - start) / (end - start)) * (right - LEFT);

  // levels: per lane, the lowest row in which no earlier dot is closer than MIN_GAP
  const placed = new Map<StripLane, Array<{ x: number; level: number }>>();
  const levels = new Map<string, number>();
  const ordered = [...dated].sort((a, b) => time(a.date) - time(b.date) || a.id.localeCompare(b.id));
  for (const decision of ordered) {
    const x = scale(time(decision.date));
    const row = placed.get(decision.lane) ?? [];
    let level = 0;
    while (row.some((other) => other.level === level && Math.abs(other.x - x) < MIN_GAP)) level += 1;
    row.push({ x, level });
    placed.set(decision.lane, row);
    levels.set(decision.id, level);
  }

  const lanes: StripLaneBox[] = [];
  let cursor = TOP;
  for (const lane of STRIP_LANES) {
    const row = placed.get(lane) ?? [];
    const tallest = row.reduce((most, entry) => Math.max(most, entry.level), 0);
    const height = Math.max(MIN_LANE, tallest * STACK_STEP + DOT_RADIUS * 2 + LANE_PAD * 2);
    lanes.push({ lane, top: cursor, bottom: cursor + height, baseline: cursor + height - LANE_PAD - DOT_RADIUS, count: row.length });
    cursor += height;
  }
  const baseline = new Map(lanes.map((box) => [box.lane, box.baseline]));
  const dots = ordered.map((decision) => ({
    id: decision.id,
    lane: decision.lane,
    x: round(scale(time(decision.date))),
    y: (baseline.get(decision.lane) ?? 0) - (levels.get(decision.id) ?? 0) * STACK_STEP,
  }));

  return {
    width,
    height: cursor + AXIS_ROOM,
    left: LEFT,
    right,
    top: TOP,
    axisY: cursor,
    dots,
    lanes,
    ticks: ticks(start, end).map((tick) => ({ x: round(scale(tick.at)), label: tick.label })),
    bands: windows
      .map((window) => ({ from: Math.max(time(window.from), start), to: Math.min(time(window.to), end) }))
      .filter((window) => Number.isFinite(window.from) && Number.isFinite(window.to) && window.to > window.from)
      .map((window) => ({ x: round(scale(window.from)), width: round(scale(window.to) - scale(window.from)) })),
  };
}

const round = (value: number) => Math.round(value * 10) / 10;

/** Year starts inside the span. A span with fewer than two of them gets quarter starts instead. */
function ticks(start: number, end: number): Array<{ at: number; label: string }> {
  const years: Array<{ at: number; label: string }> = [];
  const quarters: Array<{ at: number; label: string }> = [];
  for (let year = new Date(start).getUTCFullYear(); year <= new Date(end).getUTCFullYear(); year += 1) {
    for (const month of [0, 3, 6, 9]) {
      const at = Date.UTC(year, month, 1);
      if (at < start || at > end) continue;
      if (month === 0) years.push({ at, label: String(year) });
      quarters.push({ at, label: `${year}-${String(month + 1).padStart(2, "0")}` });
    }
  }
  return years.length >= 2 ? years : quarters;
}
