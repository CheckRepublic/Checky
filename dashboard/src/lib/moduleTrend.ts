// The course of one module over all snapshots of the export, read from its metric.value notes.
// Pure: no file access, so a node test can import it (scripts/moduleTrend.test.mjs).

import type { TrendPoint, TrendSeries } from "./drift";
import type { Note, Snapshot } from "./types";

/** Fewer points than this draw no line. */
export const MIN_MODULE_POINTS = 3;

/** The series of the panel "Over time", in the order of the page. */
export const MODULE_TREND = [
  { metric: "module.loc", title: "Lines of code" },
  { metric: "module.instability", title: "Instability" },
  { metric: "module.ca", title: "Used by" },
  { metric: "module.ce", title: "Uses" },
] as const;

const number = (value: unknown): number | null => (typeof value === "number" && Number.isFinite(value) ? value : null);

/**
 * One series per entry of MODULE_TREND for `module`, one point per snapshot, light snapshots included.
 * Lines of code is the value of module.loc; instability is the value of module.instability, and used by and
 * uses are its details ca and ce. An instability the note marks as not defined (no dependency either way)
 * is left out; its counts stay. A note whose frame is no snapshot of the manifest is left out.
 * A series with fewer than MIN_MODULE_POINTS points is dropped, so a page draws nothing for it.
 */
export function moduleTrend(notes: readonly Note[], snapshots: readonly Snapshot[], module: string): TrendSeries[] {
  const byFrame = new Map(snapshots.map((snapshot) => [snapshot.frame, snapshot]));
  const points = new Map<string, Map<string, TrendPoint>>(MODULE_TREND.map((entry) => [entry.metric, new Map()]));
  const add = (metric: string, note: Note, snapshot: Snapshot, value: number | null) => {
    if (value === null) return;
    const series = points.get(metric);
    // One point per snapshot; the first note wins when an export holds two.
    if (!series || series.has(snapshot.frame)) return;
    series.set(snapshot.frame, { label: snapshot.label, date: snapshot.date, key: snapshot.key !== false, value, noteId: note.id });
  };

  for (const note of notes) {
    if (note.kind !== "metric.value" || note.status === "rejected" || note.status === "superseded") continue;
    if (!note.subject.some((subject) => subject.type === "module" && subject.ref === module)) continue;
    const snapshot = byFrame.get(note.frame);
    if (!snapshot || typeof snapshot.date !== "string" || Number.isNaN(Date.parse(snapshot.date))) continue;
    const metric = note.payload.metric;
    if (metric === "module.loc") add("module.loc", note, snapshot, number(note.payload.value));
    else if (metric === "module.instability") {
      const details = typeof note.payload.details === "object" && note.payload.details !== null ? (note.payload.details as Record<string, unknown>) : {};
      if (details.defined !== false) add("module.instability", note, snapshot, number(note.payload.value));
      add("module.ca", note, snapshot, number(details.ca));
      add("module.ce", note, snapshot, number(details.ce));
    }
  }

  return MODULE_TREND.map((entry) => ({
    metric: entry.metric,
    title: entry.title,
    points: [...(points.get(entry.metric)?.values() ?? [])].sort((a, b) => a.date.localeCompare(b.date) || a.label.localeCompare(b.label)),
  })).filter((series) => series.points.length >= MIN_MODULE_POINTS);
}
