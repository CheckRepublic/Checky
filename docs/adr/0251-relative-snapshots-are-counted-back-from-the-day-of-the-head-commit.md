# 0251. Relative snapshots are counted back from the day of the head commit

## Status

Accepted. Extends 0023 and 0063.

## Date

2026-11-28

## Context

The briefing of the day says what changed since yesterday and since 30 days ago. Until now a snapshot was a
fixed date (`before`), a pinned commit (`commit`), a ref (`ref`) or a quarter start (0023). None of them moves
with the head, so there was no pair "yesterday to head" and no value per day for the last two weeks.
`before` is resolved on `default_ref`. The head snapshot may name another ref, so "the day before the head"
has to be resolved on the commit of the head snapshot itself.
`drift.changepoint` compares every step between two neighbouring snapshots with the median of all steps (0063),
and `adr.retro` writes a decision draft for each changepoint. A step per day would change that median.

## Decision

- A snapshot entry may say `days_before_head: N`. It is the last commit before 00:00 UTC of (the UTC day of
  the head commit minus N days), on the first-parent line of the head commit. 0 is the day before the head.
- The head is the first snapshot entry that names a `ref`, or none of `commit`, `before` and
  `days_before_head`. In an entry `commit` wins over `before`, `before` over `days_before_head`, and that
  over `ref`.
- `daily_light: N` in the repo file adds N light snapshots, one per day before the day of "0 days before".
  The label is the ISO date of the day whose end the snapshot shows. With the head on 2026-11-27 and
  `daily_light: 13` the labels run from `2026-11-13` to `2026-11-25`.
- A day whose commit is already a snapshot is skipped. The days are resolved oldest first, so a commit that
  stays the last one over a weekend carries the date of the first of these days.
- When the history does not reach back to the day, the snapshot is left out. This also holds for
  `days_before_head`. A named snapshot from `days_before_head` is never skipped for sharing a commit.
- These snapshots carry `relative: true` in the frame, in the frames the board records and in the snapshot
  entry of the manifest.
- A relative snapshot is no step. The pairs "each snapshot to the next" are built over the other snapshots
  only. A relative snapshot has a pair only when `compare` names it.
- "The key snapshot before this one" of `briefing.persona` is never a relative snapshot, and the trend series
  of a briefing holds no relative snapshot other than its own.
- `drift.changepoint` takes its steps from the snapshots that are not relative. With too few steps for a
  median, a comparison that starts at a relative snapshot is not the one changepoint.
- The export calls a frame key light only when no key snapshot has that key.
- In the dashboard `manifest.snapshots` leaves relative snapshots out. `manifest.all_snapshots` keeps them
  with the flag.
- Artemis, Kafka and Hadoop get `d30` (30 days), `prev` (0 days), `daily_light: 13` and the pairs
  `[d30, head]` and `[prev, head]` after the pairs they had. The first pair stays first, because `rank.score`
  reads it.

## Consequences

- `prev` and `d30` are key snapshots. They get the full analysis, like the snapshots of 0197, and their pairs
  with the head keep every drift item. Model thinkers still work on `head` only.
- The snapshots that are not relative, and the keys of the steps between them, are the same as without relative
  snapshots (test `test_the_steps_between_the_snapshots_do_not_change`).
- A relative snapshot is another commit after the head moved to a new day. The old one stays on the board as
  history, like an old head (0239).
- A weekend or a quiet week gives fewer than 13 daily snapshots.
- On the first day of a quarter `prev` is the commit of the quarter start. Then two snapshots share one frame
  key, a light one and a key one, and the declared pair `prev..head` takes the place of the step from the
  quarter start to the head: same key, other label, all drift items. Measured on the example with quarter
  starts: the run completes with no failed run and no refused note.
- The changepoints and the decision drafts derived from them are the same notes as without relative snapshots.
  Measured on the example with quarter starts: 8 steps, a median of 0.0742 and the same three changepoint notes
  (test `test_snapshots_counted_back_from_the_head_are_no_steps`). With relative snapshots among the steps the
  test fails: the changepoints are other notes.
- On a day when `prev` shares the commit of a quarter start, the notes of that snapshot are exported in full,
  like those of every key snapshot.
- `manifest.pairs` holds `d30..head` and `prev..head`, because they are key pairs. The pages that list the
  key pairs (overview, drift, decisions, bonus) get these two as well. `t0..head` stays the first one.

## Alternatives rejected

- A fixed `before` date that someone edits every day: the repo file would change with every run.
- Resolve on `default_ref`: it can name another ref than the head snapshot, and a local `HEAD` does not move
  with a fetch.
- Count back from the wall clock: the same clone would give other snapshots on another day, and a test could
  not pin them.
- Count back in the local time of a team: the commit dates are stored in UTC, and three repositories have no
  common local time.
- Let relative snapshots be steps: a step per day changes the median of `drift.changepoint` and with it the
  decision drafts.
- Skip the quarter start when a relative snapshot holds its commit: the steps would change on those days.
- Light `prev` and `d30`: the comparison needs the rule checks and the findings of both sides, and a light
  snapshot has neither.
