# 0130. Current notes and relations follow the selected run

## Status

Accepted. Refines 0002, 0009 and 0012. Refined by 0151.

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

- The note id covers everything a reader sees: kind, summary, status, confidence, subject, time,
  payload, locator and frame. The same statement about two frames is two notes, and a changed
  summary is a new note.
- Only the frames and thinkers of the last analysis count. The board stores both (table `meta`).
  The run of an old head, of a snapshot that is no longer configured, or of a thinker that is gone
  stays on the board as history and leaves every view. `--only` and `--max-stage` do not hide
  the thinkers they skip.
- A failed, skipped or partial attempt stays as its own run row when the run is tried again, because its
  tokens and cost were spent. A partial attempt also keeps its notes and relations (0151). The manifest states both sums: `usage` is everything spent on the
  board, `usage_analysis` is the runs whose output is shown.
- A relation is stored once, and the table `run_relations` records every run that stated it. Reads
  follow only relations that a current run stated. When an earlier run is selected again, all its
  relations are back. Notes a thinker keeps take along the relations the earlier run stated to or
  from them. The trace of a replaced note follows the relations of the run that wrote it.
  Each membership keeps the confidence its run gave. The trace of a replaced note also follows
  what other thinkers stated from it, for example the evidence attached to a finding.
- A thinker that writes only relations is retired like one that writes notes. A thinker that is
  left out because an input kind lost its writer is not live, so its old output leaves the view.
- A board file carries a schema version. A board of an older version is refused with the advice
  to rebuild it. Boards are rebuilt, not migrated.
- The runner stores the resolved frames of an analysis on the board (table `meta`).
- When an input set returns, its earlier run is selected again instead of running the thinker.
- When a required input of a thinker is gone, the runner records a completed run without output for
  that thinker and frame, so its earlier notes leave every view.
- Events get no special treatment. A feeder that reads a mutable source replaces its earlier output.
  The command that records typed questions keeps the earlier questions in each of its runs.
- The mode and the models of the gateway are part of the input set of a model thinker.
- The export takes its frames from that record, not from the clone. Detail of light frames is left
  out, but a note of a light frame that a chain leads through is exported as an envelope without
  payload, so the chain can still be followed.
- A note that is about another note (a rank, a judgment, a verdict, an answer) names it in a reference
  field, and the gate checks that this note exists. A model may state evidence only with an evidence pack.

## Consequences

History stays on the board: replaced notes and relations are still stored and reachable by id.
Views, the export and the thinkers see one consistent current state. Ids differ from those written
before this change, so boards from before must be rebuilt.

## Alternatives rejected

A table that maps notes to frames: one more table for something the id can carry.
Selecting the latest revision of an event per subject when reading: a second rule next to the run rule.
