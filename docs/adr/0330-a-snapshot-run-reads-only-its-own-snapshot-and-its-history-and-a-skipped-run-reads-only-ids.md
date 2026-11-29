# 0330. A snapshot run reads only its own snapshot and its history, and a skipped run reads only ids

## Status

Accepted. Refines 0009, 0030 and 0040.

## Date

2026-11-29

## Context

Measured on Apache Kafka with 29 snapshots and 8,117 commit notes, without models:

- A round with nothing new took 14.5 s, 13 s of it in gathering inputs. The runner read and decoded every
  input note of every thinker and frame (518 steps, 2.5 million `json.loads`) before it knew that the input
  set was one it had processed.
- One more commit on the default branch took 71 s and 112 runs. `parse.treesitter` and `history.churn` ran
  for all 28 snapshots that had not changed and wrote the same notes. `feed.git` writes every `repo.snapshot`
  note into the repo frame (0030), so a new head note is new input for every snapshot. `history.churn` reads
  every `git.commit` note, so one new commit is new input for every snapshot. `detector.disabled`,
  `detector.duplicates`, `api.surface` and `evidence.spans` ran again for the old key snapshots the same way.

## Decision

- **A skipped run reads only ids.** The input set is built from the ids of the visible notes, as before, by
  one query per kind. `ctx.inputs` reads the notes of a kind when the fingerprint or the run first asks for
  it. The ids and their order are the same as before, so a thinker whose input is not narrowed keeps its
  input hash. `ctx.board.note_ids(kind, frames)` gives a fingerprint the ids without the notes;
  `cohort.ai` uses it for the commit notes.
- **A consumed kind can have a scope** (`Consumes.scope`, `own(...)` in the manifest). The runner leaves the
  other notes out of the input set and out of `ctx.inputs` alike, so a thinker that reads more than it
  declares misses notes in a test instead of going stale on a board.
  - `own`: only the notes whose `payload.commit` is the snapshot commit, or one of the two commits of a pair.
    Not allowed in the repo frame.
  - `history`: in a snapshot frame only the commit notes authored up to the commit date of the snapshot, and
    every ancestor of the snapshot commit since `history_since` whatever its author date. The ancestry is the
    one `history.churn` walks with, read once per snapshot and round and only when a later commit exists.
    A note without a commit subject stays in.
- **Narrowed:** `parse.treesitter`, `history.churn`, `detector.duplicates`, `detector.disabled`,
  `api.surface` and `evidence.spans` read `repo.snapshot` as `own`. Each of them took its own note by its
  commit already and names it as the source. `history.churn` reads `git.commit` as `history`. A commit left
  out is authored after the window and no ancestor, so the walk skips it and applies none of its renames.
  Paths that only such commits touch get other numbers or none, and every output is keyed by path.
- **`history.churn` prepares the commit notes once per program** as before (0040), now from the notes of
  every snapshot it has seen: a snapshot adds the notes the list does not hold yet and walks its own. The key
  holds the head of the default ref, because the renames come from its history.

## Consequences

Measured on the example repository with the complete configuration (two named snapshots, the quarterly
ones, scanner results and reviews), a cold run with the fake models, then one more commit on the default
branch, then a round with nothing new, each with the code of main and with this change:

- The same 1,213 notes and 1,999 relations after the cold run, the same 1,454 notes (1,216 current) and 2,001
  relations after the new commit, and no run in the last round. No `derived_from` relation changes: every
  narrowed thinker names its sources itself.
- The round after the new commit ran 41 runs instead of 60. `parse.treesitter` and `history.churn` no longer
  run for t0 and the seven quarterly snapshots, nor `detector.duplicates`, `detector.disabled` and
  `evidence.spans` for t0.
- A round with nothing new decodes no input note for the thinkers that do not look up notes in their
  fingerprint (a test covers it).

On a board written before this change, the first round runs these thinkers once in every frame, because
their input set or their code changed: the six narrowed ones and `cohort.ai`. They write the notes they wrote
before, so nothing after them runs again. A run record of a narrowed thinker counts fewer input notes.

Left broad, because the thinker reads the whole visible set or the proof would need more than its code shows:

- `news.facts` and `verdict.balance` (pair): they write only for pairs that end at the newest snapshot, which
  a new commit replaces anyway, and they read changes from long before the span ("usual", the median before
  the cutoff). Every other pair has the fingerprint `False` and runs without writing.
- `cohort.ai`, `classify.drift` (pair) and `detector.review` (snapshot) read `change` or `change.review` by
  dates of their own, and `classify.drift` reads every decision record.
- `import.scan` reads the snapshot notes itself and only in the newest snapshot; their ids are part of its
  fingerprint.

## Alternatives rejected

- `feed.git` writes each `repo.snapshot` note into its snapshot frame: a run puts its notes into its own
  frame, and 0030 rejected a change of that rule for one case.
- Narrowing `git.commit` by the author date alone: an ancestor authored after the snapshot (a clock that ran
  ahead) still renames files for `history.churn`, so its output could go stale.
- A cache of decoded notes in the runner: the board is the memory (0009), and the ids are enough to skip.
