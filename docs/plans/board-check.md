# Plan: make the blackboard less fragile

Status: steps 1 to 5 are built on 2026-11-29, step 3 and step 6 as tables, step 7 is dropped. The decision
records are `docs/adr/0311`, `docs/adr/0316` and `docs/adr/0317`.

## Why
What is current on a board is computed on every read from the run records, their `output_ids`, the order of the
runs, two meta values and a cache in the process. Whether a thinker runs again depends on a version string and a
fingerprint that are kept by hand. The runner guessed in places and looked fine while doing so.

## Steps
1. Built. `checky doctor`: a check that reads the whole board and names every place where its tables disagree. It
   runs after `checky run`, after a watcher round that changed the board, and in the test suite.
2. Built. The runner says when its rounds run out, `ctx.one()` refuses to pick between several notes, the check
   names runs that never ended, and `checky status` names thinkers whose last attempt failed while their earlier
   output is still shown. Open: from 50 inputs on the sources of a note change without a word (`AUTO_SOURCE_LIMIT`).
3. Built. What is current is in tables: `run_outputs` holds the output of every run, `current` the run that is
   shown per thinker and frame (`docs/adr/0317`). A round records its frames when it has ended, so other readers
   keep the frames of the last complete round (`docs/adr/0316`). Open: switch `current` at the end of a round, and
   a gate that refuses a `derived_from` to a note the run did not read.
4. Built. The source of a thinker is part of its input set. The fingerprint stays hand-written, and a test fails
   when a thinker reads a setting that its fingerprint leaves out.
5. Built. Live answers of models are kept by the hash of the request, outside the board.
6. Built. The table `relations` is gone: `run_relations` holds what each run stated, once, and a kept note names in
   `run_outputs.origin_run` the runs whose relations it brings along. The cap of a run is the column `runs.cap`.
7. Dropped. A changed note must run the thinkers behind it again. What has to stay the same over runs has a key
   already (`finding_key`, `adr_id`).
