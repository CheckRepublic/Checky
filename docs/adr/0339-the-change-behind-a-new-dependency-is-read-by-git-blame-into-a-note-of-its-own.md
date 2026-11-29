# 0339. The change behind a new dependency is read by git blame into a note of its own

## Status

Accepted. Builds on 0137, 0314 and 0326.

## Date

2026-11-29

## Context

A drift item of the type `new_usage` or `edge_targets` says that a module imports another module, or other files
of it, at the later snapshot of a pair. Its locations are the import lines at the later snapshot. A reader then
asks which change added them. The field `drift.item.changes` was meant for that and has stayed empty.

Filling it is no option. `classify.drift`, `verdict.balance` and other thinkers read drift items, and a model
thinker that sees a changed drift item asks its model again. On the live server that costs money on the next
round, for a field no model needs.

The export holds a change only when another note points to it (0137, 0326), so the dashboard cannot find the
change of a line by itself.

## Decision

- A new thinker `drift.cause` (deterministic, pair frame, stage 3, no model) writes one note of the new kind
  `drift.cause` for every key pair that has drift items. The kind is exported whole. `drift.diff` and
  `drift.item` do not change.
- It asks about the drift items of the pair of the types `new_usage` and `edge_targets` with at least one
  location. Other types are left out, also the api items that carry a location: a handler line is no import.
- For every file it runs one `git blame --line-porcelain <earlier commit>..<later commit>` with one `-L` per line
  of all items in that file. The range stops the walk at the earlier snapshot: a line that Git marks as
  boundary was last touched at the earlier snapshot or before it and has no cause. A commit of a pull request
  branch written before the earlier snapshot and merged after it counts, because the earlier commit cannot
  reach it. The thinker reads the clone with Git commands only, so it runs the same in the container of the
  live server, and it names the clone in `sources`.
- A commit maps to a change when the change note lists it in `commits`, or when it is the merge commit of the
  pull request of the change (a conflict fix in the merge itself). A commit that no change names has no cause.
  Its subject is not read, because the subject of a merge commit holds the login of the owner of the branch.
- The payload has `asked` (items with a location), `found` (of them the ones with at least one change), a plain
  sentence `method`, and per drift item id at most five changes, the one with the most lines first, each with
  the change id, the pull request number, the title, the merge time and the number of lines.
- No relation leads to the change notes, and they are no sources: a source would bring every named change into
  the export. The sources are the drift items the note asked about. The dashboard builds the link from the
  pull request number.
- Privacy: git blame prints the author of every line. The thinker reads past it and keeps nothing of a person.

## Consequences

- An export written before the thinker ran, or of a pair without drift items, has no such note. A page then
  draws nothing for it.
- Blame names the last commit that touched a line. A change that only reformatted an import line, or moved it,
  is named instead of the one that added the dependency. The note says "last touched", not "added".
- A file that is missing at the later commit and a line past its end give no cause and are counted in the log.
- Measured on Artemis (production board, 29 Nov 2026): the pair t0..head asks about 57 items with 216 lines in
  156 files, and git blame named a change for 215 of them in about 10 seconds. The four key pairs took 13.6
  seconds together.
- The export follows the sources of an exported note, so every drift item the note asked about is exported, also
  one beyond the limit of 100 items per type of a key pair (0137), and every key of `items` is found. On Artemis
  all of them are within that limit already, so the export does not grow there.
