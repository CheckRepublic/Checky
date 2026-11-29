// What the merged changes were per month (src/lib/workMix.ts), read from the mix block of a work.facts note.
// Run: node --test scripts/workMix.test.mjs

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

const { bugShare, compareAtCutoff, kindTotals, largestKind, mixLabel, mixSummary, monthLabel, parseWorkMix, sharePercent } = await import("../src/lib/workMix.ts");

const row = (month, changes, counts, bug_fixes = null) => ({ month, changes, bug_fixes, counts });
const payload = (over = {}) => ({
  window_from: "2025-01-03T10:00:00Z",
  window_to: "2025-04-20T10:00:00Z",
  months: ["2025-01", "2025-02", "2025-03", "2025-04"],
  mix: {
    by: "title_prefix",
    kinds: ["other", "Development", "Programming exercises"],
    rows: [
      row("2025-02", 10, { Development: 4, "Programming exercises": 4, other: 2 }, 2),
      row("2025-01", 10, { Development: 6, "Programming exercises": 2, other: 2 }, 4),
      row("2025-03", 20, { Development: 10, "Programming exercises": 6, other: 4 }, 2),
      row("2025-04", 20, { Development: 14, "Programming exercises": 2, other: 4 }, 4),
    ],
    bug_rule: "A merged change is a bug fix when it carries a bug label.",
    bugs_measured: true,
    rule: "A kind is the prefix of the title before the colon.",
    ...over,
  },
  ai: null,
  bugs: null,
});

test("the mix is read with its months in order and other last", () => {
  const mix = parseWorkMix(payload());
  assert.equal(mix.by, "title_prefix");
  assert.deepEqual(mix.kinds, ["Development", "Programming exercises", "other"]);
  assert.deepEqual(
    mix.rows.map((entry) => entry.month),
    ["2025-01", "2025-02", "2025-03", "2025-04"],
  );
  assert.equal(mix.rows[0].bugFixes, 4);
  assert.equal(largestKind(mix), "Development");
  assert.equal(mix.rule, "A kind is the prefix of the title before the colon.");
});

test("no note to draw: no mix, no kind read, no kinds or no change", () => {
  assert.equal(parseWorkMix({}), null);
  assert.equal(parseWorkMix({ mix: null }), null);
  assert.equal(parseWorkMix(payload({ by: null, kinds: ["other"] })), null);
  assert.equal(parseWorkMix(payload({ kinds: [] })), null);
  assert.equal(parseWorkMix(payload({ rows: [] })), null);
  assert.equal(parseWorkMix(payload({ rows: [row("2025-01", 0, {})] })), null);
  assert.equal(parseWorkMix(payload({ rows: [{ changes: 3, counts: {} }] })), null);
});

test("bug fixes count only when bugs are measured", () => {
  const unmeasured = parseWorkMix(payload({ bugs_measured: false }));
  assert.ok(unmeasured.rows.every((entry) => entry.bugFixes === null));
  assert.equal(bugShare(unmeasured.rows[0]), null);
  const comparison = compareAtCutoff(unmeasured, "2025-03-01");
  assert.equal(comparison.bugs, null);
  assert.ok(comparison.largest);
});

test("a missing count reads as zero", () => {
  const mix = parseWorkMix(payload({ rows: [row("2025-01", 5, { Development: 5 })] }));
  assert.equal(mix.rows[0].counts.other, 0);
  assert.equal(mix.rows[0].counts["Programming exercises"], 0);
});

test("the months before the cutoff month are set against the months from it", () => {
  const comparison = compareAtCutoff(parseWorkMix(payload()), "2025-03-15");
  assert.equal(comparison.cutoffMonth, "2025-03");
  assert.deepEqual(comparison.changes, { before: 20, from: 40 });
  assert.equal(comparison.largest.kind, "Development");
  assert.equal(comparison.largest.share.before, 0.5);
  assert.equal(comparison.largest.share.from, 0.6);
  assert.equal(comparison.bugs.before, 0.3);
  assert.equal(comparison.bugs.from, 0.15);
});

test("no comparison without a cutoff or with an empty side", () => {
  const mix = parseWorkMix(payload());
  assert.equal(compareAtCutoff(mix, ""), null);
  assert.equal(compareAtCutoff(mix, "2024-06-01"), null);
  assert.equal(compareAtCutoff(mix, "2026-01-01"), null);
});

test("the words of the chart state its numbers", () => {
  const mix = parseWorkMix(payload());
  assert.equal(monthLabel("2025-03"), "Mar 2025");
  assert.equal(sharePercent(0.045), "4.5%");
  assert.equal(sharePercent(0.6), "60%");
  assert.deepEqual(
    kindTotals(mix).map((entry) => entry.changes),
    [34, 14, 12],
  );
  assert.equal(
    mixLabel(mix),
    "Merged changes per month by kind, Jan 2025 to Apr 2025, 60 in all: Development 57%, Programming exercises 23%, other 20%. Share of bug fixes per month from 10% to 40%.",
  );
  const summary = mixSummary(mix, compareAtCutoff(mix, "2025-03-01"));
  assert.equal(summary, "most merged changes in Mar 2025: 20; Development 50% before Mar 2025, 60% from it; bug fixes 30% before Mar 2025, 15% from it");
  assert.ok(summary.length <= 200);
});
