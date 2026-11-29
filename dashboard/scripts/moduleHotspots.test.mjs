// The data of the chart "Modules to be careful with" on the page "Insights" (src/lib/moduleHotspots.ts),
// read from metric.value notes of module scope.
// Run: node --test scripts/moduleHotspots.test.mjs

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

const { moduleHotspots, moduleScale, namedModules, placeNames, axisEnd, rootTicks } = await import("../src/lib/moduleHotspots.ts");

const snap = (frame, date, label = frame) => ({ frame, date, label, commit: frame, key: true });
const metric = (frame, module, name, value, scope = "module") => ({
  id: `${frame}-${module}-${name}`,
  frame,
  kind: "metric.value",
  subject: [{ type: "module", ref: module }],
  payload: { metric: name, scope, value },
});
const full = (frame, module, commits, complexity, loc, cycle) => [
  metric(frame, module, "module.churn_12m", commits),
  metric(frame, module, "module.complexity", complexity),
  metric(frame, module, "module.loc", loc),
  ...(cycle === undefined ? [] : [metric(frame, module, "module.in_cycle", cycle)]),
];

test("the newest snapshot with module metrics wins, not the order of the list", () => {
  const notes = [
    ...full("old", "core", 10, 100, 1000, 1),
    ...full("old", "exam", 5, 50, 500, 0),
    ...full("old", "text", 1, 5, 50, 0),
    ...full("new", "core", 30, 300, 3000, 1),
    ...full("new", "exam", 6, 60, 600, 0),
    ...full("new", "text", 2, 0, 18, 1),
    // a light snapshot that only has lines of code
    metric("light", "core", "module.loc", 4000),
  ];
  const result = moduleHotspots(notes, [snap("new", "2026-11-28T00:00:00Z", "head"), snap("light", "2026-11-29T00:00:00Z"), snap("old", "2025-02-28T00:00:00Z")]);
  assert.equal(result.snapshot.frame, "new");
  assert.deepEqual(
    result.modules.map((point) => [point.module, point.commits, point.complexity, point.loc, point.inCycle]),
    [
      ["core", 30, 300, 3000, true],
      ["exam", 6, 60, 600, false],
      ["text", 2, 0, 18, true],
    ],
  );
  assert.equal(result.hasCycles, true);
});

test("no module metrics, or too few modules: nothing to draw", () => {
  assert.equal(moduleHotspots([], [snap("a", "2026-01-01")]), null);
  assert.equal(moduleHotspots([...full("a", "core", 1, 1, 1, 0), ...full("a", "exam", 1, 1, 1, 0)], [snap("a", "2026-01-01")]), null);
  // repo scope and modules with a missing metric do not count
  const notes = [...full("a", "core", 1, 1, 1), metric("a", "x", "module.churn_12m", 3), metric("a", "y", "module.loc", 3, "repo"), ...full("a", "z", 1, 1, 1)];
  assert.equal(moduleHotspots(notes, [snap("a", "2026-01-01")]), null);
});

test("without in_cycle values the chart has no cycle mark", () => {
  const notes = [...full("a", "core", 9, 90, 900), ...full("a", "exam", 3, 30, 300), ...full("a", "text", 1, 10, 100)];
  const result = moduleHotspots(notes, [snap("a", "2026-01-01")]);
  assert.equal(result.hasCycles, false);
  assert.ok(result.modules.every((point) => point.inCycle === null));
});

test("scales stay finite for a module with no complexity and no lines", () => {
  const modules = [
    { module: "core", commits: 308, complexity: 5505, loc: 45205, inCycle: true },
    { module: "config", commits: 1, complexity: 0, loc: 0, inCycle: false },
  ];
  const scale = moduleScale(modules);
  assert.equal(scale.xEnd, 400);
  assert.equal(scale.yEnd, 8000);
  assert.equal(scale.y(0), 0);
  assert.equal(scale.r(0), 4);
  assert.equal(scale.r(45205), 14);
  assert.ok(Number.isFinite(scale.x(1)));
  assert.equal(axisEnd(0), 1);
  assert.deepEqual(rootTicks(8000), [0, 1000, 2000, 4000, 8000]);
});

test("the modules far out get names, and the chosen module always gets one", () => {
  const modules = [
    { module: "core", commits: 300, complexity: 5000, loc: 40000, inCycle: true },
    { module: "exam", commits: 200, complexity: 3000, loc: 20000, inCycle: true },
    { module: "text", commits: 10, complexity: 100, loc: 500, inCycle: false },
    { module: "demo", commits: 1, complexity: 15, loc: 50, inCycle: false },
  ];
  const scale = moduleScale(modules);
  assert.deepEqual(namedModules(modules, scale, 2).map((point) => point.module), ["core", "exam"]);
  assert.deepEqual(namedModules(modules, scale, 2, "demo").map((point) => point.module), ["demo", "core", "exam"]);
  const names = placeNames(namedModules(modules, scale, 4), scale, 440, 280, 30);
  // core sits in the top right corner: its name stands to its left, inside the plot
  const core = names.find((name) => name.module === "core");
  assert.equal(core.side, "left");
  assert.ok(names.length >= 3);
});
