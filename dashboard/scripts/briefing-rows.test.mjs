// The topics of the briefing and the change to look at first (src/lib/briefingRows.ts).
// Run: node --test scripts/briefing-rows.test.mjs

import assert from "node:assert/strict";
import { test } from "node:test";

const { cycleCounts, endpointCounts, largeLimit, lookFirst, newUsages, sectionOf, topicsOf } = await import("../src/lib/briefingRows.ts");

const candidate = (type, over = {}) => ({ type, tier: 3, unusual: true, direction: "worse", roles: ["cto"], title: "", value: null, of: null, unit: "", usual: null, facts: [], modules: [], entries: [], more: 0, ...over });
const entry = (ref, over = {}) => ({ ref, note: null, title: "Development: Add an entry point", date: "", labels: [], modules: [], files: null, url: "", detail: "", ...over });
const tile = (type, rows, why = "") => ({ type, candidates: [type], title: "", rows: rows.map(([text, tag]) => ({ text, note: null, tag })), why, measured: false });

test("a candidate stands under the question its direction and tier give", () => {
  assert.equal(sectionOf(candidate("structure", { tier: 1 }), null), "wrong");
  assert.equal(sectionOf(candidate("bug-reports"), null), "wrong");
  assert.equal(sectionOf(candidate("structure", { direction: "better" }), null), "happened");
  assert.equal(sectionOf(candidate("endpoints", { direction: "neutral" }), null), "happened");
  assert.equal(sectionOf(candidate("large-change", { tier: 2 }), null), "watch");
  assert.equal(sectionOf(candidate("ai-marker", { direction: "neutral" }), tile("ai-marker", [["x", "same"]])), "happened");
});

test("a tile gives the sentences, the facts give the statement when the first row does not state the figure", () => {
  const worse = candidate("structure", { tier: 1, value: 16, title: "Since 28 Oct 2026: 16 new dependencies between modules; 1 module joined a cycle" });
  const better = candidate("structure", { direction: "better", unusual: false, value: 6, title: "6 dependencies between modules are gone" });
  const bugs = candidate("bug-reports", { value: 77, title: "77 issues with the label bug" });
  const usual = candidate("ai-marker", { unusual: false, direction: "neutral", title: "33 of 344 pull requests opened with an AI marker" });
  const topics = topicsOf([worse, bugs, usual, better], [
    tile("structure", [["core uses atlas now.", "watch"]], "A written target for the module structure is broken"),
    tile("bug-reports", [["77 issues with the label bug opened since 28 Oct 2026.", "watch"], ["#1 says x.", "watch"]], "Several reports touch grading"),
  ]);
  assert.deepEqual(topics.wrong.map((topic) => topic.key), ["structure", "bug-reports"]);
  assert.equal(topics.wrong[0].statement, "16 new dependencies between modules.");
  // No rule broke, so the false sentence of the model is replaced by what the program measured.
  assert.equal(topics.wrong[0].why, "The structure of the modules got worse.");
  assert.equal(topics.wrong[0].rows.length, 1);
  assert.equal(topics.wrong[1].statement, "77 issues with the label bug opened since 28 Oct 2026.");
  assert.equal(topics.wrong[1].rows.length, 1);
  // Good news gets a row although it is not unusual and no tile told it.
  assert.deepEqual(topics.happened.map((topic) => [topic.key, topic.good]), [["structure-better", true]]);
  assert.deepEqual(topics.usual, [usual]);
});

test("the sentence about a broken rule stays when a rule broke", () => {
  const topics = topicsOf([candidate("structure", { tier: 1, value: 2 }), candidate("rule-break", { tier: 1 })], [tile("structure", [["a uses b now.", "watch"]], "A written target is broken")]);
  assert.equal(topics.wrong[0].why, "A written target is broken.");
});

test("the statement the model wrote for the role is the sentence of the topic", () => {
  const worse = candidate("structure", { tier: 1, title: "Since 28 Oct 2026: 16 new dependencies between modules" });
  const told = (statement) => ({ ...tile("structure", [["core uses atlas now.", "watch"]], "The structure got worse"), statement });
  const topics = topicsOf([worse], [told("The module structure got worse: 16 new dependencies between modules")]);
  assert.equal(topics.wrong[0].statement, "The module structure got worse: 16 new dependencies between modules.");
  // every row stays evidence: none of them is the statement
  assert.equal(topics.wrong[0].rows.length, 1);
  // a statement that calls a rule broken when none broke gives way to what the program measured
  assert.equal(topicsOf([worse], [told("A written rule is broken by 16 new dependencies")]).wrong[0].statement, "16 new dependencies between modules.");
  // a tile the program built, or one of an earlier note, has no statement
  assert.equal(topicsOf([worse], [told("")]).wrong[0].statement, "16 new dependencies between modules.");
});

test("a topic that answers a standing question of the role gets a row inside the usual range", () => {
  const review = candidate("review", { unusual: false, direction: "neutral", title: "3 of 120 pull requests merged without an approval", facts: ["In the 30 days before, 2 of 110 had none"] });
  const bugs = candidate("bug-reports", { unusual: false, direction: "neutral", title: "4 new bug reports" });
  const usual = topicsOf([review, bugs], []);
  assert.deepEqual([usual.watch.length, usual.usual], [0, [review, bugs]]);
  const standing = topicsOf([review, bugs], [], [review, bugs], new Set(["review"]));
  assert.deepEqual(standing.watch.map((topic) => [topic.key, topic.statement, topic.why]), [["review", "3 of 120 pull requests merged without an approval.", "In the 30 days before, 2 of 110 had none."]]);
  assert.deepEqual(standing.usual, [bugs]);
});

test("the numbers of the charts are read from the measured sentences", () => {
  assert.deepEqual(cycleCounts(["64 of 68 modules sit in a dependency cycle (65 of 67 on 28 Oct 2026)"]), { now: [64, 68], before: [65, 67], when: "28 Oct 2026" });
  assert.equal(cycleCounts(["nothing"]), null);
  assert.deepEqual(newUsages(candidate("structure", { entries: [entry("module:core", { title: "New usage: core uses atlas" }), entry("module:x", { title: "Cycle grew" })] })), [["core", "atlas"]]);
  assert.equal(largeLimit(candidate("large-change", { title: "5 merged changes touched 1,345 file paths or more" })), 1345);
  assert.deepEqual(endpointCounts(candidate("endpoints", { title: "118 endpoints added, 12 removed and 13 moved since 28 Oct 2026" })), { added: 118, removed: 12, moved: 13 });
});

test("look first names the change that is large and has no approval, and nothing on other days", () => {
  const large = candidate("large-change", {
    title: "5 merged changes touched 345 file paths or more",
    entries: [entry("pr:14808", { files: 1092, detail: "1,092 file paths in 34 modules, touched 22 of the 40 ranked hotspot files" }), entry("pr:14776", { files: 1509 })],
  });
  const review = candidate("review", { value: 25, of: 292, entries: [entry("pr:14808", { files: 1092 })] });
  const facts = { candidates: [large, review], known: ["64 of 68 modules sit in a dependency cycle (65 of 67 on 28 Oct 2026)"] };
  const look = lookFirst(facts);
  assert.equal(look.number, "#14808");
  assert.equal(look.title, "Add an entry point");
  assert.equal(look.why, "It changed 1,092 file paths in 34 modules, touched 22 of the 40 hotspot files and was merged without an approval.");
  assert.deepEqual([look.limit, look.modules, look.modulesOf, look.hot, look.hotOf, look.unapproved], [345, 34, 68, 22, 40, true]);
  assert.deepEqual(look.unapprovedShare, [25, 292]);
  assert.equal(lookFirst({ candidates: [large], known: [] }), null);
});
