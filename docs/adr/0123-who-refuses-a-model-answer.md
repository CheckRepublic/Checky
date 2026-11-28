# 0123. The gate refuses bad citations, the thinker refuses what the gate cannot see

## Status
Accepted. Refined by 0151, 0176, 0181, 0182 and 0186.

## Date
2026-11-28

## Context
A model answer can be wrong in two ways: it cites something that is not in its evidence pack, or it has a value outside the allowed set. The write gate checks the first kind after `run` returns. It knows nothing about the allowed values of single fields.

## Decision
- Citations stay with the gate: cited notes, quotes, pull request numbers, commits and back-ticked names. The model thinkers pass the pack with `ctx.emit(..., pack=...)`. A thinker may run the same checks first with the functions of the gate, to ask once more with the reason (0176, 0186). topic.cluster adds the check of code places in plain prose (0181).
- The thinker refuses with `ctx.reject`, and writes no note, when: a verdict, confidence, option or dimension is not in the allowed set, a judgment cites no evidence, a decision draft has a source outside the pack or none, a topic has a member outside the pack or none.
- A payload that does not match its schema is refused by the gate at `ctx.emit`. The thinker counts this as a refusal.
- `ModelRefused` (the model declined or returned nothing usable) is caught per item and recorded with `ctx.reject`. The other items of the run go on. answer.agent also writes an answer without blocks for the question (0182). `ModelUnavailable` and `BudgetExceeded` are never caught: the runner handles them.
- The log line of a run counts what the thinker saw: items asked, items kept, answers refused before the gate. Refusals for citations are in the run record under `rejected`.

## Consequences
- A refused answer never changes the findings. The run is partial, so the item is asked again at the next invocation (0151).
- When the gate refuses a note, it also lists each relation of that note as refused. One refused judgment therefore shows as several entries in the run record.

## Alternatives rejected
- Repeat the gate's checks in the thinkers to count all refusals in one place: two implementations of one rule.
- Repair an answer, for example drop an unknown source: the rest of the text may rest on it.
