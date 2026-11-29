// The API per module (src/lib/apiModules.ts): endpoint counts over the key snapshots, the modules that grew most,
// and the endpoints of one module from the attachment of an api.surface note.
// Run: node --test scripts/apiModules.test.mjs

import assert from "node:assert/strict";
import { test } from "node:test";

const { OUTSIDE_MODULES, apiTrend, moduleEndpoints, moduleGrowth, surfaceNoteOf } = await import("../src/lib/apiModules.ts");

const snap = (label, date, key = true) => ({ label, commit: `${label}-commit`, date, frame: `snap:${label}`, key });
const note = (id, frame, payload, valid_from = "2026-01-01T00:00:00Z") => ({ id, frame, payload, valid_from });

const snapshots = [snap("t0", "2025-02-28T13:58:56Z"), snap("2025-04", "2025-03-31T00:00:00Z", false), snap("prev", "2026-11-27T00:00:00Z"), snap("head", "2026-11-28T00:00:00Z")];

test("points follow the key snapshots, oldest first, and skip light ones and broken notes", () => {
  const notes = [
    note("n_head", "snap:head", { endpoints: 1506, commit: "head-commit", by_module: { exam: 90, "": 52, quiz: 29 } }),
    note("n_light", "snap:2025-04", { endpoints: 900 }),
    note("n_t0", "snap:t0", { endpoints: 896, commit: "t0-commit", by_module: { exam: 60, "": 40, quiz: 30, old: 5 } }),
    note("n_broken", "snap:prev", { endpoints: "many" }),
    note("n_unknown", "snap:gone", { endpoints: 1 }),
  ];
  const trend = apiTrend(notes, snapshots);
  assert.deepEqual(
    trend.points.map((point) => [point.id, point.endpoints]),
    [
      ["n_t0", 896],
      ["n_head", 1506],
    ],
  );
  assert.equal(trend.points[0].date, "2025-02-28T13:58:56Z");
  assert.deepEqual(
    trend.growth.map((row) => [row.name, row.before, row.now, row.difference]),
    [
      ["exam", 60, 90, 30],
      [OUTSIDE_MODULES, 40, 52, 12],
    ],
  );
});

test("a note matches its snapshot by commit when the frame differs", () => {
  const trend = apiTrend([note("n_a", "snap:other", { endpoints: 10, commit: "prev-commit" })], snapshots);
  assert.equal(trend.points[0].date, "2026-11-27T00:00:00Z");
  assert.equal(trend.points[0].frame, "snap:prev");
});

test("without snapshots the note dates stand in", () => {
  const trend = apiTrend([note("n_b", "f2", { endpoints: 5 }, "2026-02-01T00:00:00Z"), note("n_a", "f1", { endpoints: 3 }, "2025-02-01T00:00:00Z")], []);
  assert.deepEqual(
    trend.points.map((point) => point.id),
    ["n_a", "n_b"],
  );
  assert.deepEqual(trend.growth, []);
});

test("growth is empty for one point and keeps only the modules that gained, at most five", () => {
  assert.deepEqual(moduleGrowth([{ id: "a", frame: "a", commit: "", date: "2025-01-01", endpoints: 1, byModule: { a: 1 } }]), []);
  const first = { id: "a", frame: "a", commit: "", date: "2025-01-01", endpoints: 0, byModule: { a: 10, shrink: 9 } };
  const last = { id: "b", frame: "b", commit: "", date: "2026-01-01", endpoints: 0, byModule: { a: 11, b: 6, c: 5, d: 4, e: 3, f: 2, shrink: 1 } };
  assert.deepEqual(
    moduleGrowth([first, last]).map((row) => row.key),
    ["b", "c", "d", "e", "f"],
  );
});

test("no notes, no points", () => {
  assert.deepEqual(apiTrend([], snapshots), { points: [], growth: [] });
});

test("endpoints of one module come sorted by path and method, broken entries left out", () => {
  const attachment = {
    endpoints: [
      { method: "post", path: "/api/exam/b", handler: "create", file: "src/Exam.java", line: 12, module: "exam", source: "annotation" },
      { method: "GET", path: "/api/exam/b", handler: "get", file: "src/Exam.java", line: 8, module: "exam", source: "annotation" },
      { method: "GET", path: "/api/exam/a", handler: "list", file: "src/Exam.java", module: "exam" },
      { method: "GET", path: "/api/quiz", handler: "q", file: "src/Quiz.java", line: 3, module: "quiz" },
      { method: "GET", module: "exam" },
      "broken",
    ],
  };
  assert.deepEqual(
    moduleEndpoints(attachment, "exam").map((entry) => `${entry.method} ${entry.path} ${entry.line}`),
    ["GET /api/exam/a 0", "GET /api/exam/b 8", "POST /api/exam/b 12"],
  );
  assert.deepEqual(moduleEndpoints(null, "exam"), []);
  assert.deepEqual(moduleEndpoints({ endpoints: "none" }, "exam"), []);
});

test("the note of a snapshot is found by frame, then by commit", () => {
  const notes = [note("n_a", "snap:a", { commit: "c1" }), note("n_b", "snap:b", { commit: "c2" })];
  assert.equal(surfaceNoteOf(notes, "snap:b", "c1")?.id, "n_b");
  assert.equal(surfaceNoteOf(notes, "snap:x", "c1")?.id, "n_a");
  assert.equal(surfaceNoteOf(notes, undefined, undefined), undefined);
});
