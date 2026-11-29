// The colours and the co-change chords of the module map (src/lib/moduleFacts.ts), read from a module.facts note.
// Run: node --test scripts/moduleFacts.test.mjs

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

const { buildOverlay, loosePairs, loosePairsSummary, measureView, offeredMeasures, pairEdges, parseChords, parseColour, parseModuleFacts, windowWords } = await import(
  "../src/lib/moduleFacts.ts"
);

const row = (module, over = {}) => ({
  module,
  files: 10,
  loc: 2000,
  tested_files: 4,
  tested_share: 0.4,
  one_author_files: null,
  one_author_share: null,
  changes: 12,
  bug_fixes: 3,
  bug_fixes_per_kloc: 1.5,
  review_prs: 3,
  thin_prs: 1,
  thin_share: null,
  ...over,
});

const payload = (over = {}) => ({
  commit: "abc",
  window_from: "2025-11-28T00:00:00Z",
  window_to: "2026-11-28T00:00:00Z",
  modules: [row("core"), row("exam", { tested_files: 9, tested_share: 0.9, bug_fixes: 0, bug_fixes_per_kloc: 0 }), row("lecture", { tested_files: null, tested_share: null })],
  bug_rule: "A change is a bug fix when it has the label bug",
  bugs_measured: true,
  cochange: {
    min_shared: 5,
    max_modules: 8,
    changes: 40,
    skipped_wide: 2,
    pairs: [
      { a: "core", b: "exam", shared: 9, share: 0.75, depends: true },
      { a: "exam", b: "lecture", shared: 12, share: 0.5, depends: false },
      { a: "core", b: "gone", shared: 30, share: 0.9, depends: false },
      { a: "core", b: "lecture", shared: 6, share: 0.25, depends: false },
    ],
  },
  coverage: { test_map: true, ownership: false, review_records: 3, issues: true },
  ...over,
});

test("a payload without modules gives nothing, and a missing field reads as not measured", () => {
  assert.equal(parseModuleFacts(null), null);
  assert.equal(parseModuleFacts({ modules: [] }), null);
  const facts = parseModuleFacts({ modules: [{ module: "core", files: 3 }] });
  assert.equal(facts.modules[0].tested_share, null);
  assert.equal(facts.cochange, null);
  assert.deepEqual(offeredMeasures(facts), []);
  assert.equal(parseChords("cochange", facts), "uses");
  assert.equal(windowWords(facts), "in the twelve months before the snapshot");
});

test("only measures with a value for some module are offered", () => {
  const facts = parseModuleFacts(payload());
  assert.deepEqual(offeredMeasures(facts), ["untested", "bugs"]);
  assert.equal(parseColour("untested", offeredMeasures(facts)), "untested");
  assert.equal(parseColour("thin", offeredMeasures(facts)), "structure");
  assert.equal(parseColour(undefined, offeredMeasures(facts)), "structure");
  assert.equal(parseChords("cochange", facts), "cochange");
  assert.equal(parseChords("other", facts), "uses");
});

test("the measure is spread from the lowest to the highest value, a module without one is hollow", () => {
  const facts = parseModuleFacts(payload());
  const view = measureView(facts, "untested", ["core", "exam", "lecture", "unknown"]);
  assert.equal(view.low, "10%");
  assert.equal(view.high, "60%");
  assert.deepEqual(
    view.cells.map((cell) => cell.level),
    [1, 0, null, null],
  );
  assert.equal(view.cells[0].counts, "6 of 10 files without a test");
  assert.equal(view.cells[2].shown, "not measured");
  assert.match(view.summary, /^highest without a test: core 60%, exam 10%/);
  assert.ok(!view.summary.includes(". "));
});

test("one value for every module sits in the middle of the scale", () => {
  const facts = parseModuleFacts(payload({ modules: [row("core"), row("exam")] }));
  const view = measureView(facts, "bugs", ["core", "exam"]);
  assert.deepEqual(
    view.cells.map((cell) => cell.level),
    [0.5, 0.5],
  );
  assert.equal(view.cells[0].counts, "3 bug fixes in 2,000 lines of code");
  assert.match(view.sentence, /per 1,000 lines of code, from 2025-11-28 to 2026-11-28\. A change is a bug fix when it has the label bug\.$/);
});

test("pairs become edges of known modules, and the loose ones are listed strongest first", () => {
  const facts = parseModuleFacts(payload());
  const names = ["core", "exam", "lecture"];
  const { edges, loose, detail } = pairEdges(facts, names);
  assert.deepEqual(edges, [
    [0, 1, 9],
    [0, 2, 6],
    [1, 2, 12],
  ]);
  assert.deepEqual(loose, [false, true, true]);
  assert.equal(detail[1], "6 shared changes · 25% of the less changed one · neither uses the other");
  const pairs = loosePairs(facts, names);
  assert.deepEqual(
    pairs.map((pair) => `${pair.a}+${pair.b}`),
    ["exam+lecture", "core+lecture"],
  );
  assert.match(loosePairsSummary(pairs), /^most shared changes without a dependency: exam and lecture 12, core and lecture 6/);
  assert.equal(loosePairsSummary([]), "no pair without a dependency");
});

test("the overlay draws the structure and the uses unless the address asks for more", () => {
  const facts = parseModuleFacts(payload());
  const names = ["core", "exam", "lecture"];
  const plain = buildOverlay(facts, "n_1", names, undefined, undefined);
  assert.equal(plain.colour, "structure");
  assert.equal(plain.measure, null);
  assert.equal(plain.pairs, null);
  assert.deepEqual(plain.loose, []);
  assert.equal(plain.cochange, true);
  const both = buildOverlay(facts, "n_1", names, "bugs", "cochange");
  assert.equal(both.measure.cells.length, 3);
  assert.equal(both.pairs.edges.length, 3);
  assert.equal(both.loose.length, 2);
});
