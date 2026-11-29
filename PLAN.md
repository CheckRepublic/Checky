# Plan: the data structure of the blackboard

Status: steps 0 to 3 and 5 are built on 2026-11-29. The check of step 5 says the new board is better, with the
numbers and the changes of meaning in `docs/adr/0312`. Step 4 is open: it needs one decision per kind. The
optional gate check of step 3 is left out, because it changes what the gate refuses. The large board of step 5
is the example with 30 moves of the head and 150 questions, there is no board of Artemis on the machine.
It continues steps 3, 6 and 7 of `docs/plans/board-check.md`.

## Why

The board is already a graph of typed notes with levels and frames. Its weak places are not the shape of the graph:

- What is current is computed on every read from `runs.seq`, the JSON in `runs.output_ids`, `meta.frames`,
  `meta.thinkers` and a cache in the process.
- `select_run` changes `seq` and a retry renames run ids, on a board that is append only.
- A relation is stored twice (`relations`, `run_relations`), and a kept note copies its relations into every new run.
- The input set of a run is stored as a hash only, so nobody can say why a thinker ran again.
- The note id covers the summary, so a reworded summary is new input for every thinker behind it.

One layered DAG does not fit the data: levels are not the reading direction (0003), frames overlap (0008), and
only `derived_from` and `evidence` are free of cycles.

## Target

Four structures, each stored on its own:

- Versions: the notes as they are, immutable, with a content hash as id.
- Derivations: which run read which notes and wrote which notes, as tables. This is the real DAG.
- Current: one row per thinker and frame that names the run whose output is shown.
- Entities: a stable key per note apart from its content (last, and apart from the rest).

## Steps

### 0. Record the old board first
Step 5 compares against the code of today. That is only possible if the numbers exist before step 1 changes it.

- A script `scripts/board_measure.py` that reads a board and prints the measures of step 5 as JSON.
- Run it on the commit before step 1, on the boards listed in step 5. Keep the output in `docs/plans/board-baseline.json`.
- Keep the export of the fixture repository for each scenario of step 5 as the reference.

### 1. What is current as tables
- `store.py`: new tables `run_outputs(run_id, note_id, origin_run)` and `current(thinker, frame_key, run_id)`.
  `runs.output_ids` and `runs.seq` go.
- `finish_run` writes the output rows and sets the slot in `current` for a run that is `done` or `partial`.
- `select_run` is one update of `current`.
- `_query_current_runs` and `current_note_ids` are SQL joins. The caches `_current_ids` and `_current_runs` go.
- `notes`, `note_ids`, `search` and `counts_by_kind` filter with a join, not in Python.
- `meta.frames` and `meta.thinkers` stay as the filter for what is live. A slot of a frame that is not live stays
  in `current`, so a frame that returns is current again.
- `runner.py`, `commands/ask.py`: kept ids are passed apart from accepted ids.
- `Board.runs()` still returns `output_ids`, because the export reads it.
- `doctor.py`: the check for two runs at the same place in the order goes. New: every row of `current` names a
  run that is shown.
- `SCHEMA_VERSION` 5.

Not part of this step: switching `current` only at the end of a round. Later thinkers read what earlier thinkers
wrote in the same round, and a question writes beside a running analysis (0290). That needs a working state and a
published state, and a step of its own.

### 2. One table for relations
- `relations` goes. `insert_relation` writes `run_relations` only.
- `carry_relations` goes. A kept note gets `origin_run`: the last run that held it (the lookup of 0135 stays).
- A relation is current when its run is current, or when its run is the `origin_run` of a current output at one
  of its ends.
- The cap of a run moves from `meta.limits` to a column `runs.cap`.
- `doctor.py`: the two checks that compare `relations` with `run_relations` go.

### 3. The input set of a run
- New table `run_inputs(run_id, note_id)`, written by `start_run` from the ids the runner already has.
- A command or a function that names the notes by which two input sets of a thinker and frame differ.
- Optional: the gate refuses a `derived_from` whose target is neither an input of the run nor in the same batch.

### 4. A stable key per note (apart, needs its own record)
- `Note.key`, set by the gate from kind, frame and the finding key or the subject.
- Open: which fields of a kind are its facts, so that a new wording is no new input. One decision per kind.
- This step changes what counts as new input. It is not covered by the equality check of step 5 and gets
  its own comparison.

### 5. Check that the new board is better than the old one
The steps above are only worth keeping if this check says so. It runs after steps 1 to 3, with the script and the
reference of step 0.

Boards: the fixture repository (0027) for the scenarios, and one large board (Artemis, 432 runs in the last
export) for time and size. The models are stubbed as in the test suite, so both sides get the same answers and a
rebuild costs nothing.

**a. The same result.** Old and new code run the same scenario on an empty board. The exports must be equal
except for times and the fields that were removed on purpose. Scenarios:
- a first run, and a second run without any change (nothing runs)
- the head moves to a new commit
- an input set returns (the earlier run is selected again)
- a required input is gone (the thinker is retired)
- a note is kept over 20 runs, then leaves the output, then comes back
- a question is asked while an analysis runs, and 150 questions one after another
- a run fails, a run is partial and is tried again

**b. The measures.** Old against new, on the same board:

| Measure | Expected |
|---|---|
| Rows of the relation tables after the 150 questions | grows per relation, not per relation and run |
| Size of the board file | not larger |
| Time of `current_note_ids`, `notes(kind)`, `search`, the export | not slower |
| Time of one full run on the fixture | not slower |
| Places that reset a cache of what is current | 0 |
| Checks of `checky doctor` that exist only to compare two copies | 0 |
| `UPDATE` statements on rows of finished runs | 0 |
| "Why did this thinker run again" | answered with the notes that differ |

**c. A process that stops.** Stop the process at each write of a run (after `start_run`, in the gate, before
`finish_run`). After every stop `checky doctor` reports nothing except the run that never ended, and the next run
repairs it. Compare with the old code at the same places.

**The decision.**
- (a) must hold for every scenario. A difference is a bug or a change of meaning, and each one is named.
- No time or size of (b) may be worse by more than 10 percent. This limit is a proposal, change it before step 0.
- At least the relation rows, the caches and the doctor checks must improve as expected.
- If this is not met, the result is written down with its numbers and the step that failed is not merged. A
  result that says "not better" is a valid end of this plan.
- The numbers of both sides go into the decision record of this change.

## How to run the comparison
Both scripts take `--tree`, the checkout whose `src/` and `tests/` they use, so the same script runs the old and
the new code. The old code is commit `b882b0e`, the last one before step 1. All of it runs on the example
repository with the fake models, without network. One pass takes about two minutes per side.

```sh
OLD=$(mktemp -d) && git archive b882b0e | tar -x -C "$OLD"    # the old code, beside this checkout
OUT=$(mktemp -d)

# a. the same result: seven scenarios per side, then the differences. Code 1 when a scenario differs.
uv run python scripts/board_scenarios.py --tree "$OLD" --out "$OUT/old"
uv run python scripts/board_scenarios.py --tree .      --out "$OUT/new"
uv run python scripts/board_scenarios.py --compare "$OUT/old" "$OUT/new"

# b. the measures: build the large board on each side, then read it
uv run python scripts/board_scenarios.py --tree "$OLD" --scale --board-out "$OUT/old-scale/board.sqlite" --out "$OUT/old-scale.json"
uv run python scripts/board_scenarios.py --tree .      --scale --board-out "$OUT/new-scale/board.sqlite" --out "$OUT/new-scale.json"
uv run python scripts/board_measure.py --tree "$OLD" --board "$OUT/old-scale/board.sqlite" > "$OUT/old-measure.json"
uv run python scripts/board_measure.py --tree .      --board "$OUT/new-scale/board.sqlite" > "$OUT/new-measure.json"

# c. a process that stops
uv run python scripts/board_scenarios.py --tree "$OLD" --stop --out "$OUT/old-stop.json"
uv run python scripts/board_scenarios.py --tree .      --stop --out "$OUT/new-stop.json"
```

What to read:
- (a) prints `equal` or the paths that differ per scenario. Expected: only the order of the run list in
  `input_returns` and `retire`. `--only first_run,retry` runs a part.
- (b) `*-scale.json` has the time of the first run, the head moves and the questions. `*-measure.json` has the
  rows per table, the size of the file, the time of each read and the counts from the source. The times depend on
  the machine: run both sides one after the other on the same machine.
- (c) has per stop point what the board check says after the stop and after the next run, and whether the content
  equals a run that was not stopped.
- `docs/plans/board-baseline.json` holds the numbers of the old code as recorded on 2026-11-29, for a machine
  that has no copy of the old code at hand.

For a real board, run `scripts/board_measure.py --board <file>` on a board of each layout, with `--tree` set to
the code that wrote it. A board of the old layout is refused by the new code and the other way round.
