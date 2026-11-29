# Plan: make the blackboard less fragile

Status: steps 1 and 2 are built on 2026-11-29, then step 6 and a part of step 3. The decision record of steps 1
and 2 is `docs/adr/0311`. Steps 4, 5 and 7 are proposals.

## Why
What is current on a board is computed on every read from the run records, their `output_ids`, the order of the
runs, two meta values and a cache in the process. Whether a thinker runs again depends on a version string and a
fingerprint that are kept by hand. The runner guessed in places and looked fine while doing so.

## Steps
1. Built. `checky doctor`: a check that reads the whole board and names every place where its tables disagree. It
   runs after `checky run`, after a watcher round that changed the board, and in the test suite.
2. Built in part. The runner says when its rounds run out, `ctx.one()` refuses to pick between several notes, and
   the check names runs that never ended. Open: a failed thinker leaves its earlier output current and no view says
   so, and from 50 inputs on the sources of a note change without a word (`AUTO_SOURCE_LIMIT`).
3. Built in part. What is current is in tables: `run_outputs` holds the output of every run, `current` the run
   that is shown per thinker and frame. Open: switch `current` at the end of a round, so a reader always sees the
   last complete state, and a gate that refuses a `derived_from` to a note the run did not read.
4. The version of a thinker from the hash of its source, and its fingerprint from the settings it read.
5. A cache of model answers by the hash of the request, so a rebuilt board costs nothing.
6. Built. The table `relations` is gone: `run_relations` holds what each run stated, once, and a kept note names in
   `run_outputs.origin_run` the runs whose relations it brings along. The cap of a run is the column `runs.cap`.
7. A stable key per note apart from its content, so a reworded summary starts no cascade.
