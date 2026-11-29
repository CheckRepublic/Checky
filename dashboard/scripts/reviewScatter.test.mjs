// The "reviews" part of the flow.facts note for the Team page (src/lib/reviewScatter.ts).
// Run: node --test scripts/reviewScatter.test.mjs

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

const { bucketsLabel, commentScale, commentTicks, lineScale, lineTicks, pickFlowFacts, reviewSummary, scatterLabel, thinShare, toReviewFacts } = await import("../src/lib/reviewScatter.ts");

const BUCKETS = ["under 1 hour", "1 to 4 hours", "4 to 24 hours", "1 to 3 days", "3 to 7 days", "over 7 days"];

const reviews = (over = {}) => ({
  months: 12,
  from: "2025-11-20T10:00:00Z",
  to: "2026-11-20T10:00:00Z",
  prs: 4,
  thin: 1,
  points: [
    { lines: 0, comments: 0, thin: false, minutes: 30 },
    { lines: 12, comments: 3, thin: false, minutes: null },
    { lines: 800, comments: 0, thin: true, minutes: 4000 },
    { lines: 120, comments: 14, thin: false, minutes: 300 },
  ],
  merge_time: { median_minutes: 165, p90_minutes: 3500, buckets: BUCKETS.map((label, index) => ({ label, prs: index === 0 ? 1 : index === 2 ? 2 : index === 4 ? 1 : 0 })) },
  ...over,
});

const note = (payload, fields = {}) => ({ id: "n_0123456789abcdef", kind: "flow.facts", thinker: "flow.facts", frame: "repo", status: "active", valid_from: "2026-11-29T00:00:00Z", payload, ...fields });

test("reads the reviews part", () => {
  const facts = toReviewFacts(note({ reviews: reviews(), release: null }));
  assert.equal(facts.prs, 4);
  assert.equal(facts.thin, 1);
  assert.equal(facts.points.length, 4);
  assert.deepEqual(facts.points[1], { lines: 12, comments: 3, thin: false, minutes: null });
  assert.equal(facts.median, 165);
  assert.equal(facts.p90, 3500);
  assert.deepEqual(facts.buckets.map((bucket) => bucket.label), BUCKETS);
  assert.equal(facts.note.id, "n_0123456789abcdef");
});

test("no note, no reviews part or no count: nothing to draw", () => {
  assert.equal(toReviewFacts(null), null);
  assert.equal(toReviewFacts(note({ reviews: null })), null);
  assert.equal(toReviewFacts(note({})), null);
  assert.equal(toReviewFacts(note({ reviews: { points: [] } })), null);
});

test("a broken point or a missing merge time is left out, not a crash", () => {
  const facts = toReviewFacts(note({ reviews: reviews({ points: [{ lines: "x", comments: 1 }, { lines: 5 }, { lines: 5, comments: 2 }], merge_time: null }) }));
  assert.equal(facts.points.length, 1);
  assert.deepEqual(facts.buckets, []);
  assert.equal(facts.median, null);
  assert.match(bucketsLabel(facts), /^Pull requests by time/);
});

test("prs 0 gives a share of 0%", () => {
  const facts = toReviewFacts(note({ reviews: reviews({ prs: 0, thin: 0, points: [] }) }));
  assert.equal(thinShare(facts), "0%");
  assert.match(scatterLabel(facts), /No pull request to draw/);
  assert.match(reviewSummary(facts), /^0 merged pull requests/);
});

test("the newest live note wins", () => {
  const old = note({ reviews: reviews() }, { id: "n_aaaaaaaaaaaaaaaa", valid_from: "2026-10-01T00:00:00Z" });
  const gone = note({ reviews: reviews() }, { id: "n_bbbbbbbbbbbbbbbb", status: "superseded", valid_from: "2026-12-01T00:00:00Z" });
  const now = note({ reviews: reviews() }, { id: "n_cccccccccccccccc", valid_from: "2026-11-01T00:00:00Z" });
  assert.equal(pickFlowFacts([old, gone, now]).id, "n_cccccccccccccccc");
  assert.equal(pickFlowFacts([]), null);
});

test("lines on a log scale: zero lines sit at one line", () => {
  assert.equal(lineScale(0), 0);
  assert.equal(lineScale(1), 0);
  assert.equal(lineScale(1000), 3);
  assert.deepEqual(lineTicks(0), [1, 10]);
  assert.deepEqual(lineTicks(800), [1, 10, 100, 1000]);
  assert.deepEqual(lineTicks(1000), [1, 10, 100, 1000]);
});

test("comments on a square-root scale with 0 drawable", () => {
  assert.equal(commentScale(0), 0);
  assert.equal(commentScale(25), 5);
  assert.deepEqual(commentTicks(0), [0, 1]);
  assert.deepEqual(commentTicks(3), [0, 1, 2, 5]);
  assert.deepEqual(commentTicks(14), [0, 1, 2, 5, 10, 20]);
  const many = commentTicks(80);
  assert.ok(many.length <= 6);
  assert.equal(many[0], 0);
  assert.equal(many.at(-1), 100);
});

test("the words state the numbers and name nobody", () => {
  const facts = toReviewFacts(note({ reviews: reviews() }));
  assert.equal(thinShare(facts), "25%");
  const label = scatterLabel(facts);
  assert.match(label, /4 dots/);
  assert.match(label, /from 0 to 800/);
  assert.match(label, /1 thinly reviewed/);
  assert.match(bucketsLabel(facts), /under 1 hour: 1, 1 to 4 hours: 0, 4 to 24 hours: 2/);
  assert.match(bucketsLabel(facts), /median 2\.8 h, 90th percentile 2\.4 d/);
  const summary = reviewSummary(facts);
  assert.match(summary, /4 merged pull requests with a review record, 1 thinly reviewed \(25%\)/);
  assert.ok(summary.length <= 200);
});
