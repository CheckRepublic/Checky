// Whether another process works on a board, from its status file (src/lib/liveStatus.ts, docs/adr/0336).
// Run: node --test scripts/busy.test.mjs

import assert from "node:assert/strict";
import { test } from "node:test";

const { busyWith, SILENT_AFTER_MS } = await import("../src/lib/liveStatus.ts");

const now = Date.parse("2026-11-29T05:00:00Z");
const status = (state, updatedMsAgo, source = "rebuild") => ({ state, source, updated_at: new Date(now - updatedMsAgo).toISOString() });

test("a running rebuild that wrote a moment ago is busy", () => {
  assert.equal(busyWith(status("running", 5_000), now), "rebuild");
  assert.equal(busyWith(status("running", 5_000, "watch"), now), "watch");
});

test("an idle or failed round, a silent one and no status are not busy", () => {
  assert.equal(busyWith(status("idle", 5_000), now), null);
  assert.equal(busyWith(status("failed", 5_000), now), null);
  assert.equal(busyWith(status("running", SILENT_AFTER_MS + 1), now), null);
  assert.equal(busyWith(null, now), null);
});
