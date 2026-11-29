// "From merge to release" on the Team page (src/lib/releaseLead.ts), read from the release part of a flow.facts note.
// Run: node --test scripts/releaseLead.test.mjs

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

const { chartData, chartLabel, formatDays, lastFull, lastSentence, pickFlowFacts, rowTooltip, toReleaseLead, unreleasedSentence } = await import("../src/lib/releaseLead.ts");

const note = (payload, over = {}) => ({ id: "n_flow", kind: "flow.facts", status: "active", valid_from: "2026-11-28T00:00:00Z", payload, ...over });
const row = (quarter, over = {}) => ({ quarter, changes: 10, median_days: 3, p90_days: 9, releases: 2, partial: false, ...over });
const release = (over = {}) => ({
  releases: 40,
  last: { name: "7.6.2", date: "2026-11-20T10:00:00Z" },
  unreleased: 4,
  rows: [row("2026-Q2"), row("2026-Q3", { median_days: 5.25, p90_days: 14 }), row("2026-Q4", { partial: true, median_days: 1, releases: 1 })],
  ...over,
});

test("no note, no payload, or no release part draws nothing", () => {
  assert.equal(toReleaseLead(null), null);
  assert.equal(toReleaseLead(undefined), null);
  assert.equal(toReleaseLead(note("text")), null);
  assert.equal(toReleaseLead(note({ reviews: null, release: null })), null);
  assert.equal(toReleaseLead(note({ reviews: {} })), null);
});

test("an empty release part reads as zeros and no rows", () => {
  const lead = toReleaseLead(note({ release: {} }));
  assert.equal(lead.releases, 0);
  assert.equal(lead.last, null);
  assert.equal(lead.unreleased, null);
  assert.deepEqual(lead.rows, []);
  assert.equal(lastFull(lead.rows), null);
});

test("rows are read, bad quarters and repeats dropped, sorted oldest first", () => {
  const lead = toReleaseLead(note({ release: release({ rows: [row("2026-Q3"), row("Q9"), row("2026-Q1", { median_days: null, p90_days: "x" }), row("2026-Q3", { changes: 99 }), "x"] }) }));
  assert.deepEqual(
    lead.rows.map((entry) => entry.quarter),
    ["2026-Q1", "2026-Q3"],
  );
  assert.equal(lead.rows[0].medianDays, null);
  assert.equal(lead.rows[0].p90Days, null);
  assert.equal(lead.rows[1].changes, 10);
  assert.equal(lead.last.name, "7.6.2");
  assert.equal(lead.unreleased, 4);
});

test("the last full quarter skips the partial one and a quarter without a median", () => {
  const lead = toReleaseLead(note({ release: release({ rows: [row("2026-Q1"), row("2026-Q2", { median_days: null }), row("2026-Q3", { partial: true })] }) }));
  assert.equal(lastFull(lead.rows).quarter, "2026-Q1");
  assert.equal(lastFull(toReleaseLead(note({ release: release() })).rows).quarter, "2026-Q3");
});

test("wording", () => {
  assert.equal(formatDays(0.44), "0.4 days");
  assert.equal(formatDays(1), "1 day");
  assert.equal(formatDays(5.25), "5.3 days");
  assert.equal(formatDays(12.6), "13 days");
  assert.equal(unreleasedSentence(1), "1 merged change is not in a release yet");
  assert.equal(unreleasedSentence(4), "4 merged changes are not in a release yet");
  assert.equal(unreleasedSentence(0), "Every merged change is in a release.");
  assert.equal(lastSentence({ name: "7.6.2", date: "2026-11-20T10:00:00Z" }), "newest release 7.6.2 on 2026-11-20");
  assert.equal(lastSentence(null), "");
});

test("the chart states its numbers to screen readers and to Checky", () => {
  const lead = toReleaseLead(note({ release: release() }));
  const label = chartLabel(lead.rows);
  assert.match(label, /Q2 2026 to Q4 2026/);
  assert.match(label, /3 days \(90th percentile 9 days\) in Q2 2026, 2 releases/);
  assert.match(label, /1 day .* in Q4 2026 \(partial\), 1 release/);
  const data = chartData(lead.rows);
  assert.match(data, /Q4 2026 so far: 1 day, partial/);
  assert.doesNotMatch(data.split("Q4 2026 so far")[0], /Q4 2026/);
  assert.match(rowTooltip(lead.rows[2]), /^Q4 2026 \(partial, not over yet\): median 1 day/);
  assert.match(rowTooltip({ ...lead.rows[0], medianDays: null }), /no released change to measure; 2 releases published/);
  assert.equal(chartLabel([]), "Median days from merge to release");
});

test("the newest live note wins", () => {
  const old = note({}, { id: "n_a", valid_from: "2026-01-01T00:00:00Z" });
  const fresh = note({}, { id: "n_b", valid_from: "2026-11-01T00:00:00Z" });
  const gone = note({}, { id: "n_c", valid_from: "2026-12-01T00:00:00Z", status: "superseded" });
  assert.equal(pickFlowFacts([old, fresh, gone]).id, "n_b");
  assert.equal(pickFlowFacts([]), null);
});
