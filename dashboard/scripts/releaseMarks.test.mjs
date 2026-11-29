// Releases as marks on the time axes of the drift page (src/lib/releaseMarks.ts), read from deploy.event notes.
// Run: node --test scripts/releaseMarks.test.mjs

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

const { marksBetweenSnapshots, marksOnTime, releaseCaption, releaseClause, releasesOf, releasesWithin, releaseSentence, releaseTitle } = await import("../src/lib/releaseMarks.ts");

const note = (payload) => ({ payload });
const release = (name, created_at) => note({ type: "release", name, created_at, environment: null, sha: "abc" });
const t = (iso) => Date.parse(iso);

test("only releases with a name and a date are kept, oldest first", () => {
  const releases = releasesOf([
    release("10.8", "2026-11-24T23:33:04Z"),
    note({ type: "deployment", name: "playwright-e2e-tests", created_at: "2026-11-28T18:59:21Z" }),
    release("9.9.8", "2026-11-20T10:00:00Z"),
    release("", "2026-11-21T10:00:00Z"),
    release("broken", "not a date"),
    note({ type: "release", created_at: "2026-11-22T10:00:00Z" }),
  ]);
  assert.deepEqual(
    releases.map((entry) => entry.name),
    ["9.9.8", "10.8"],
  );
});

test("without release notes nothing is marked and every text is empty", () => {
  const releases = releasesOf([note({ type: "deployment", name: "staging", created_at: "2026-11-28T18:59:21Z" })]);
  assert.deepEqual(releases, []);
  assert.deepEqual(marksOnTime(releases, 0, Date.now(), (time) => time), []);
  assert.deepEqual(marksBetweenSnapshots(releases, [1, 2], [0, 100]), []);
  assert.equal(releaseCaption([]), "");
  assert.equal(releaseSentence([]), "");
  assert.equal(releaseClause([]), "");
});

test("a true time axis keeps the releases inside its span, its ends included", () => {
  const releases = releasesOf([release("a", "2026-01-01T00:00:00Z"), release("b", "2026-02-01T00:00:00Z"), release("c", "2026-03-01T00:00:00Z")]);
  const marks = marksOnTime(releases, t("2026-02-01T00:00:00Z"), t("2026-03-01T00:00:00Z"), (time) => (time - t("2026-02-01T00:00:00Z")) / 1e6);
  assert.deepEqual(
    marks.map((mark) => mark.name),
    ["b", "c"],
  );
  assert.equal(marks[0].x, 0);
  assert.deepEqual(releasesWithin(releases, t("2026-03-02T00:00:00Z"), t("2026-01-01T00:00:00Z")), []);
});

test("on evenly spaced snapshots a release sits between its two snapshots by its share of their time", () => {
  const times = [t("2026-01-01T00:00:00Z"), t("2026-01-11T00:00:00Z"), t("2026-01-11T00:00:00Z"), t("2026-01-12T00:00:00Z")];
  const xs = [0, 100, 200, 300];
  const releases = releasesOf([
    release("before", "2025-12-31T00:00:00Z"),
    release("first", "2026-01-01T00:00:00Z"),
    release("quarter", "2026-01-03T12:00:00Z"),
    release("same day", "2026-01-11T00:00:00Z"),
    release("half", "2026-01-11T12:00:00Z"),
    release("last", "2026-01-12T00:00:00Z"),
    release("after", "2026-01-13T00:00:00Z"),
  ]);
  const marks = marksBetweenSnapshots(releases, times, xs);
  assert.deepEqual(
    marks.map((mark) => [mark.name, mark.x]),
    [
      ["first", 0],
      ["quarter", 25],
      // Two snapshots at the same time: the release goes to the step after them.
      ["same day", 200],
      ["half", 250],
      ["last", 300],
    ],
  );
});

test("the caption counts the marked releases and names the newest by date", () => {
  const releases = releasesOf([release("10.7", "2026-11-10T10:00:00Z"), release("10.8", "2026-11-24T23:33:04Z"), release("9.9.8", "2026-11-20T10:00:00Z"), release("10.6", "2024-10-02T10:00:00Z")]);
  assert.equal(releaseCaption(releases), "4 releases since Oct 2024, the newest 10.8 on 24 Nov 2026");
  assert.equal(releaseSentence(releases), "Ticks on the axis: 4 releases since Oct 2024, the newest 10.8 on 24 Nov 2026.");
  assert.equal(releaseClause(releases), "4 releases marked, newest 10.8 on 24 Nov 2026");
  assert.ok(!releaseClause(releases).includes(". "));
  assert.equal(releaseCaption(releases.slice(0, 1)), "1 release, 10.6 on 2 Oct 2024");
  assert.equal(releaseTitle(releases[0]), "Release 10.6, 2 Oct 2024");
});
