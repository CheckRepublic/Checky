// The funnel from changes to decisions on the page "Decisions" (src/lib/decisionFunnel.ts).
// Run: node --test scripts/decision-funnel.test.mjs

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

const { decisionFunnel, funnelSentence, kindBars, kindSentence } = await import("../src/lib/decisionFunnel.ts");

const artemis = { changes: 6302, sorted: 6302, passed_on: 896, read: 896, waiting: 0, architecture: 537, decisions: 274, feature: 1305 };

test("the funnel counts every step and the share of the step before", () => {
  const funnel = decisionFunnel(artemis, 5);
  assert.deepEqual(funnel.steps.map((step) => step.value), [6302, 896, 537, 274, 5]);
  assert.deepEqual(funnel.steps.map((step) => step.share), ["", "14% of the step before", "60% of the step before", "2.0 changes per decision", "2% of the step before"]);
  assert.equal(funnel.max, 6302);
  assert.deepEqual(funnel.steps.map((step) => step.draft), [false, false, false, true, false]);
  assert.equal(funnel.unsorted, 0);
  assert.match(funnelSentence(funnel), /^6,302 changes in the history, 896 passed on/);
});

test("no coverage, or a coverage without changes, gives no funnel", () => {
  assert.equal(decisionFunnel(null, 0), null);
  assert.equal(decisionFunnel(undefined, 0), null);
  assert.equal(decisionFunnel({}, 0), null);
  assert.equal(decisionFunnel({ changes: 0 }, 3), null);
});

test("an older payload without passed_on adds read and waiting, and a missing field counts zero", () => {
  const funnel = decisionFunnel({ changes: 100, sorted: 80, read: 10, waiting: 5 }, 0);
  assert.equal(funnel.steps[1].value, 15);
  assert.equal(funnel.steps[2].value, 0);
  assert.equal(funnel.steps[3].share, "");
  assert.equal(funnel.steps[4].share, "");
  assert.equal(funnel.unsorted, 20);
  assert.equal(funnel.waiting, 5);
});

test("kinds come in a fixed order, and unknown or empty kinds are left out", () => {
  const bars = kindBars(["convention", "structure", "", "technology", "convention", "other", "cross-cutting"]);
  assert.deepEqual(bars, [
    { kind: "structure", count: 1 },
    { kind: "technology", count: 1 },
    { kind: "convention", count: 2 },
    { kind: "cross-cutting", count: 1 },
  ]);
  assert.equal(kindSentence(bars), "decisions by kind: structure 1, technology 1, convention 2, cross-cutting 1");
  assert.deepEqual(kindBars(["", "documented"]), []);
  assert.deepEqual(kindBars([]), []);
});
