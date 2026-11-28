# 0131. Thinkers read the history of relations to find their earlier work

## Status
Accepted. Refines 0055, 0084 and 0121. Refined by 0135 and 0136.

## Date
2026-11-28

## Context
A relation belongs to the last run that stated it, and reads follow only relations of current runs (0130). Three thinkers found their earlier work through relations: the model thinkers through `derived_from` (0055), `answer.agent` through `answers` and `relates_to` (0084), `relate.adr` through the relations between decisions (0121). With current relations only, they lose that work as soon as its run is replaced: an item that left the top findings and came back was paid for again, the fingerprint of `answer.agent` fell back to an earlier value and the runner selected a stale answer, and the relations of `relate.adr` dropped out of every view on its next run.

## Decision
- `ctx.board.outgoing` and `ctx.board.incoming` take `current_only`, as the board does. The default stays `True`. This is the one change to the run context.
- A lookup that asks "what do the current notes say" stays on current relations: the evidence of a finding in `judge.finding`, the graph steps of retrieval, the answer `checky ask` prints.
- A lookup that asks "did I do this work before" reads the history (`current_only=False`):
  - `model_support.earlier`: a note of this thinker and this frame, derived from the anchor, with the same input key.
  - `answer.agent`: every answer a question ever had, and the notes each of them names.
  - `relate.adr`: a relation an earlier run stated for the pair.
- What is found is made current the regular way: a note with `ctx.keep`, which carries its relations into the new run, and a relation by stating it again.
- The input key holds the model identity (0055), so work of other models is not found.

## Consequences
- The same input is paid for once, also when the item was gone for some runs in between.
- A thinker stays correct when its relations belong to another of its runs than the current one.
- The lookups grow with the history of an anchor note. They are exact index reads.
- `relate.adr` cannot tell which models proposed a relation, because a relation has no payload (0121).

## Alternatives rejected
- Current relations only: simple, but it pays twice and breaks the fingerprint of `answer.agent`.
- A cache file next to the board: the board is the only memory of a thinker.
- A note per pair for `relate.adr`: the catalogue gives this thinker no output kind.
