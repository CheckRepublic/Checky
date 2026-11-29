// The files by role over time on the page "Drift" (src/lib/fileMix.ts), read from repo.snapshot notes.
// Run: node --test scripts/file-mix.test.mjs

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

const { fileMix, mixSummary, ratioSentence, rolesPresent, stack, testRatio } = await import("../src/lib/fileMix.ts");

const note = (id, date, by_role) => ({ id, payload: { date, by_role, label: date.slice(0, 10) } });

const artemisLike = [
  note("n_new", "2026-11-28T17:54:47Z", { generated: 441, other: 3141, production: 8113, test: 4578 }),
  note("n_old", "2024-09-29T17:47:25Z", { other: 2107, production: 4562, test: 2008 }),
  note("n_mid", "2025-06-30T13:03:10Z", { generated: 22, other: 2362, production: 4774, test: 2188 }),
];

test("points come oldest first, a missing role stays null", () => {
  const points = fileMix(artemisLike);
  assert.deepEqual(points.map((point) => point.noteId), ["n_old", "n_mid", "n_new"]);
  assert.equal(points[0].counts.generated, null);
  assert.equal(points[0].total, 4562 + 2008 + 2107);
  assert.deepEqual(rolesPresent(points), ["production", "test", "generated", "other"]);
});

test("the ratio line names the first and the newest snapshot", () => {
  const points = fileMix(artemisLike);
  assert.equal(testRatio(points[0]).toFixed(2), "0.44");
  assert.equal(ratioSentence(points), "Test files per production file: 0.44 on 2024-09-29, 0.56 on 2026-11-28.");
  assert.match(mixSummary(points), /^files by role on 2026-11-28: production 8113, test 4578, generated 441, other 3141; /);
  assert.match(mixSummary(points), /test files per production file 0.44 to 0.56$/);
});

test("bands stack production at the bottom, a missing count adds nothing", () => {
  const bands = stack(fileMix(artemisLike));
  assert.deepEqual(bands.map((band) => band.role), ["production", "test", "generated", "other"]);
  assert.deepEqual(bands[2].edges[0], { low: 4562 + 2008, high: 4562 + 2008 });
  assert.equal(bands[3].edges[2].high, 8113 + 4578 + 441 + 3141);
});

test("old exports and broken notes give nothing and never throw", () => {
  assert.deepEqual(fileMix([]), []);
  assert.deepEqual(fileMix([{ id: "a", payload: { date: "2025-01-01T00:00:00Z" } }, { id: "b", payload: null }, { id: "c", payload: { by_role: { production: 3 } } }]), []);
  assert.equal(ratioSentence([]), "");
  assert.equal(mixSummary([]), "");
  const one = fileMix([note("x", "2025-01-01T00:00:00Z", { production: 0, test: 0 })]);
  assert.equal(testRatio(one[0]), null);
  assert.equal(ratioSentence(one), "");
});
