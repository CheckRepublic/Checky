# 0040. History window, what counts in it, and its sources

## Status

Accepted. Refined by 0190.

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
  Churn and co-change are measured per path. Ownership follows Git-detected renames backward
  among the snapshot's ancestors in the window, stopping when a file was added. Ownership stores
  the first observed change at the current path and the first counted change across paths.
- The first 300 changed files of a commit are in its payload. Churn counts the rest from the
  commit attachment, or reads the Git diff for a commit note without that attachment.
  The payload counts how many commit lists exceeded 300 files (`cut_commits`).
- The Git mailmap canonicalizes author aliases. An author is the hash of the resulting e-mail.
  The name shown is the name this author used most often in the window.
- Co-change counts pairs of production source files. A commit with more than
  `cochange_max_files` files (all files of the commit, not only source) does not count, neither
  for the pair nor for the commits of a file, so the share cannot exceed 1. Only the 5,000
  strongest pairs are stored.
- The commit notes are turned into a sorted list with numbered paths once per run of the
  program. Every snapshot walks the same list.
- The churn note names every commit of its window as a source. In an empty window it uses the
  corresponding optional repo.snapshot input. The co-change and ownership notes name the churn
  note as their source. The runner still needs at least one git.commit note on the board.
- The churn attachment also has the commits per module, each commit once. `metric.change` needs
  this number and cannot get it from the rows per file.

## Consequences

- The three notes share one prepared view of the commit notes and Git path changes.
- The board gets one `derived_from` relation per commit and snapshot, not three.
- Co-change excludes large commits and keeps each path's history separate.
- Churn and co-change use the author-date window. For ownership, using the snapshot's ancestors
  avoids attributing changes from a branch that had yet to merge.

## Alternatives rejected

- Following each file independently: `git log --follow` per file repeats the Git walk. Ownership reads path changes once for all snapshots.
- All commits as sources of all three notes: three times the relations for no extra way back.
