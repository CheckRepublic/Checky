// The chart "Bug reports over time" on the page "Insights" (src/lib/bugReports.ts), read from the field "bugs"
// of a work.facts note.
// Run: node --test scripts/bugReports.test.mjs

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

const { bugAria, bugSummary, lastFullMonth, lastMedian, monthWords, parseBugReports, RECENT_MONTHS, shownRows } = await import("../src/lib/bugReports.ts");

const row = (month, over = {}) => ({ month, opened: 3, closed: 2, open_end: 10, median_days_to_close: null, ...over });

/** Every month from the first, `count` of them. */
function months(from, count) {
  const [year, month] = from.split("-").map(Number);
  return Array.from({ length: count }, (_, index) => {
    const at = new Date(Date.UTC(year, month - 1 + index, 1));
    return `${at.getUTCFullYear()}-${String(at.getUTCMonth() + 1).padStart(2, "0")}`;
  });
}

const payload = (rows, over = {}) => ({
  window_from: "2024-01-03T10:00:00Z",
  window_to: "2024-03-20T10:00:00Z",
  bugs: { label: "bug", total: 40, open_now: 7, rows },
  ...over,
});

test("no panel without the field bugs, or without a month", () => {
  assert.equal(parseBugReports(null), null);
  assert.equal(parseBugReports({}), null);
  assert.equal(parseBugReports({ bugs: null }), null);
  assert.equal(parseBugReports({ bugs: [] }), null);
  assert.equal(parseBugReports({ bugs: { rows: [] } }), null);
  assert.equal(parseBugReports({ bugs: { rows: [{ month: "March" }, "x"] } }), null);
});

test("missing fields read as zero or as not known", () => {
  const bugs = parseBugReports({ bugs: { rows: [{ month: "2024-02" }] } });
  assert.deepEqual(bugs.rows, [{ month: "2024-02", opened: 0, closed: 0, openEnd: 0, medianDays: null }]);
  assert.equal(bugs.total, null);
  assert.equal(bugs.openNow, null);
  assert.equal(bugs.label, "bug");
  assert.equal(bugs.lastMonth, "");
});

test("the rows stand in the order of the months", () => {
  const bugs = parseBugReports(payload([row("2024-03"), row("2024-01"), row("2024-02")]));
  assert.deepEqual(bugs.rows.map((entry) => entry.month), ["2024-01", "2024-02", "2024-03"]);
  assert.equal(bugs.openNow, 7);
  assert.equal(bugs.lastMonth, "2024-03");
});

test("the last full month is the one before the month of the newest change", () => {
  const bugs = parseBugReports(payload([row("2024-01", { opened: 1 }), row("2024-02", { opened: 5 }), row("2024-03", { opened: 9 })]));
  assert.equal(lastFullMonth(bugs).month, "2024-02");
  assert.equal(lastFullMonth(bugs).opened, 5);
  // Without window_to the row before the last one.
  const open = parseBugReports(payload([row("2024-01"), row("2024-02"), row("2024-03")], { window_to: undefined }));
  assert.equal(lastFullMonth(open).month, "2024-02");
  // One month only, and it is not over yet: no figure.
  assert.equal(lastFullMonth(parseBugReports(payload([row("2024-03")]))), null);
  assert.equal(lastFullMonth(parseBugReports({ bugs: { rows: [row("2024-03")] } })), null);
});

test("the median comes from the newest month that has one, however far back", () => {
  const rows = [row("2023-01", { median_days_to_close: 12.5 }), ...months("2023-02", 30).map((month) => row(month))];
  const bugs = parseBugReports(payload(rows, { window_to: "2025-07-02T00:00:00Z" }));
  assert.equal(lastMedian(bugs).month, "2023-01");
  assert.equal(lastMedian(bugs).medianDays, 12.5);
  assert.equal(lastMedian(parseBugReports(payload([row("2024-01")]))), null);
});

test("the chart shows the last 24 months, the fold all of them", () => {
  const list = months("2020-01", 40);
  const bugs = parseBugReports(payload(list.map((month) => row(month))));
  assert.equal(RECENT_MONTHS, 24);
  assert.equal(shownRows(bugs).length, 24);
  assert.equal(shownRows(bugs)[0].month, list[16]);
  assert.equal(shownRows(bugs, true).length, 40);
  const short = parseBugReports(payload([row("2024-01"), row("2024-02")]));
  assert.equal(shownRows(short).length, 2);
});

test("the sentences state the numbers of the chart", () => {
  const rows = parseBugReports(
    payload([row("2024-01", { open_end: 4, opened: 2, closed: 1 }), row("2024-02", { open_end: 9, opened: 6, closed: 1, median_days_to_close: 3.4 }), row("2024-03", { open_end: 7, opened: 1, closed: 3 })]),
  ).rows;
  const summary = bugSummary(rows);
  assert.match(summary, /^Open bug reports: highest 9 in Feb 2024/);
  assert.match(summary, /9 opened and 5 closed from Jan 2024 to Mar 2024/);
  assert.ok(summary.length <= 200);
  assert.ok(!summary.includes(". "));
  assert.equal(bugAria(rows), "Open bug reports at the end of each month, Jan 2024 to Mar 2024: 4 to 7, highest 9 in Feb 2024. Bars: 9 opened and 5 closed in these months.");
  assert.equal(monthWords(rows[1]), "Feb 2024: 6 opened, 1 closed, 9 open at the end, median 3 days to close");
  assert.equal(monthWords(rows[0]), "Jan 2024: 2 opened, 1 closed, 4 open at the end");
  assert.equal(bugAria([]), "");
  assert.equal(bugSummary([]), "");
});
