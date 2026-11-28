# 0040. History window, what counts in it, and its sources

## Status

Accepted

## Date

2026-11-28

## Context

`history.churn` runs once per snapshot, also for the light ones: 16 runs on Artemis with about
6,000 commit notes each. It writes three notes: churn, co-change and ownership. The commit notes
list at most 300 files, and Artemis moved most of its files in 2024 and 2025.

## Decision

- The window is `history_since` up to the commit date of the snapshot. A commit belongs to the
  window by its author date. `commits_12m` counts the 365 days before the snapshot.
- Only files that exist in the snapshot have a row (`git ls-tree` of the snapshot commit).
  Renames are not followed: a renamed file starts again at its new name.
- A commit with a cut file list counts for the files it lists. The payload says how many such
  commits the window has (`cut_commits`).
- An author is the hash of the e-mail. The name shown is the name this author used most often in
  the window.
- Co-change counts pairs of production source files. A commit with more than
  `cochange_max_files` files (all files of the commit, not only source) does not count, neither
  for the pair nor for the commits of a file, so the share cannot exceed 1. Only the 5,000
  strongest pairs are stored.
- The commit notes are turned into a sorted list with numbered paths once per run of the
  program. Every snapshot walks the same list.
- The churn note names every commit of its window as a source. The co-change and the ownership
  note name the churn note as their source. They are built in the same pass over the same
  commits, and the chain still ends at the commits.
- The churn attachment also has the commits per module, each commit once. `metric.change` needs
  this number and cannot get it from the rows per file.

## Consequences

- On Artemis the three notes of 16 snapshots take about 3 seconds in total.
- The board gets one `derived_from` relation per commit and snapshot, not three.
- Artemis has few co-change pairs: most of its pull requests touch more than 50 files, and the
  renames cut the history of many files. The finding says which commits it counts.
- A commit that was written before the snapshot and merged after it counts for the snapshot.
  With squash merges this is rare.

## Alternatives rejected

- Ancestors of the snapshot commit instead of the author date: exact, but needs a Git call the
  reader does not have.
- Following renames: `git log --follow` per file is too slow, and the commit notes store only the
  new path of a rename.
- All commits as sources of all three notes: three times the relations for no extra way back.
