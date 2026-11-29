// The change behind a difference on the page "Drift" (src/lib/driftCause.ts), read from the payload of a drift.cause note.
// Run: node --test scripts/drift-cause.test.mjs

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

const { causeName, causeUrl, coverageSentence, parseDriftCause, pickCauseNote } = await import("../src/lib/driftCause.ts");

const entry = (change, over = {}) => ({ change, pr: change.startsWith("pr:") ? Number(change.slice(3)) : null, title: "Add an entry point", merged_at: "2026-03-01T10:00:00Z", lines: 1, ...over });
const payload = (over = {}) => ({
  from_commit: "aaa",
  to_commit: "bbb",
  method: "git blame of the import lines at the later snapshot, limited to the commits after the earlier snapshot",
  asked: 3,
  found: 2,
  items: {
    n_one: [entry("pr:14808", { lines: 1 }), entry("commit:c37be4d00808", { lines: 3 })],
    n_two: [entry("pr:12")],
  },
  ...over,
});

test("reads the entries and orders them by lines", () => {
  const causes = parseDriftCause(payload());
  assert.equal(causes.asked, 3);
  assert.equal(causes.found, 2);
  assert.deepEqual(
    causes.items.get("n_one").map((item) => item.change),
    ["commit:c37be4d00808", "pr:14808"],
  );
  assert.equal(causes.items.get("n_one")[0].pr, null);
  assert.equal(causes.items.get("n_two")[0].mergedAt, "2026-03-01T10:00:00Z");
});

test("a missing or broken payload gives null, broken entries are left out", () => {
  assert.equal(parseDriftCause(undefined), null);
  assert.equal(parseDriftCause({}), null);
  assert.equal(parseDriftCause({ items: { n_one: [] } }), null);
  assert.equal(parseDriftCause({ items: { n_one: "pr:1" } }), null);
  const causes = parseDriftCause({ items: { n_one: [{ title: "no change id" }, { change: "pr:7" }] } });
  assert.equal(causes.items.get("n_one").length, 1);
  // The number comes from the change id when the field is missing.
  assert.equal(causes.items.get("n_one")[0].pr, 7);
  assert.equal(causes.items.get("n_one")[0].lines, 0);
});

test("keeps at most five changes per difference", () => {
  const many = Array.from({ length: 8 }, (_, index) => entry(`pr:${index + 1}`, { lines: index }));
  const causes = parseDriftCause({ items: { n_one: many } });
  assert.deepEqual(
    causes.items.get("n_one").map((item) => item.pr),
    [8, 7, 6, 5, 4],
  );
});

test("picks the note of the pair, and none for a period added up from steps", () => {
  const notes = [
    { frame: "pair:a..b", payload: { from_commit: "a", to_commit: "b" } },
    { frame: "pair:c..d", payload: { from_commit: "c", to_commit: "d" } },
  ];
  assert.equal(pickCauseNote(notes, { frame: "pair:c..d", fromCommit: "c", toCommit: "d" }), notes[1]);
  assert.equal(pickCauseNote(notes, { frame: "pair:x", fromCommit: "a", toCommit: "b" }), notes[0]);
  assert.equal(pickCauseNote(notes, { frame: "", fromCommit: "a", toCommit: "b" }), null);
  assert.equal(pickCauseNote(notes, { frame: "pair:e..f", fromCommit: "e", toCommit: "f" }), null);
  assert.equal(pickCauseNote([], { frame: "pair:a..b", fromCommit: "a", toCommit: "b" }), null);
});

test("names and links a pull request, or the short commit", () => {
  const [commit, pr] = parseDriftCause(payload()).items.get("n_one");
  assert.equal(causeName(pr), "#14808");
  assert.equal(causeName(commit), "commit c37be4d");
  assert.equal(causeUrl("ls1intum/Artemis", pr), "https://github.com/ls1intum/Artemis/pull/14808");
  assert.equal(causeUrl("ls1intum/Artemis", commit), "https://github.com/ls1intum/Artemis/commit/c37be4d00808");
  assert.equal(causeUrl(undefined, pr), null);
  assert.equal(causeUrl("", commit), null);
});

test("states once per group how many differences name their change", () => {
  const causes = parseDriftCause(payload());
  const item = (id, type = "new_usage") => ({ note: { id }, type });
  assert.equal(coverageSentence(causes, [item("n_one"), item("n_two"), item("n_three")]), "2 of 3 name the change that introduced them.");
  assert.equal(coverageSentence(causes, [item("n_one"), item("n_two")]), "All 2 name the change that introduced them.");
  assert.equal(coverageSentence(causes, [item("n_one")]), "It names the change that introduced it.");
  // Other types cannot name a change, so they do not count.
  assert.equal(coverageSentence(causes, [item("n_one"), item("n_x", "edge_weight")]), "It names the change that introduced it.");
  assert.equal(coverageSentence(causes, [item("n_x", "edge_weight")]), "");
  assert.equal(coverageSentence(null, [item("n_one")]), "");
});
