# 0055. Model thinkers recognise done work by an input key in the note

## Status
Accepted. Refined by 0130, 0131, 0153 and 0177.

## Date
2026-11-28

## Context
A rerun must not pay twice for the same answer. A model thinker works item by item and may keep a note it wrote before (`ctx.keep`). It needs a rule for "the same input". The evidence pack of a note is not stored on the board, and `derived_from` relations name only a part of what a model saw.

## Decision
- Every note a model thinker writes carries `input_key` in its payload: a hash of the thinker id, the thinker version, the model identity (`ctx.models.identity`, the mode and the models) and the sorted ids of the input notes of this item. Note ids are content hashes, so the same key means the same content.
- A note that no model wrote has a key without the model identity: the `goal_unknown` verdict of `classify.drift` for an item without context. It is the same note under every model.
- Before a call the thinker looks at `ctx.board.incoming(<anchor note>, "derived_from", current_only=False)` for a note of its own, in its frame, with the same key. If there is one, it keeps it and does not call the model. The history is read, so a note of a replaced run is found too (0131).
- Input notes per thinker:
  - `triage.finding`: the ranked note and the candidate.
  - `judge.finding`: every note of the evidence pack.
  - `classify.drift`: the drift item and the changes and decisions used as basis.
  - `adr.retro`: the changepoint, its drift items and the changes of the pack.
  - `topic.cluster`: all judgments and decisions of the pack.
- `relate.adr` writes no notes. A pair counts as answered when a run stated one of the relations `supersedes`, `patches`, `relates_to` between the two notes. The thinker states that relation again (0121).
- `answer.agent` stores the key of the question in the answer (0084).
- The helpers `input_key` and `earlier` live in `checky.thinkers.model_support`, next to the other code the six thinkers share. That module holds no thinker.

## Consequences
- A new thinker version changes every key, so a changed prompt asks again.
- Another model or mode changes every key, so no answer of the fake gateway is kept in a live run.
- A note the gate refused is not on the board, so its item is asked again on the next run.
- `input_key` is an extra payload field. It is not part of the kind schemas, because no view reads it.

## Alternatives rejected
- Compare the `derived_from` relations of old notes: they do not cover the whole pack and not the version.
- A cache file next to the board: the board is the only memory of a thinker.
