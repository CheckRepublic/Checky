// The agenda for the team meeting: which drafts become a point, their order, and the copied text.
import assert from "node:assert/strict";
import { test } from "node:test";

import { agendaText, lead, newDecisions, said } from "../src/lib/agenda.ts";

const draft = (id, date, confidence, more = {}) => ({ note: { id }, title: id, origin: "derived", restates: null, review: null, date, confidence, ...more });

test("only drafts dated inside the period are points, the one that rests on the most first", () => {
  const all = [
    draft("old", "2026-10-01", 1),
    draft("weak", "2026-11-20", 0.4),
    draft("strong", "2026-11-10", 0.9),
    draft("newer", "2026-11-21", 0.4),
    draft("restated", "2026-11-22", 1, { restates: "strong" }),
    draft("documented", "2026-11-22", 1, { origin: "documented" }),
    draft("undated", "", 1),
  ];
  assert.deepEqual(newDecisions(all, "2026-10-28T09:00:00Z").map((entry) => entry.note.id), ["strong", "newer", "weak"]);
});

test("a point starts with the verb of the draft", () => {
  assert.equal(said("The changes suggest that the team decided to drop Sass."), "Drop Sass.");
  assert.equal(said("Sass is gone."), "Sass is gone.");
});

test("a long text is cut at a sentence end", () => {
  const text = `${"One sentence that is long enough to count. ".repeat(4)}And a last one that does not fit any more at all.`;
  assert.ok(lead(text, 100).endsWith("."));
  assert.ok(lead(text, 100).length <= 100);
});

test("the copied agenda numbers the points and gives every address", () => {
  const text = agendaText("Agenda", [{ id: "a", type: "new", title: "Use RestClient", what: "Move all calls.", reason: "RestTemplate is deprecated.", meta: "", href: "/artemis/adrs/a" }], "https://checky.rocks");
  assert.equal(text, "Agenda\n\n1. Use RestClient\n   Move all calls. Reason: RestTemplate is deprecated.\n   https://checky.rocks/artemis/adrs/a");
});
