// The API per module, read from the api.surface notes: the endpoint count at every key snapshot, the
// modules whose endpoint count grew most, and the endpoints of one module from the attachment of a note.
// Only type imports, so the tests run it in Node.

import type { Note, Snapshot } from "./types";

/** The name of the by_module key "": endpoints that belong to no module, such as the ones of an API spec. */
export const OUTSIDE_MODULES = "outside every module";

/** How many modules the growth list shows. */
export const GROWTH_ROWS = 5;

export interface SurfacePoint {
  /** The id of the api.surface note. */
  id: string;
  frame: string;
  commit: string;
  /** ISO date of the snapshot. */
  date: string;
  endpoints: number;
  byModule: Record<string, number>;
}

export interface ModuleGrowth {
  /** The key in by_module: "" for endpoints outside every module. */
  key: string;
  name: string;
  before: number;
  now: number;
  difference: number;
}

export interface ApiTrend {
  /** One point per key snapshot with a note, oldest first. */
  points: SurfacePoint[];
  /** Modules that gained endpoints between the first and the last point, most first. */
  growth: ModuleGrowth[];
}

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
const count = (value: unknown): number | null => (typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : null);
const text = (value: unknown): string => (typeof value === "string" ? value : "");

/** The by_module field as counts, broken entries left out. */
function byModuleOf(value: unknown): Record<string, number> {
  const out: Record<string, number> = {};
  if (!isRecord(value)) return out;
  for (const [key, entry] of Object.entries(value)) {
    const n = count(entry);
    if (n !== null) out[key] = n;
  }
  return out;
}

/** The display name of a by_module key. */
export const moduleName = (key: string): string => (key === "" ? OUTSIDE_MODULES : key);

/**
 * The endpoint count at every key snapshot that has an api.surface note. A note is matched to its snapshot by
 * frame, then by commit; a note of a light snapshot is left out. Without any snapshot in the manifest the date
 * of the note stands in. Growth compares by_module at the first and the last point.
 */
export function apiTrend(notes: readonly Note[], snapshots: readonly Snapshot[], rows = GROWTH_ROWS): ApiTrend {
  const seen = new Set<string>();
  const points: SurfacePoint[] = [];
  for (const note of notes) {
    const payload = isRecord(note.payload) ? note.payload : {};
    const endpoints = count(payload.endpoints);
    if (endpoints === null) continue;
    const commit = text(payload.commit);
    const snapshot = snapshots.find((entry) => entry.frame === note.frame) ?? (commit ? snapshots.find((entry) => entry.commit === commit) : undefined);
    if (snapshot && snapshot.key === false) continue;
    if (!snapshot && snapshots.length > 0) continue;
    const date = snapshot?.date ?? note.valid_from;
    if (Number.isNaN(Date.parse(date ?? ""))) continue;
    const frame = snapshot?.frame ?? note.frame;
    if (seen.has(frame)) continue;
    seen.add(frame);
    points.push({ id: note.id, frame, commit: commit || (snapshot?.commit ?? ""), date, endpoints, byModule: byModuleOf(payload.by_module) });
  }
  points.sort((a, b) => Date.parse(a.date) - Date.parse(b.date) || a.frame.localeCompare(b.frame));
  return { points, growth: moduleGrowth(points, rows) };
}

/** The modules whose endpoint count grew most between the first and the last point. Empty for fewer than two points. */
export function moduleGrowth(points: readonly SurfacePoint[], rows = GROWTH_ROWS): ModuleGrowth[] {
  const first = points[0];
  const last = points.at(-1);
  if (!first || !last || points.length < 2) return [];
  const keys = new Set([...Object.keys(first.byModule), ...Object.keys(last.byModule)]);
  return [...keys]
    .map((key) => {
      const before = first.byModule[key] ?? 0;
      const now = last.byModule[key] ?? 0;
      return { key, name: moduleName(key), before, now, difference: now - before };
    })
    .filter((row) => row.difference > 0)
    .sort((a, b) => b.difference - a.difference || a.name.localeCompare(b.name))
    .slice(0, rows);
}

export interface Endpoint {
  method: string;
  path: string;
  handler: string;
  file: string;
  line: number;
  source: string;
}

/** The endpoints of one module from the attachment of an api.surface note, by path and method. Empty when the attachment is missing or broken. */
export function moduleEndpoints(attachment: unknown, module: string): Endpoint[] {
  const list = isRecord(attachment) && Array.isArray(attachment.endpoints) ? attachment.endpoints : [];
  const out: Endpoint[] = [];
  for (const entry of list) {
    if (!isRecord(entry) || text(entry.module) !== module) continue;
    const path = text(entry.path);
    if (!path) continue;
    out.push({
      method: text(entry.method).toUpperCase(),
      path,
      handler: text(entry.handler),
      file: text(entry.file),
      line: count(entry.line) ?? 0,
      source: text(entry.source),
    });
  }
  return out.sort((a, b) => a.path.localeCompare(b.path) || a.method.localeCompare(b.method) || a.handler.localeCompare(b.handler));
}

/** The api.surface note of a snapshot: the note in its frame, or one for its commit. */
export function surfaceNoteOf(notes: readonly Note[], frame: string | undefined, commit: string | undefined): Note | undefined {
  return (frame ? notes.find((note) => note.frame === frame) : undefined) ?? (commit ? notes.find((note) => isRecord(note.payload) && note.payload.commit === commit) : undefined);
}
