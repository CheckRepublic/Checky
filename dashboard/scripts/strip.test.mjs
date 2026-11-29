// Tests of the layout of the decision strip (src/lib/decisionStrip.ts). Run: pnpm test:decisions
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const { layoutStrip, fullRange, zoomRange, panRange, confidenceLevels, atLeastConfident, DOT_RADIUS, MIN_SPAN } = await import("../src/lib/decisionStrip.ts");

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

test("a zoomed strip shows the decisions of its span and counts the others", () => {
  const all = [decision("a", "2024-01-10"), decision("b", "2025-03-18"), decision("c", "2025-03-21"), decision("d", "2026-10-30")];
  const march = { from: Date.parse("2025-03-01T00:00:00Z"), to: Date.parse("2025-04-01T00:00:00Z") };
  const layout = layoutStrip(all, [{ from: "2025-02-28", to: "2025-03-31" }], 1000, march);
  assert.deepEqual(layout.dots.map((dot) => dot.id), ["b", "c"]);
  assert.deepEqual([layout.earlier, layout.later], [1, 1]);
  const [b, c] = layout.dots;
  assert.ok(c.x - b.x > 60, "three days are far apart at this zoom, so nothing stacks");
  assert.equal(b.y, c.y);
  assert.ok(layout.ticks.length >= 2, "a month gets marks of its own");
  assert.equal(layout.bands.length, 1);
});

test("zooming keeps the point under the pointer, stays inside the whole span and has a shortest span", () => {
  const full = fullRange([decision("a", "2024-01-01"), decision("b", "2026-01-01")]);
  const whole = full.to - full.from;
  const half = zoomRange(full, full, 0.5, 0.25);
  assert.ok(Math.abs(half.to - half.from - whole / 2) < 1);
  assert.ok(Math.abs(half.from + (half.to - half.from) * 0.25 - (full.from + whole * 0.25)) < 1, "the anchor stays where it was");
  assert.deepEqual(zoomRange(half, full, 4), full, "zooming out past the whole span gives the whole span");
  let range = full;
  for (let i = 0; i < 40; i += 1) range = zoomRange(range, full, 0.5);
  assert.equal(Math.round(range.to - range.from), MIN_SPAN);
  const pushed = panRange(half, full, whole * 5);
  assert.equal(pushed.to, full.to);
  assert.ok(Math.abs(pushed.to - pushed.from - whole / 2) < 1, "panning past the edge keeps the span");
});

test("a column holds six decisions, the rest is counted above it until a zoom pulls it apart", () => {
  const crowd = Array.from({ length: 20 }, (_, index) => decision(`c${String(index).padStart(2, "0")}`, "2026-05-28"));
  const all = [decision("early", "2023-01-05"), ...crowd, decision("late", "2026-11-20")];
  const layout = layoutStrip(all);
  const drawn = layout.dots.filter((dot) => dot.id.startsWith("c"));
  assert.equal(drawn.length, 6);
  assert.deepEqual(layout.more.map((entry) => entry.count), [14]);
  const [count] = layout.more;
  assert.ok(count.y < Math.min(...drawn.map((dot) => dot.y)), "the count stands above the column");
  assert.ok(count.y - 6 >= layout.lanes[1].top, "and inside its lane");
  assert.equal(layout.lanes[1].count, 22, "the lane still counts every decision");
  assert.ok(layout.height < 260, "twenty decisions on one day do not make the strip taller than seven rows");

  // spread over a month and zoomed in, every one has a place again
  const spread = Array.from({ length: 20 }, (_, index) => decision(`s${index}`, `2026-05-${String(index + 1).padStart(2, "0")}`));
  const may = { from: Date.parse("2026-04-28T00:00:00Z"), to: Date.parse("2026-05-24T00:00:00Z") };
  assert.ok(layoutStrip([decision("early", "2023-01-05"), ...spread]).more.length > 0);
  const zoomed = layoutStrip([decision("early", "2023-01-05"), ...spread], [], 1000, may);
  assert.equal(zoomed.more.length, 0);
  assert.equal(zoomed.dots.length, 20);
});

test("a zoomed strip keeps the height of the whole one, so nothing below it moves", () => {
  const busy = Array.from({ length: 9 }, (_, index) => decision(`b${index}`, "2026-05-28"));
  const all = [decision("early", "2023-01-05"), ...busy, decision("g", "2025-03-21", "guess"), decision("late", "2026-11-20")];
  const whole = layoutStrip(all);
  const heights = Object.fromEntries(whole.lanes.map((lane) => [lane.lane, lane.bottom - lane.top]));
  const quiet = { from: Date.parse("2024-01-01T00:00:00Z"), to: Date.parse("2024-06-01T00:00:00Z") };
  assert.ok(layoutStrip(all, [], 1000, quiet).height < whole.height, "without the heights an empty span is lower");
  for (const range of [quiet, { from: Date.parse("2026-05-01T00:00:00Z"), to: Date.parse("2026-06-15T00:00:00Z") }]) {
    const zoomed = layoutStrip(all, [], 1000, range, heights);
    assert.equal(zoomed.height, whole.height);
    assert.deepEqual(zoomed.lanes.map((lane) => lane.baseline), whole.lanes.map((lane) => lane.baseline), "every lane keeps its line");
  }
});

test("the decision list is a flex container, so the sort order moves its rows", () => {
  // DecisionListControls sorts with the CSS order property, which a block container ignores
  const page = readFileSync(new URL("../src/app/[repo]/adrs/page.tsx", import.meta.url), "utf8");
  const list = page.match(/<ul id="decision-list" className="([^"]*)"/);
  assert.ok(list, "the page renders the list the controls sort");
  assert.ok(list[1].split(" ").includes("flex") && list[1].includes("flex-col"));
});

test("the confidence filter offers the values the list holds and keeps documented decisions", () => {
  assert.deepEqual(confidenceLevels([0.9, null, 0.4, 0.7, 0.9, null]), [0.4, 0.7, 0.9]);
  assert.deepEqual(confidenceLevels([null, null]), []);
  assert.ok(atLeastConfident(0.7, 0.7) && atLeastConfident(0.9, 0.7));
  assert.ok(!atLeastConfident(0.4, 0.7));
  assert.ok(atLeastConfident(null, 0.9), "a decision on record has no confidence and always stays");
  assert.ok(atLeastConfident(0.4, 0), "no filter, every decision");
});
