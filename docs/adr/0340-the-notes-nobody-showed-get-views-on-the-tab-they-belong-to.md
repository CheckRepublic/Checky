# 0340. The notes nobody showed get views on the tab they belong to

## Status

Accepted. Builds on 0326, 0337, 0338, 0339 and 0341.

## Date

2026-11-29

## Context

A comparison of the board with the pages showed a gap. The pages drew structure and review figures. What the
board knows about tests, bugs, releases, the mix of work and the history of single modules had no view. Some of
it lay in the export and no page read it: the module metrics of every snapshot, the files by role of
`repo.snapshot`, the endpoints of `api.surface` per module, the release events, the ranked findings of older
snapshots and the counts of `adr.coverage`. The rest never left the board: per-module counts of tests, authors,
bug fixes and review, the kinds of merged work per month, AI markers per tool, the bug backlog, each reviewed
pull request, the time from merge to release, and the change that introduced a new dependency.

## Decision

- Sixteen views, each on the tab that already answers the question. No new tab.
  - Map: a module over time and its endpoints, on the module page; the colours "without a test", "one
    author", "bug fixes" and "thin review"; the lines "changes together".
  - Findings: findings over time.
  - Drift: releases as marks on the time axes, the mix of files, the API per module, the change behind a
    difference.
  - Decisions: from changes to decisions.
  - Insights: modules to be careful with, bug reports over time.
  - Before/after: what the merged changes were, AI markers per month.
  - Team: every pull request as a dot, from merge to release.
- What needs data that never left the board comes from four new deterministic thinkers, each with a note of
  its own, after the pattern of 0326: `module.facts` (0341), `work.facts` (0337), `flow.facts` (0338) and
  `drift.cause` (0339). No existing note changes, so no model is asked again.
- Each view reads its note or notes itself and draws nothing when they are missing, so an older export shows
  the page as before.

## Consequences

- An export written before the four thinkers ran shows only the views that read notes the export already had.
- Not built: results of CI and of production. The feed holds five days of mostly skipped CI runs and no
  production deployment, so a view would draw almost nothing.
- Some views were checked only with a hand-written note, because the new thinkers had not run on the board
  yet. They need a look on real notes after the next run.
