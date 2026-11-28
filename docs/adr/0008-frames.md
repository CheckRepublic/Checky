# 0008. Frames: repo, snapshot and pair

## Status
Accepted

## Date
2026-11-28

## Context
Some analysis is about the whole history, some about one commit, some about the change between two commits. Notes of different commits must not mix.

## Decision
- Every run has a frame, and every note carries the frame of its run.
- Frame `repo` (key `repo`): runs once, sees every note.
- Frame `snapshot` (key `snap:<sha12>`): one per configured snapshot. Sees its own notes, the repo notes and the pairs that end at this commit.
- Frame `pair` (key `pair:<sha12>..<sha12>`): one per two snapshots next to each other, plus first to last when there are more than two. Sees both snapshots, the pair and the repo notes.
- A thinker runs in a frame only when its required inputs for that frame exist.

## Consequences
- Drift thinkers read two snapshots without extra queries.
- A snapshot is resolved from a pinned commit, a date, or a ref. Two snapshots on the same commit give no pair.

## Alternatives rejected
None named in the build plan.
