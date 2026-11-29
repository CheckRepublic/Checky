import assert from "node:assert/strict";
import { test } from "node:test";

const { keepMeasured } = await import("../src/components/flow/measured.ts");

test("a card with a size from the layout is handed to React Flow as measured, so its handles and edges stay", () => {
  const [card] = keepMeasured([{ id: "a", width: 224, height: 80, data: { faded: true } }]);
  assert.deepEqual(card.measured, { width: 224, height: 80 });
  assert.deepEqual(card.data, { faded: true });
});

test("a node without a size, or one that is measured already, is passed on as it is", () => {
  const loose = { id: "a" };
  const done = { id: "b", width: 10, height: 10, measured: { width: 12, height: 12 } };
  const out = keepMeasured([loose, done]);
  assert.equal(out[0], loose);
  assert.equal(out[1], done);
});
