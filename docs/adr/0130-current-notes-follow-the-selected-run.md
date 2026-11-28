# 0130. Current notes and relations follow the selected run

## Status

Accepted. Refines 0002, 0009 and 0012.

## Date

2026-11-28

## Context

A view shows the output of the last completed run per thinker and frame (0012). A review found cases
where this showed the wrong thing: an input set that came back did not make its earlier run current
again; a thinker whose required input vanished kept its old output; a note with the same content in two
frames belonged only to the first; an unchanged note kept relations to sources of a replaced run; a
refetched pull request stayed current in its old and its new state, because every event counted as
current; a switch of the model mode reused output of the other mode.

## Decision

- The frame is part of the note id. The same statement about two frames is two notes.
- A relation belongs to the last run that stated it. Reads follow only relations of current runs.
  Notes a thinker keeps carry their relations over to the new run.
- When an input set returns, its earlier run is selected again instead of running the thinker.
- When a required input of a thinker is gone, the runner records a completed run without output for
  that thinker and frame, so its earlier notes leave every view.
- Events get no special treatment. A feeder that reads a mutable source replaces its earlier output.
  The command that records typed questions keeps the earlier questions in each of its runs.
- The mode and the models of the gateway are part of the input set of a model thinker.
- The export takes its frames from the runs on the board, not from the clone.

## Consequences

History stays on the board: replaced notes and relations are still stored and reachable by id.
Views, the export and the thinkers see one consistent current state. Ids differ from those written
before this change, so boards from before must be rebuilt.

## Alternatives rejected

A table that maps notes to frames: one more table for something the id can carry.
Selecting the latest revision of an event per subject when reading: a second rule next to the run rule.
