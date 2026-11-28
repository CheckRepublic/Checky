// Tests of the grouping of the sources of a decision (src/lib/decisionSources.ts). Run: pnpm test:decisions
import assert from "node:assert/strict";
import { test } from "node:test";

const { groupSources, sourceSummary } = await import("../src/lib/decisionSources.ts");

const note = (id, kind, payload, summary = "") => ({ id, kind, payload, summary });
const change = note("n_change", "change", { pr_number: 12814, title: "`Development`: Split shared client module", change_id: "pr:12814" });
const pull = note("n_pull", "github.pull_request", { number: 12814, title: "`Development`: Split shared client module" });
const issue = note("n_issue", "github.issue", { number: 7773, title: "Add a lint rule" });
const commit = note("n_commit", "change", { title: "Rework pricing", change_id: "commit:0a1b2c3d4e5f", commits: ["0a1b2c3d4e5f60718293a4b5c6d7e8f901234567"] });
const point = note("n_point", "drift.changepoint", { window_from: "2026-03-31", window_to: "2026-06-28" });
const item = note("n_item", "drift.item", { title: "New usage" });
const review = note("n_review", "adr.review", { verdict: "confirmed" });

test("a pull request cited as change and as pull request is one row, and it opens the change", () => {
  for (const order of [[change, pull], [pull, change]]) {
    const groups = groupSources(order, ["n_pull"], "ls1intum/Artemis");
    assert.equal(groups.pulls.length, 1);
    const [row] = groups.pulls;
    assert.equal(row.note.id, "n_change");
    assert.equal(row.label, "PR #12814");
    assert.equal(row.title, "Split shared client module", "the label in back-ticks is dropped");
    assert.equal(row.url, "https://github.com/ls1intum/Artemis/pull/12814");
    assert.equal(row.statesReason, true, "the reason was named on the pull request note");
  }
});

test("issues, lone commits, measurements and the rest have groups of their own", () => {
  const groups = groupSources([item, review, commit, issue, point, pull], [], "ls1intum/Artemis");
  assert.deepEqual(groups.issues.map((row) => [row.label, row.url]), [["Issue #7773", "https://github.com/ls1intum/Artemis/issues/7773"]]);
  assert.deepEqual(groups.commits.map((row) => [row.label, row.title]), [["0a1b2c3d4e", "Rework pricing"]]);
  assert.ok(groups.commits[0].url.endsWith("/commit/0a1b2c3d4e5f60718293a4b5c6d7e8f901234567"));
  assert.deepEqual([groups.changepoints.length, groups.measurements.length, groups.other.map((entry) => entry.id)], [1, 1, ["n_review"]]);
  assert.equal(groups.pulls[0].statesReason, false);
  assert.equal(sourceSummary(groups), "1 pull request, 1 issue, 1 commit, 2 measurements");
});

test("without a repository on GitHub a row has no link, and no source gives an empty summary", () => {
  assert.equal(groupSources([change]).pulls[0].url, null);
  assert.equal(sourceSummary(groupSources([])), "");
});
