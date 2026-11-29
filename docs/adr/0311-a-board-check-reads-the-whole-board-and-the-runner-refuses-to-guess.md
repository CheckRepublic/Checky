# 0311. A board check reads the whole board, and the runner refuses to guess

## Status
Accepted. Refines 0012.

## Date
2026-11-29

## Context
The write gate checks each note when it comes in. Nothing checked afterwards that the tables of a board still agree: which notes are current is computed from the run records, their `output_ids`, the order of the runs and two meta values, and relations live in two tables. A fault in that bookkeeping showed only as a wrong page, long after the run.

The runner also guessed in two places and looked fine while doing so. Its loop ended after ten rounds whether or not the thinkers had settled. `ctx.one()` picked the note with the highest id when several matched, and an id is a hash.

## Decision
- `checky.board.doctor.check_board` reads a board and returns one line per broken rule, with a count and up to three examples. It only reads. The rules:
  - every output of a current run is a note on the board, and every note names a run that has a record
  - every relation of a current run joins two notes on the board
  - every current note from E1 on has a `derived_from` relation that a current run states
  - `relations` and `run_relations` hold the same relations
  - every current note with an attachment has its file
  - the search index holds as many notes as the board
  - no thinker has two shown runs with the same place in the order
  - no run is marked as running for more than an hour
- `checky doctor <repo>` prints the lines and ends with code 1 when a rule is broken, with 2 when there is no board. It opens the board read only and takes no lock.
- `checky run` and every round of `checky watch` that changed the board print the lines with the prefix `board check:`. A broken rule does not stop the export.
- A runner whose rounds run out sets `settled` to False and says which thinkers still ran in the last round. `checky run` then ends with code 1.
- `ctx.one()` raises `LookupError` when more than one note matches. The run of that thinker fails and says so.

## Consequences
- The test suite checks the board of the full run on the example repository. A change that breaks the bookkeeping fails there.
- The check reads every note id and every relation of a run. On the Artemis board (355 MB) it takes about 14 seconds, so a watcher round that changed the board is that much longer.
- A thinker that relied on `ctx.one()` picking one of several notes now fails. None of the thinkers of the catalogue does on the example repository or on the boards of Artemis and Checky.
- A run that works longer than an hour on one input set is named as a leftover while it still works.

## Alternatives rejected
- Stop the export on a broken rule: a rule that is wrong for a case nobody foresaw would take the dashboard of the server down. The lines in the log come first.
- Foreign keys and triggers in SQLite: they cover the relations and the run of a note, but not what is current, which no table holds. That is the larger change this check prepares.
- Repair what the check finds: a broken rule is a fault in the code, and a repair would hide it.
