# Plan: make the blackboard less fragile

Status: steps 1 to 5 are built on 2026-11-29, steps 6 and 7 are dropped. The decision records are `docs/adr/0311`
and `docs/adr/0316`.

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
3. Built in another form. The board drops its cache of current notes by itself, and a round records its frames when
   it has ended, so other readers keep the last complete round. No new tables: they would need a rebuilt board and
   hand work at every change of a run.
4. Built. The source of a thinker is part of its input set. The fingerprint stays hand-written, and a test fails
   when a thinker reads a setting that its fingerprint leaves out.
5. Built. Live answers of models are kept by the hash of the request, outside the board.
6. Dropped. The table `relations` has a use since the export got faster: each relation stands there once. The cap
   of a run as a column of `runs` would need a rebuilt board for a tidier meta value.
7. Dropped. A changed note must run the thinkers behind it again. What has to stay the same over runs has a key
   already (`finding_key`, `adr_id`).
