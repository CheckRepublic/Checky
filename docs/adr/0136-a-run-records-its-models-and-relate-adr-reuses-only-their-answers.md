# 0136. A run records its models, and relate.adr reuses only the answers of the same models

## Status
Accepted. Refines 0121 and 0131. Refined by 0153.

## Date
2026-11-28

## Context
A model thinker must not reuse an answer of other models (0130). The thinkers that write notes store an input key with the model identity in the payload (0055). `relate.adr` writes relations only, and a relation has no payload. It stated every relation again that any earlier run had stated (0121). After a run with the fake gateway, a live run stated the fake answers again and asked no model. The board had to be rebuilt before a live run.

## Decision
- The table `runs` has the column `models`: the identity of the gateway as far as it affects the thinker (`ctx.models.identity`, 0153) for a run of a model thinker, empty for every other run. The board schema version is 4.
- `ctx.board.outgoing` and `ctx.board.incoming` take `models`. With it they return only relations that a run with this model identity stated.
- `relate.adr` reads its earlier answers with `current_only=False, models=ctx.models.identity`. Version 1.1.0.

## Consequences
- A switch of the mode or the model asks every pair again. A switch back finds the answers of the first models.
- Boards written before this change are refused with the advice to rebuild them (0130).
- A pair answered "unrelated" still leaves no trace and is asked again when the thinker runs (0121).

## Alternatives rejected
- The input key in the `selector` of the relation: the selector points into a large note, and the key would show in the export.
- A note per pair: the catalogue gives this thinker no output kind (0121).
- Read the model from the column `model` of the run: it holds the models that answered, and it is empty for a run that only stated relations again.
