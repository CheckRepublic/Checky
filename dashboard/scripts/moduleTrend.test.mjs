// The course of one module on its page "Over time" (src/lib/moduleTrend.ts), read from metric.value notes.
// Run: node --test scripts/moduleTrend.test.mjs

import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import path from "node:path";
import { test } from "node:test";

// The app uses extensionless imports, which Node's TypeScript loader needs resolved.
registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL?.includes("/src/lib/") && specifier.startsWith("./") && !path.extname(specifier)) {
      return next(new URL(specifier + ".ts", context.parentURL).href, context);
    }
    return next(specifier, context);
  },
});

const { MIN_MODULE_POINTS, moduleTrend } = await import("../src/lib/moduleTrend.ts");

const snapshots = [
  { label: "2024-10", commit: "a", date: "2024-09-29T17:47:25Z", frame: "snap:a", key: false },
  { label: "t0", commit: "b", date: "2025-02-01T00:00:00Z", frame: "snap:b", key: true },
  { label: "2025-04", commit: "c", date: "2025-03-31T00:00:00Z", frame: "snap:c", key: false },
  { label: "head", commit: "d", date: "2026-11-20T00:00:00Z", frame: "snap:d", key: true },
];

let count = 0;
function note(frame, metric, value, details, module = "core", extra = {}) {
  count += 1;
  return {
    id: `n_${count}`,
    kind: "metric.value",
    frame,
    status: "active",
    subject: [{ type: "module", ref: module }],
    payload: { metric, scope: "module", value, ...(details ? { details } : {}) },
    ...extra,
  };
}

test("builds four series in page order, sorted by snapshot date", () => {
  const notes = [
    note("snap:d", "module.loc", 400),
    note("snap:a", "module.loc", 100),
    note("snap:c", "module.loc", 300),
    note("snap:b", "module.loc", 200),
    ...["snap:a", "snap:b", "snap:c", "snap:d"].map((frame, index) => note(frame, "module.instability", 0.1 * (index + 1), { ca: 10 + index, ce: 2 + index, defined: true })),
    note("snap:a", "module.loc", 999, null, "other"),
  ];
  const series = moduleTrend(notes, snapshots, "core");
  assert.deepEqual(series.map((entry) => entry.title), ["Lines of code", "Instability", "Used by", "Uses"]);
  assert.deepEqual(series[0].points.map((point) => point.value), [100, 200, 300, 400]);
  assert.deepEqual(series[0].points.map((point) => point.label), ["2024-10", "t0", "2025-04", "head"]);
  assert.deepEqual(series[0].points.map((point) => point.key), [false, true, false, true]);
  assert.deepEqual(series[2].points.map((point) => point.value), [10, 11, 12, 13]);
  assert.deepEqual(series[3].points.map((point) => point.value), [2, 3, 4, 5]);
});

test("a module that starts later keeps its later points; fewer than three draws nothing", () => {
  assert.equal(MIN_MODULE_POINTS, 3);
  const late = [note("snap:c", "module.loc", 50), note("snap:d", "module.loc", 60)];
  assert.deepEqual(moduleTrend(late, snapshots, "core"), []);
  const three = [note("snap:b", "module.loc", 40), ...late];
  const series = moduleTrend(three, snapshots, "core");
  assert.equal(series.length, 1);
  assert.deepEqual(series[0].points.map((point) => point.label), ["t0", "2025-04", "head"]);
});

test("missing data draws nothing and never throws", () => {
  assert.deepEqual(moduleTrend([], snapshots, "core"), []);
  assert.deepEqual(moduleTrend([note("snap:a", "module.loc", 1)], [], "core"), []);
  const odd = [
    note("snap:x", "module.loc", 1),
    note("snap:a", "module.loc", "many"),
    note("snap:b", "module.instability", null, null),
    note("snap:c", "module.instability", 0.5, "not an object"),
    note("snap:d", "module.loc", 5, null, "core", { status: "rejected" }),
  ];
  assert.deepEqual(moduleTrend(odd, snapshots, "core"), []);
});

test("an instability that is not defined is left out, its counts stay", () => {
  const notes = ["snap:a", "snap:b", "snap:c"].map((frame) => note(frame, "module.instability", 0, { ca: 0, ce: 0, defined: false }));
  const series = moduleTrend(notes, snapshots, "core");
  assert.deepEqual(series.map((entry) => entry.title), ["Used by", "Uses"]);
});

test("one point per snapshot when an export holds two notes for it", () => {
  const notes = [note("snap:a", "module.loc", 1), note("snap:a", "module.loc", 2), note("snap:b", "module.loc", 3), note("snap:c", "module.loc", 4)];
  assert.deepEqual(moduleTrend(notes, snapshots, "core")[0].points.map((point) => point.value), [1, 3, 4]);
});
