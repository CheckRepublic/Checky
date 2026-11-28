# 0135. A kept note takes its relations from the last run that held it

## Status
Accepted. Refines 0130 and 0131.

## Date
2026-11-28

## Context
A thinker keeps a note with `ctx.keep`, and the runner copies the relations of that note into the new run (0130). The runner copied them from the run before the new one. A thinker can also find its note in the history (0131): a finding left the top findings and came back, or the notes an answer shows are current again. The run before did not hold that note, so nothing was copied. The note was current and had no `derived_from`, no `evidence` and no `answers` relation in any view.

## Decision
- The source of the copy is the last completed run of the same thinker and frame whose output holds the note. For a note the run before held, that is the run before. For a note from the history it is the older run.
- `Board.carry_relations` takes the thinker and the frame, not a run id, and looks the source up per note.

## Consequences
- `ctx.keep` gives the same result for a note of the run before and for a note from the history. A thinker does not state the relations of a kept note again.
- A note that was kept through several runs has its relations in each of them, so the last run that held it is enough.
- The lookup reads the runs of one thinker and frame, newest first, and stops when every kept note has a source.

## Alternatives rejected
- The thinker states the relations again when it keeps a note from the history: every model thinker would rebuild evidence relations it does not have at hand.
- Copy from the run that first wrote the note: a later run of the same thinker may have stated more relations to it.
