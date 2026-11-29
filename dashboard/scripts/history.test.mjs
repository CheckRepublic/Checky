// Tests of the buckets of the history chart on the decisions page (src/lib/decisionHistory.ts). Run: pnpm test:decisions
import assert from "node:assert/strict";
import { test } from "node:test";

const { decisionHistory, historyPosition } = await import("../src/lib/decisionHistory.ts");

const entry = (id, date, draft = true) => ({ id, title: id, date, draft });

test("years of decisions are counted per month, empty months included", () => {
  const history = decisionHistory([entry("a", "2023-05-10"), entry("b", "2023-05-20", false), entry("c", "2025-02-01")]);
  assert.equal(history.unit, "month");
  assert.equal(history.buckets.length, 22);
  assert.equal(history.max, 2);
  assert.deepEqual(history.buckets[0].entries.map((one) => one.id), ["a", "b"]);
  assert.equal(history.buckets[0].drafts, 1);
  assert.equal(history.buckets[0].from, "2023-05-01");
  assert.equal(history.buckets[0].to, "2023-05-31");
  assert.equal(history.buckets.at(-1).label, "Feb 2025");
});

test("the axis names the first year and every January", () => {
  const history = decisionHistory([entry("a", "2023-05-10"), entry("b", "2025-02-01")]);
  assert.deepEqual(history.buckets.filter((bucket) => bucket.tick).map((bucket) => bucket.tick), ["2023", "2024", "2025"]);
});

test("decisions of a few weeks are counted per day", () => {
  const history = decisionHistory([entry("a", "2026-11-02"), entry("b", "2026-11-20")]);
  assert.equal(history.unit, "day");
  assert.equal(history.buckets.length, 19);
  assert.equal(history.buckets[0].label, "2 Nov 2026");
});

test("decisions of one day are one bucket, and none is no bucket", () => {
  assert.equal(decisionHistory([entry("a", "2026-11-28"), entry("b", "2026-11-28T10:00:00Z")]).buckets.length, 1);
  assert.equal(decisionHistory([entry("a", "no date")]).buckets.length, 0);
});

test("a snapshot has its place on the axis, or none outside of it", () => {
  const { buckets } = decisionHistory([entry("a", "2024-01-01"), entry("b", "2024-12-31")]);
  assert.equal(historyPosition("2024-01-01", buckets), 0);
  assert.ok(Math.abs(historyPosition("2024-07-01", buckets) - 0.5) < 0.01);
  assert.equal(historyPosition("2025-03-01", buckets), null);
});
