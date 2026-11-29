// The AI markers per month on the page "Before/after" (src/lib/aiMonths.ts), read from the "ai" block of a work.facts note.
// Run: node --test scripts/aiMonths.test.mjs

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

const { MAX_TOOLS, monthLabel, pickWorkFacts, readAiMonths, shiftMonth } = await import("../src/lib/aiMonths.ts");

const month = (m, changes, of, byTool = {}) => ({ month: m, changes, of, by_tool: byTool });

function payload(rows, extra = {}) {
  return {
    window_from: "2023-01-03T10:00:00Z",
    window_to: "2026-11-28T17:54:47Z",
    months: [],
    mix: { by: null, kinds: ["other"], rows: [] },
    ai: { tools: ["Claude", "Copilot"], first: "2025-03-24T11:40:16Z", rows },
    bugs: null,
    ...extra,
  };
}

test("no ai block, no note or no marked change draws nothing", () => {
  assert.equal(readAiMonths(null), null);
  assert.equal(readAiMonths({}), null);
  assert.equal(readAiMonths({ ai: null }), null);
  assert.equal(readAiMonths({ ai: { tools: [], rows: [] } }), null);
  assert.equal(readAiMonths(payload([month("2025-03", 0, 100)])), null);
  assert.equal(readAiMonths({ ai: "broken" }), null);
});

test("the chart starts at the month of the first marker and fills a missing month", () => {
  const data = readAiMonths(
    payload([month("2025-01", 0, 90), month("2025-02", 0, 80), month("2025-03", 2, 100, { Claude: 2 }), month("2025-05", 4, 100, { Claude: 3, Copilot: 1 }), month("2025-06", 1, 50, { Copilot: 1 })]),
  );
  assert.deepEqual(
    data.rows.map((row) => [row.month, row.changes]),
    [
      ["2025-03", 2],
      ["2025-04", 0],
      ["2025-05", 4],
      ["2025-06", 1],
    ],
  );
  assert.equal(data.rows[1].of, null);
  assert.equal(data.rows[1].share, null);
  assert.deepEqual(data.rows[2].layers, [3, 1]);
  assert.equal(data.total, 7);
});

test("the newest month is partial unless the newest change is on its last day", () => {
  const rows = [month("2026-10", 6, 120, { Claude: 6 }), month("2026-11", 3, 80, { Claude: 3 })];
  const partial = readAiMonths(payload(rows));
  assert.equal(partial.partialLast, true);
  assert.equal(partial.newest.month, "2026-10");
  const over = readAiMonths(payload(rows, { window_to: "2026-11-30T21:00:00Z" }));
  assert.equal(over.partialLast, false);
  assert.equal(over.newest.month, "2026-11");
  assert.equal(over.newest.share, 3 / 80);
});

test("the earlier figure is twelve months back, or the first month when the history is shorter", () => {
  const long = [];
  for (let i = 0; i < 20; i += 1) long.push(month(shiftMonth("2025-03", i), i + 1, 100, { Claude: i + 1 }));
  const data = readAiMonths(payload(long));
  // rows 2025-03 .. 2026-10; window_to in November, so October is the newest full month
  assert.equal(data.newest.month, "2026-10");
  assert.equal(data.earlier.month, "2025-10");
  assert.equal(data.earlier.yearBefore, true);
  assert.equal(data.earlier.changes, 8);

  const short = readAiMonths(payload([month("2026-06", 2, 50, { Claude: 2 }), month("2026-07", 5, 50, { Claude: 5 }), month("2026-11", 1, 9, { Claude: 1 })]));
  assert.equal(short.newest.month, "2026-10");
  assert.equal(short.earlier.month, "2026-06");
  assert.equal(short.earlier.yearBefore, false);

  const one = readAiMonths(payload([month("2026-11", 1, 9, { Claude: 1 })], { window_to: "2026-11-30T12:00:00Z" }));
  assert.equal(one.newest.month, "2026-11");
  assert.equal(one.earlier, null);
});

test("the top tool is counted over all markers, and tools beyond the drawn ones join the rest", () => {
  const tools = ["A", "B", "C", "D", "E", "F"];
  const data = readAiMonths({
    window_to: "2026-02-10T00:00:00Z",
    ai: {
      tools,
      first: "2026-01-02",
      rows: [month("2026-01", 12, 40, { A: 1, B: 5, C: 2, D: 1, E: 2, F: 1 }), month("2026-02", 3, 10, { B: 3 })],
    },
  });
  assert.equal(data.tools.length, MAX_TOOLS);
  assert.equal(data.tools[0], "B");
  assert.equal(data.top.tool, "B");
  assert.equal(data.top.count, 8);
  assert.equal(data.top.markers, 15);
  assert.equal(data.restTools, 2);
  // drawn: B, C, E (tie with C, the note's order), A; the rest is D and F
  assert.deepEqual(data.tools, ["B", "C", "E", "A"]);
  assert.equal(data.rows[0].rest, 2);
});

test("bad rows are skipped and a share never passes 100%", () => {
  const data = readAiMonths(payload([{ month: "nope", changes: 3 }, { month: "2025-04" }, month("2025-05", 5, 4, { Claude: 5 })]));
  assert.equal(data.rows.length, 1);
  assert.equal(data.rows[0].share, 1);
});

test("month labels and the picked note", () => {
  assert.equal(monthLabel("2026-10"), "Oct 2026");
  assert.equal(monthLabel("2026-01", false), "Jan");
  assert.equal(shiftMonth("2026-01", -1), "2025-12");
  assert.equal(shiftMonth("2025-12", 1), "2026-01");
  assert.equal(shiftMonth("2026-10", -12), "2025-10");
  const notes = [
    { id: "a", frame: "snap:x", valid_from: "2026-12-01" },
    { id: "b", frame: "repo", valid_from: "2026-10-01" },
    { id: "c", frame: "repo", valid_from: "2026-11-01" },
  ];
  assert.equal(pickWorkFacts(notes).id, "c");
  assert.equal(pickWorkFacts([]), null);
});
