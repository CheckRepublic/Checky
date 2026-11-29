# 0317. What is current, the output and the input of a run are tables

## Status
Proposed. Refines 0012, 0135, 0224, 0311 and 0316.

## Date
2026-11-29

## Context
The board is a graph of typed notes, and that part held. The bookkeeping around it was fragile (`docs/plans/board-check.md`):

- Which notes are current was computed on every read from `runs.seq`, the JSON in `runs.output_ids`, two meta values and a cache in the process that seven places had to reset.
- A board that is append only changed its history: `select_run` raised `seq`, and a retry renamed the earlier attempt in three tables.
- A relation was stored twice (`relations`, `run_relations`), and a kept note copied its relations into every new run. After 150 questions the board of the example held 332,188 rows for 3,072 relations.
- The input set of a run was stored as a hash only, so nobody could say why a thinker ran again.

0316 made the cache drop itself and rejected tables for what is current: every board would be rebuilt, and the tables would have to follow each change of a run. Here the rebuild is the price (0130). The tables follow a run in one place: `finish_run` and `select_run` write the slot in the transaction that changes the run.

## Decision
Board layout 5. A board of layout 4 is refused and rebuilt (0130).

- `run_outputs(run_id, note_id, origin_run)` holds the output of every run: the notes it emitted and the notes it kept. `runs.output_ids` is gone.
- `current(thinker, frame_key, run_id, ord, before, live)` names the run that is shown per thinker and frame. `finish_run` writes the output and takes the slot in one transaction, for a run that is done or partial. `select_run` is one write to the slot. A failed or skipped run never touches it.
- `runs.ord` is the order in which runs started. It is set once. `runs.seq` is gone. The slot remembers its own place in that order (`ord`) and the run it replaced (`before`), because after a selection the order of the runs says neither.
- A finishing run takes the slot only when it started after the slot was set. Of two processes that run the same thinker, the one that started later wins, as before.
- `live` says whether the frame and the thinker of a slot are in `meta.frames` and `meta.thinkers`. Two triggers keep it in step. A slot that is not live stays, and is current again when its frame returns.
- The caches of what is current are gone, also the one of 0316 that drops itself. `notes`, `note_ids`, `search`, `counts_by_kind` and `is_current` filter in SQL.
- A round still reads the board with its own frames and thinkers and records them at its end (0316). `Board.look_ahead` creates a temporary view `live_current` on the connection of the runner, over two temporary tables with the lists of the round. SQLite looks up `temp` before `main`, so every read of that connection uses it, and every other connection keeps the view of the board.
- `Board.outdated` (0316) reads the slots: the last run of a thinker and frame failed or was skipped and started after its slot was set.
- A retry gets its own id, `<id>~<ord>`. The earlier attempt keeps its id and its rows. `start_run` returns the id the run got.
- The table `relations` is gone, and so is `carry_relations`. `run_relations` holds what each run stated, once. A kept note names in `origin_run` the runs whose relations to or from it count for the keeping run: the origins it had in the run it was kept from, and that run when it stated relations on the note (the lookup of 0135).
- A relation is current when its run is current, or when its run is an origin of a current output and the relation has that note at one end.
- The cap of a run is the column `runs.cap`, written when the run starts. `meta.limits` is gone.
- `run_inputs(run_id, note_id)` holds the input set of a run. `Board.input_diff` gives the notes by which two input sets differ, and `checky why <repo> <thinker>` prints them for the current run against the run it replaced.
- The board check loses the two checks that compared `relations` with `run_relations` and the check of `seq`. New: a slot names a run that is shown and that belongs to its thinker and frame, `live` agrees with meta, every output is a note, every origin and every run of a relation or an input has a record.

## Consequences
Measured against commit b882b0e with `scripts/board_scenarios.py` and `scripts/board_measure.py` on the example repository with the fake models. The large board is the example with 30 moves of the head and 150 questions (1,801 runs, 7,944 notes). There is no board of Artemis on the machine that ran this, so that board is not measured.

| Measure | Before | After |
|---|---|---|
| Rows of the relation tables | 361,469 | 29,590 |
| Size of the board file | 98.0 MB | 35.3 MB |
| The export | 709 ms | 166 ms |
| `relations()` | 259 ms | 44 ms |
| Open the board and `current_note_ids()` | 19.1 ms | 1.0 ms |
| `notes(kind)`, three kinds | 20 to 32 ms | 1.8 to 3.0 ms |
| `search`, four terms | 19 to 22 ms | 0.5 to 4.8 ms |
| 150 questions | 23.8 s | 14.5 s |
| 30 moves of the head | 19.4 s | 14.9 s |
| A full run on the example, median of 10 | 0.45 s | 0.45 s |
| A run that keeps 20,000 notes with relations | 0.18 s | 0.09 s |
| Places that reset a cache of what is current | 7 | 0 |
| Board checks that only compare two copies | 2 | 0 |
| Writes that change the row of a finished run | 3 | 0 |

- The exports of seven scenarios are equal on both sides, apart from the two changes named below: a first and an unchanged run, a moved head, an input set that returns, a retired thinker, a note kept over 20 runs, 150 questions with one asked during an analysis, a failed and a partial run with its retry.
- On a board where no note is kept the gain is smaller, and two reads are slower: `is_current` is a query of about 3 microseconds where it was a lookup in a warm set, and `search` took 7 to 19 percent longer on a made board of 48,000 notes. `notes` and `counts_by_kind` were faster there too.
- A process that stops in a run leaves the same board as before: the content is whole after the next run, and the row of the stopped run stays "running". This change does not help there.
- `run_inputs` grows with every run: 130,795 rows on the large board. The file is still smaller, because the copies of the relations are gone.

Changes of meaning:
- The run list of the export is in the order the runs started. A run that was selected again keeps its place, before it moved to the end.
- On a retry the new attempt carries the suffix, before the earlier one did. Notes of the retry name that id.
- A relation that reached a run only through a kept note at its other end no longer travels on when that other note is dropped. Example: a run states `p1 -> p3` and does not hold `p3`, a later run keeps both, the next keeps only `p3`. Before, the relation stayed current with `p1` gone. Now it leaves with `p1`.
- When a thinker finds a kept note in the history and not in the current run, the source is the last shown run by start that held it. Before, a run that had been selected again counted as newer.
- A run that is used again keeps the cap it started with. Every detector has the cap in its fingerprint, so the same input is the same cap. A thinker that writes findings without that would show an old cap.

## Alternatives rejected
- One layered graph, partitioned by time: levels are not the reading direction (0003), frames overlap (0008), and the boards have a few hundred to two thousand runs.
- The sources of a note in its id (a Merkle graph): a new source would rename every note behind it.
- Read `meta.frames` and `meta.thinkers` in every statement: about 20 microseconds per statement on a board with 44 frames, and once per row inside a correlated subquery.
- Copy the old behaviour of a relation that travels through its other end: it kept relations to notes that are no longer current, and needs the copies this change removes.
- Switch `current` only at the end of a round: later thinkers read what earlier ones wrote in the same round, and a question writes beside a running analysis (0290). That needs a working state and a published state, and is its own change.
- A stable key per note apart from its content: it changes what counts as new input and needs one decision per kind. Not part of this record.
