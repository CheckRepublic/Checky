// The chart data of the page "Insights" (src/lib/insightsFacts.ts), read from the payload of an insights.facts note.
// Run: node --test scripts/insights.test.mjs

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

const { areaOf, areaSentence, carried, cellWords, changeName, changesOf, monthName, outlinedSentence, parseInsights, restSentence, rowSentence, shareStep } = await import("../src/lib/insightsFacts.ts");

const cell = (name, group) => ({ name, group });
const row = (ref, over = {}) => ({ ref, title: "Add an entry point", url: "", files: 3, changed: ["core"], uses: [], reach: 1, signs: [], ...over });
const widest = (over = {}) => ({
  modules: [cell("core", "server"), cell("exam", "server"), cell("client-core", "client")],
  sign_kinds: ["large", "unapproved"],
  rows: [row("pr:14808", { changed: ["client-core"], uses: ["core", "exam"], reach: 3, signs: ["large", "unapproved"] })],
  rest: { merges: 10, reaching: 5, reach_min: 1, reach_max: 4, no_module: 5 },
  ...over,
});

test("the modules stand in their groups, in the order of the note", () => {
  const { widest: chart } = parseInsights({ compare: "prev", widest: widest() });
  assert.deepEqual(chart.groups, [
    { name: "server", modules: ["core", "exam"] },
    { name: "client", modules: ["client-core"] },
  ]);
  assert.deepEqual(chart.signKinds, ["large", "unapproved"]);
  assert.deepEqual(chart.rows[0].uses, ["core", "exam"]);
  const one = parseInsights({ widest: widest({ modules: [cell("a", ""), cell("b", "")] }) }).widest;
  assert.deepEqual(one.groups, [{ name: "", modules: ["a", "b"] }]);
});

test("a note without the part, without modules or without rows gives no chart", () => {
  assert.equal(parseInsights({}).widest, null);
  assert.equal(parseInsights({ widest: null }).widest, null);
  assert.equal(parseInsights({ widest: widest({ rows: [] }) }).widest, null);
  assert.equal(parseInsights({ widest: widest({ modules: [] }) }).widest, null);
  assert.equal(parseInsights({ widest: widest({ rows: [{ title: "no ref" }] }) }).widest, null);
});

test("a change is named by its pull request, or by its commit", () => {
  assert.equal(changeName("pr:14808"), "#14808");
  assert.equal(changeName("commit:1a2b3c4d5e6f"), "commit 1a2b3c4");
});

test("the line under the chart counts the merges without a row", () => {
  assert.equal(restSentence({ merges: 10, reaching: 5, reachMin: 1, reachMax: 4, noModule: 5 }), "10 more merges: 5 reach 1 to 4 modules, 5 change no module code.");
  assert.equal(restSentence({ merges: 1, reaching: 1, reachMin: 1, reachMax: 1, noModule: 0 }), "1 more merge: 1 reaches 1 module.");
  assert.equal(restSentence({ merges: 2, reaching: 0, reachMin: null, reachMax: null, noModule: 2 }), "2 more merges: 2 change no module code.");
  assert.equal(restSentence({ merges: 0, reaching: 0, reachMin: null, reachMax: null, noModule: 0 }), "");
});

test("a row reads as one sentence for a screen reader", () => {
  const { widest: chart } = parseInsights({ widest: widest() });
  assert.equal(rowSentence(chart.rows[0]), "#14808 reaches 3 modules; it changed 1 module; 2 more modules import a file it changed; 2 warning signs: large change, merged without an approval.");
  assert.equal(rowSentence({ ...chart.rows[0], uses: [], reach: 1, signs: [] }), "#14808 reaches 1 module; it changed 1 module; no warning sign.");
});

const cellOf = (merges, share = null, same = false) => ({ merges, share, same });
const areas = (over = {}) => ({
  months: ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11"],
  recent_from: "2026-08",
  min_month_merges: 3,
  busy_merges: 20,
  rows: [{ area: "core", merges: 60, owner: "one person", cells: [cellOf(10, 0.3), cellOf(2), cellOf(20, 0.8, true), cellOf(8, 0.5), cellOf(20, 0.76, true)] }],
  same_top: { areas: 32, of: 32 },
  owner_is_top: { areas: 7, of: 14 },
  ...over,
});

test("the areas hold one cell per month, and a row that does not is left out", () => {
  const chart = parseInsights({ areas: areas() }).areas;
  assert.deepEqual(chart.rows[0].cells[2], { month: "2026-09", merges: 20, share: 0.8, same: true });
  assert.deepEqual([chart.recentFrom, chart.minMonthMerges, chart.busyMerges], ["2026-08", 3, 20]);
  assert.deepEqual([chart.sameTop, chart.ownerIsTop], [{ areas: 32, of: 32 }, { areas: 7, of: 14 }]);
  assert.equal(parseInsights({}).areas, null);
  assert.equal(parseInsights({ areas: areas({ rows: [{ area: "core", cells: [cellOf(1)] }] }) }).areas, null);
  // Without a CODEOWNERS file there is no owner label and no figure about it.
  const bare = parseInsights({ areas: areas({ owner_is_top: null, rows: [{ ...areas().rows[0], owner: null }] }) }).areas;
  assert.deepEqual([bare.ownerIsTop, bare.rows[0].owner], [null, null]);
  // An owner label the page does not know is not printed: it could be anything.
  assert.equal(parseInsights({ areas: areas({ rows: [{ ...areas().rows[0], owner: "somebody" }] }) }).areas.rows[0].owner, null);
});

test("a month is named without a locale, and a share has one of four steps", () => {
  assert.deepEqual([monthName("2026-08"), monthName("2026-08", true), monthName("2025-01", true)], ["Aug", "Aug 2026", "Jan 2025"]);
  assert.deepEqual([0.1, 0.39, 0.4, 0.59, 0.6, 0.79, 0.8, 1].map(shareStep), [0, 0, 1, 1, 2, 2, 3, 3]);
});

test("a cell and a row read as sentences that name no person", () => {
  const chart = parseInsights({ areas: areas() }).areas;
  const [july, august, september] = chart.rows[0].cells;
  assert.equal(cellWords(july, chart), "Jul 2026: 10 merges, 30% by the top author");
  assert.equal(cellWords(august, chart), "Aug 2026: 2 merges, too few for a share");
  assert.equal(cellWords(september, chart), "Sep 2026: 20 merges, 80% by the top author, the same person as since Aug 2026");
  assert.equal(cellWords({ month: "2026-08", merges: 0, share: null, same: false }, chart), "Aug 2026: no merge");
  assert.equal(
    areaSentence(chart.rows[0], chart),
    "core: 60 merges since Jul 2026; since Aug 2026 the top author of a month made 80%, 50%, 76% of the merges; 2 of 3 times the same person; one person carries it, with 65% of the merges.",
  );
});

test("a module lists its newest changes, and a note without the field has no list", () => {
  const change = (ref, modules) => ({ ref, title: "Add x", url: "", day: "2026-11-27", modules });
  const { byModule, groups } = parseInsights({
    widest: widest(),
    by_module: { per_module: 2, rows: [change("pr:3", ["core"]), change("pr:2", ["core", "exam"]), change("pr:1", ["core", "exam"]), change("", ["core"])] },
  });
  assert.deepEqual(changesOf(byModule, "core").map((row) => row.ref), ["pr:3", "pr:2"]);
  assert.deepEqual(changesOf(byModule, "exam").map((row) => row.ref), ["pr:2", "pr:1"]);
  assert.deepEqual(changesOf(byModule, "client-core"), []);
  assert.equal(parseInsights({ widest: widest() }).byModule, null);
  // the groups are read without a row of the widest merges too
  assert.equal(parseInsights({ widest: widest({ rows: [] }) }).widest, null);
  assert.deepEqual(parseInsights({ widest: widest({ rows: [] }) }).groups, groups);
});

test("the area of a module is its name without the group in front", () => {
  const { groups } = parseInsights({ widest: widest() });
  assert.equal(areaOf("client-core", groups), "core");
  assert.equal(areaOf("exam", groups), "exam");
  assert.equal(areaOf("unknown-module", groups), "unknown-module");
});

test("the sentence of the outlined module counts a merge once", () => {
  const rows = [row("pr:1", { changed: ["core"], uses: ["exam"] }), row("pr:2", { changed: ["core"], uses: [] }), row("pr:3", { changed: ["exam"], uses: ["core"] })];
  assert.equal(outlinedSentence("core", rows), "core is outlined: 2 of these 3 merges changed it, 1 more changed a file it imports.");
  assert.equal(outlinedSentence("exam", rows.slice(0, 2)), "exam is outlined: 1 of these 2 merges changed a file it imports.");
  assert.equal(outlinedSentence("client-core", rows), "client-core is outlined: none of these 3 merges reaches it.");
  assert.equal(outlinedSentence("core", rows.slice(0, 1)), "core is outlined: the merge changed it.");
});
