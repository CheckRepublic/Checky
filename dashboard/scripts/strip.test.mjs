// Tests of the layout of the decision strip (src/lib/decisionStrip.ts). Run: pnpm test:decisions
import assert from "node:assert/strict";
import { test } from "node:test";

const { layoutStrip, DOT_RADIUS } = await import("../src/lib/decisionStrip.ts");

const decision = (id, date, lane = "reasoned") => ({ id, date, lane });

test("the position of a decision is its date, and the strip keeps its width", () => {
  const layout = layoutStrip([decision("a", "2024-01-01"), decision("b", "2025-01-01"), decision("c", "2026-01-01")]);
  const [a, b, c] = ["a", "b", "c"].map((id) => layout.dots.find((dot) => dot.id === id));
  assert.equal(layout.width, 1000);
  assert.ok(a.x < b.x && b.x < c.x);
  assert.ok(Math.abs(b.x - a.x - (c.x - b.x)) < 2, "equal time, equal distance");
  assert.ok(a.x >= layout.left && c.x <= layout.right);
  assert.deepEqual(layout.ticks.map((tick) => tick.label), ["2024", "2025", "2026"]);
});

test("decisions close in time stack upwards and never overlap", () => {
  const busy = ["2026-05-25", "2026-05-28", "2026-05-28", "2026-05-29", "2026-05-29"].map((date, index) => decision(`d${index}`, date));
  const layout = layoutStrip([decision("early", "2023-12-13"), ...busy, decision("late", "2026-10-30")]);
  const dots = layout.dots.filter((dot) => dot.id.startsWith("d"));
  assert.equal(new Set(dots.map((dot) => dot.y)).size, 5, "five rows for five decisions of one week");
  for (const one of layout.dots) {
    for (const other of layout.dots) {
      if (one === other) continue;
      const apart = Math.hypot(one.x - other.x, one.y - other.y);
      assert.ok(apart >= DOT_RADIUS * 2, `${one.id} and ${other.id} overlap`);
    }
  }
  // the lane grows with its tallest column, and the lanes do not overlap
  const [reviewed, reasoned, guess] = layout.lanes;
  assert.ok(reasoned.bottom - reasoned.top > reviewed.bottom - reviewed.top);
  assert.ok(reviewed.bottom <= reasoned.top && reasoned.bottom <= guess.top && guess.bottom === layout.axisY);
  assert.ok(dots.every((dot) => dot.y - DOT_RADIUS >= reasoned.top && dot.y + DOT_RADIUS <= reasoned.bottom));
});

test("each lane holds its own decisions, and an empty lane stays", () => {
  const layout = layoutStrip([decision("r", "2025-03-18"), decision("g", "2025-03-21", "guess"), decision("x", "2026-03-01", "reviewed")]);
  assert.deepEqual(layout.lanes.map((lane) => [lane.lane, lane.count]), [["reviewed", 1], ["reasoned", 1], ["guess", 1]]);
  const byId = Object.fromEntries(layout.dots.map((dot) => [dot.id, dot]));
  assert.ok(byId.x.y < byId.r.y && byId.r.y < byId.g.y);
  assert.equal(layoutStrip([decision("only", "2025-03-18", "guess")]).lanes[0].count, 0);
});

test("a window of change is a band, clipped to the strip", () => {
  const layout = layoutStrip([decision("a", "2025-03-01"), decision("b", "2026-06-01")], [
    { from: "2025-02-28", to: "2025-03-31" },
    { from: "2020-01-01", to: "2020-06-01" },
    { from: "2026-05-01", to: "2030-01-01" },
  ]);
  assert.equal(layout.bands.length, 2, "the window before the strip is dropped");
  const [first, second] = layout.bands;
  assert.ok(first.width > 0 && first.x >= layout.left);
  assert.ok(Math.abs(second.x + second.width - layout.right) < 1, "the open window ends at the edge");
});

test("one decision alone still gets an axis with quarter marks", () => {
  const layout = layoutStrip([decision("only", "2025-03-18")]);
  assert.equal(layout.dots.length, 1);
  assert.ok(layout.ticks.length >= 1 && layout.ticks.every((tick) => /^\d{4}-\d{2}$/.test(tick.label)));
  assert.equal(layoutStrip([]).dots.length, 0);
});
