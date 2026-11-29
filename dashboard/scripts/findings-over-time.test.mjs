// "Findings over time" on the findings page (src/lib/findingsOverTime.ts): ranked findings per key snapshot and detector.
// Run: node --test scripts/findings-over-time.test.mjs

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

const { OTHER, atCap, findingsOverTime } = await import("../src/lib/findingsOverTime.ts");

const snap = (label, frame, date, over = {}) => ({ label, frame, date, ...over });
const many = (frame, detector, count) => Array.from({ length: count }, () => ({ frame, detector }));
const input = (over = {}) => ({
  snapshots: [
    snap("head", "f:head", "2026-11-28T17:54:47Z"),
    snap("t0", "f:t0", "2025-02-28T13:58:56Z"),
    snap("2025-04", "f:light", "2025-03-31T11:26:47Z", { key: false }),
    snap("pre", "f:pre", "2026-06-28T19:18:44Z"),
    snap("post", "f:post", "2026-06-28T19:21:06Z"),
  ],
  findings: [
    ...many("f:t0", "hotspot", 40),
    ...many("f:t0", "duplicates", 5),
    ...many("f:pre", "hotspot", 40),
    ...many("f:pre", "hub", 3),
    ...many("f:post", "hotspot", 38),
    ...many("f:post", "cycle.file", 2),
    ...many("f:post", "scanner", 1),
    ...many("f:head", "hotspot", 40),
    ...many("f:head", "cycle.file", 40),
    ...many("f:light", "hotspot", 9),
  ],
  capOf: () => 40,
  canOpen: (label) => label !== "pre",
  current: "f:head",
  ...over,
});

test("one bar per key snapshot with ranked findings, oldest first, equal dates keep their order", () => {
  const chart = findingsOverTime(input());
  assert.deepEqual(chart.bars.map((bar) => bar.label), ["t0", "pre", "post", "head"]);
  assert.deepEqual(chart.bars.map((bar) => bar.total), [45, 43, 41, 80]);
  assert.deepEqual(chart.bars.map((bar) => bar.name), ["2025-02-28", "2026-06-28", "2026-06-28", "2026-11-28"]);
  // two snapshots of one day are told apart by their time, the others need none
  assert.deepEqual(chart.bars.map((bar) => bar.time), ["", "19:18 UTC", "19:21 UTC", ""]);
  assert.deepEqual(chart.bars.map((bar) => bar.linked), [true, false, true, true]);
  assert.deepEqual(chart.bars.map((bar) => bar.current), [false, false, false, true]);
});

test("the largest detectors get a colour, the rest share one segment", () => {
  const chart = findingsOverTime(input());
  assert.deepEqual(chart.series.map((entry) => [entry.id, entry.name, entry.total]), [
    ["hotspot", "Hotspot", 158],
    ["cycle.file", "File cycle", 42],
    ["duplicates", "Duplicate", 5],
    [OTHER, "Other detectors", 4],
  ]);
  const post = chart.bars[2];
  assert.deepEqual(post.segments, [
    { series: "hotspot", count: 38, capped: false },
    { series: "cycle.file", count: 2, capped: false },
    { series: OTHER, count: 1, capped: false },
  ]);
  assert.equal(chart.rows.length, 5, "the table keeps every detector");
});

test("a count at the cap is a lower bound and the note names its detectors", () => {
  const chart = findingsOverTime(input());
  assert.deepEqual(chart.bars[3].segments.map((segment) => segment.capped), [true, true]);
  assert.equal(chart.bars[2].capped, false);
  assert.equal(chart.cappedNote, "hotspots and file cycles: 40");
  assert.match(chart.label, /lower bound \(hotspots and file cycles: 40\)/);
  assert.match(chart.label, /45 on 2025-02-28, 43 on 2026-06-28 19:18 UTC/);
  assert.ok(chart.data.startsWith("highest 80 findings on 2026-11-28"));
  assert.ok(chart.data.length <= 200);
  assert.doesNotMatch(chart.data, /\. /);
});

test("an unknown cap makes every non-zero count a lower bound", () => {
  assert.equal(atCap(3, null), true);
  assert.equal(atCap(0, null), false);
  assert.equal(atCap(39, 40), false);
  const chart = findingsOverTime(input({ capOf: () => null }));
  assert.ok(chart.bars.every((bar) => bar.capped));
  assert.match(chart.cappedNote, /cap not stated in this export/);
});

test("with one snapshot or none nothing is drawn", () => {
  assert.equal(findingsOverTime(input({ findings: many("f:t0", "hotspot", 3) })), null);
  assert.equal(findingsOverTime(input({ findings: [] })), null);
  assert.equal(findingsOverTime(input({ snapshots: [] })), null);
});

test("up to four detectors are all named, without a shared segment", () => {
  const chart = findingsOverTime(input({ findings: [...many("f:t0", "hotspot", 2), ...many("f:head", "hub", 1), ...many("f:head", "scanner", 1), ...many("f:t0", "duplicates", 1)] }));
  assert.equal(chart.series.length, 4);
  assert.ok(chart.series.every((entry) => entry.id !== OTHER));
});
