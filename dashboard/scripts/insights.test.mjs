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

const { changeName, parseInsights, restSentence, rowSentence } = await import("../src/lib/insightsFacts.ts");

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
