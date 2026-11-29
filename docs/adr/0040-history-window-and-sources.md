# 0040. History window, what counts in it, and its sources

## Status

Accepted. Refined by 0190, 0191, 0194, 0274 and 0330.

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
  Churn, co-change and ownership use the current path. Ownership counts the snapshot's ancestors
  in the window and stores the date of the first counted change. The ownership note counts each
  distinct author who changed at least one file in its rows.
- The first 300 changed files of a commit are in its payload. Churn counts the rest from the
  commit attachment, or reads the Git diff for a commit note without that attachment.
  The payload counts how many commit lists exceeded 300 files (`cut_commits`).
- Git applies the mailmap before hashing e-mail addresses. Hashes with the same most-used
  nonblank name in the window count as one author. A blank name keeps its hash.
- Co-change counts pairs of production source files. A commit with more than
  `cochange_max_files` files (all files of the commit, not only source) does not count, neither
  for the pair nor for the commits of a file, so the share cannot exceed 1. Only the 5,000
  strongest pairs are stored.
- The commit notes are turned into a sorted list with numbered paths once per run of the
  program. Every snapshot walks the same list.
- The churn note names every commit of its window as a source. In an empty window it uses the
  corresponding repo.snapshot input, which is required. Commit notes are optional. The
  co-change and ownership notes name the churn note as their source.
- The churn attachment also has the commits per module, each commit once. `metric.change` needs
  this number and cannot get it from the rows per file.

## Consequences

- The three notes share one prepared view of the commit notes.
- The board gets one `derived_from` relation per commit and snapshot, not three.
- Co-change excludes large commits and keeps each path's history separate.
- Churn and co-change use the author-date window. For ownership, using the snapshot's ancestors
  avoids attributing changes from a branch that had yet to merge.

## Alternatives rejected

- Following each file independently: `git log --follow` per file repeats the Git walk and counts old paths.
- All commits as sources of all three notes: three times the relations for no extra way back.
