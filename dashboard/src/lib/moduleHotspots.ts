import { num, str } from "./payload";
import type { Note, Snapshot } from "./types";

// "Modules to be careful with" on the page "Insights": the picture of "Files to be careful with" one level up.
// One dot per module of the newest snapshot that has the module metrics: commits in the twelve months before
// (module.churn_12m), functions plus decision points (module.complexity), lines of code (module.loc) and
// whether the module is part of a dependency cycle (module.in_cycle). All are metric.value notes of the
// thinker metric.structure, written at key snapshots only. This file loads nothing, so a test can run it.

export interface ModulePoint {
  module: string;
  /** Commits that touched the module in the twelve months before the snapshot. */
  commits: number;
  /** Functions plus decision points. */
  complexity: number;
  /** Lines of production code. */
  loc: number;
  /** Part of a dependency cycle. null: the export holds no such value. */
  inCycle: boolean | null;
}

export interface ModuleHotspots {
  snapshot: Snapshot;
  modules: ModulePoint[];
  /** False when the export holds no module.in_cycle value at the snapshot: the chart then draws no cycle mark. */
  hasCycles: boolean;
}

const METRICS = ["module.churn_12m", "module.complexity", "module.loc", "module.in_cycle"] as const;
/** Below this many modules the chart says nothing and is not drawn. */
export const FEW_MODULES = 3;

/**
 * The modules of the newest snapshot (by date) at which modules carry churn, complexity and lines of code.
 * null when no snapshot has at least FEW_MODULES such modules: an export from before the thinker ran, or a
 * repository without these metrics.
 */
export function moduleHotspots(notes: readonly Note[], snapshots: readonly Snapshot[]): ModuleHotspots | null {
  const byFrame = new Map<string, Map<string, Partial<Record<(typeof METRICS)[number], number>>>>();
  for (const note of notes) {
    if (note.payload.scope !== "module") continue;
    const metric = str(note.payload.metric) as (typeof METRICS)[number];
    if (!METRICS.includes(metric)) continue;
    const value = num(note.payload.value);
    const name = note.subject.find((subject) => subject.type === "module")?.ref ?? "";
    if (value === null || !Number.isFinite(value) || !name) continue;
    let modules = byFrame.get(note.frame);
    if (!modules) byFrame.set(note.frame, (modules = new Map()));
    const entry = modules.get(name) ?? {};
    entry[metric] = value;
    modules.set(name, entry);
  }
  const newestFirst = [...snapshots].sort((a, b) => b.date.localeCompare(a.date));
  for (const snapshot of newestFirst) {
    const modules = byFrame.get(snapshot.frame);
    if (!modules) continue;
    const points: ModulePoint[] = [];
    for (const [name, values] of modules) {
      const commits = values["module.churn_12m"];
      const complexity = values["module.complexity"];
      const loc = values["module.loc"];
      if (commits === undefined || complexity === undefined || loc === undefined) continue;
      const cycle = values["module.in_cycle"];
      points.push({ module: name, commits: Math.max(0, commits), complexity: Math.max(0, complexity), loc: Math.max(0, loc), inCycle: cycle === undefined ? null : cycle > 0 });
    }
    if (points.length < FEW_MODULES) continue;
    points.sort((a, b) => a.module.localeCompare(b.module));
    return { snapshot, modules: points, hasCycles: points.some((point) => point.inCycle !== null) };
  }
  return null;
}

// ---------------------------------------------------------------------------
// Scales
// ---------------------------------------------------------------------------

/** The end of an axis: the largest value rounded up to 1, 2, 4 or 8 times a power of ten (as in FileScatter). */
export function axisEnd(largest: number): number {
  const power = 10 ** Math.floor(Math.log10(Math.max(1, largest)));
  return ([1, 2, 4, 8, 10].find((factor) => factor * power >= largest) ?? 10) * power;
}

/** Ticks of the x axis: equal steps. */
export function linearTicks(end: number): number[] {
  const step = end / 4;
  return [0, step, 2 * step, 3 * step, end];
}

/** Ticks of the y axis: the end halved three times. On a square-root scale they sit well apart. */
export function rootTicks(end: number): number[] {
  const ticks = [end];
  while (ticks.length < 4 && Number.isInteger(ticks.at(-1)! / 2)) ticks.push(ticks.at(-1)! / 2);
  return [0, ...ticks.reverse()];
}

export const MIN_RADIUS = 4;
export const MAX_RADIUS = 14;

export interface ModuleScale {
  xEnd: number;
  yEnd: number;
  /** Place of a value on its axis, 0 to 1. */
  x: (commits: number) => number;
  /** Square-root scale, like the chart of the files. */
  y: (complexity: number) => number;
  /** Radius of the dot in px: its area grows with the lines of code. */
  r: (loc: number) => number;
}

export function moduleScale(modules: readonly ModulePoint[]): ModuleScale {
  const xEnd = axisEnd(Math.max(1, ...modules.map((point) => point.commits)));
  const yEnd = axisEnd(Math.max(1, ...modules.map((point) => point.complexity)));
  const locMax = Math.max(1, ...modules.map((point) => point.loc));
  return {
    xEnd,
    yEnd,
    x: (commits) => Math.min(1, Math.max(0, commits / xEnd)),
    y: (complexity) => Math.min(1, Math.sqrt(Math.max(0, complexity) / yEnd)),
    r: (loc) => MIN_RADIUS + (MAX_RADIUS - MIN_RADIUS) * Math.sqrt(Math.max(0, loc) / locMax),
  };
}

/** How far out a module sits: the sum of its places on both axes, 0 to 2. Top right is far out. */
export function farOut(point: ModulePoint, scale: ModuleScale): number {
  return scale.x(point.commits) + scale.y(point.complexity);
}

/** The modules that get a name, farthest out first. The chosen module is always among them, first. */
export function namedModules(modules: readonly ModulePoint[], scale: ModuleScale, count: number, chosen = ""): ModulePoint[] {
  const ranked = [...modules].sort((a, b) => farOut(b, scale) - farOut(a, scale) || a.module.localeCompare(b.module));
  const top = ranked.slice(0, count);
  const picked = modules.find((point) => point.module === chosen);
  return picked ? [picked, ...top.filter((point) => point !== picked)] : top;
}

// ---------------------------------------------------------------------------
// Names next to the dots
// ---------------------------------------------------------------------------

export interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

const overlaps = (a: Box, b: Box): boolean => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

export interface PlacedName {
  module: string;
  /** The side of the dot the name stands on. */
  side: "left" | "right";
  /** Shift up (negative) or down, in px. */
  shift: number;
  /** Distance of the name from the centre of the dot, in px. */
  gap: number;
}

/** Width of one character of the mono font at 11 px, and the height of a line. */
export const CHAR = 6.7;
export const LINE = 14;
const GAP = 4;

/**
 * Names for the given modules, in their order. A name is left out when it would cover another name or a
 * dot of a named module, or would leave the plot: so no name crosses an axis.
 */
export function placeNames(named: readonly ModulePoint[], scale: ModuleScale, width: number, height: number, chars: number): PlacedName[] {
  const at = (point: ModulePoint) => ({ x: scale.x(point.commits) * width, y: (1 - scale.y(point.complexity)) * height, r: scale.r(point.loc) });
  const dots = named.map((point) => {
    const { x, y, r } = at(point);
    return { point, box: { left: x - r, top: y - r, right: x + r, bottom: y + r } };
  });
  const taken: Box[] = [];
  const placed: PlacedName[] = [];
  for (const point of named) {
    const { x, y, r } = at(point);
    const textWidth = Math.min(point.module.length, chars) * CHAR + 2;
    const gap = r + GAP;
    const sides: ("left" | "right")[] = x > width / 2 ? ["left", "right"] : ["right", "left"];
    const others = dots.filter((dot) => dot.point !== point).map((dot) => dot.box);
    search: for (const shift of [0, -LINE, LINE]) {
      for (const side of sides) {
        const left = side === "right" ? x + gap : x - gap - textWidth;
        const box: Box = { left, top: y + shift - LINE / 2, right: left + textWidth, bottom: y + shift + LINE / 2 };
        if (box.left < 2 || box.right > width || box.top < 0 || box.bottom > height - 2) continue;
        if ([...taken, ...others].some((other) => overlaps(box, other))) continue;
        taken.push(box);
        placed.push({ module: point.module, side, shift, gap });
        break search;
      }
    }
  }
  return placed;
}
