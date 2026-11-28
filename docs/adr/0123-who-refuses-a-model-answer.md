# 0123. The gate refuses bad citations, the thinker refuses what the gate cannot see

## Status
Accepted

## Date
2026-11-28

## Context
A model answer can be wrong in two ways: it cites something that is not in its evidence pack, or it has a value outside the allowed set. The write gate checks the first kind after `run` returns. It knows nothing about the allowed values of single fields.

## Decision
- Citations stay with the gate: cited notes, quotes, pull request numbers, commits and back-ticked names. The model thinkers pass the pack with `ctx.emit(..., pack=...)` and add nothing to this check.
- The thinker refuses with `ctx.reject`, and writes no note, when: a verdict, confidence, option or dimension is not in the allowed set, a judgment cites no evidence, a decision draft has a source outside the pack or none, a topic has a member outside the pack or none.
- A payload that does not match its schema is refused by the gate at `ctx.emit`. The thinker counts this as a refusal.
- `ModelRefused` (the model declined or returned nothing usable) is caught per item and recorded with `ctx.reject`. The other items of the run go on. `ModelUnavailable` and `BudgetExceeded` are never caught: the runner handles them.
- The log line of a run counts what the thinker saw: items asked, items kept, answers refused before the gate. Refusals for citations are in the run record under `rejected`.

## Consequences
- A refused answer never changes the findings. The item is asked again on the next run of the thinker.
- When the gate refuses a note, it also lists each relation of that note as refused. One refused judgment therefore shows as several entries in the run record.

## Alternatives rejected
- Repeat the gate's checks in the thinkers to count all refusals in one place: two implementations of one rule.
- Repair an answer, for example drop an unknown source: the rest of the text may rest on it.
