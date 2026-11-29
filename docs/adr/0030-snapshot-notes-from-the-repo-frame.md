# 0030. feed.git writes all snapshot notes from the repo frame

## Status

Accepted. Refined by 0330.

## Date

2026-11-28

## Context

A thinker has one frame type and one catalogue row. `feed.git` writes two kinds: `git.commit`
belongs to the whole repo, `repo.snapshot` belongs to one snapshot. Two thinker classes for one
row are not allowed. The runner puts every note of a run into the frame of that run.

## Decision

`feed.git` has the frame `repo`. It writes one `repo.snapshot` note for every snapshot frame
(`ctx.snapshot_frames()`), with `valid_from` set to the commit date of the snapshot and the
subject `repo`. Both notes sit in the frame `repo`. A thinker that needs its own snapshot picks
the note with `payload["commit"] == ctx.frame.commit` and names it as the source of what it writes.

The fingerprint holds the head of the default ref, the resolved snapshot commits, `history_since`
and the patterns that decide language, role and module. A new head causes a new run.

## Consequences

- `ctx.one("repo.snapshot")` returns nothing in a snapshot frame, because it filters by frame key.
  Consumers use the commit in the payload.
- Every snapshot run sees both snapshot notes. When the head moves, the input set of the `t0` run
  of `parse.treesitter` changes too and it runs again. The result has the same content and the
  same id, so the board does not grow. The cost is the run time of one snapshot. Since 0330 a
  thinker declares `own("repo.snapshot")` and sees only its own note, so the `t0` run stays.
- Without explicit sources the runner would link a derived note to both snapshots. Consumers pass
  `sources=[their snapshot note]`.

## Alternatives rejected

- Two thinkers (`feed.git` and a snapshot feeder): breaks the catalogue, which has one row.
- Frame `snapshot` for `feed.git`: the commits would be written once per snapshot.
- A change to the runner so a thinker can name the frame of a note: a core change for one case.
