# 0197. Artemis keeps two key snapshots around pull request 13013

## Status

Accepted. Adds to 0023.

## Date

2026-11-28

## Context

A demonstration needs one real case that shows the whole path: a rule, the code that broke it, the change
that repaired it and the reason the team gave. Pull request 13013 of Artemis (merged on 2026-06-28) replaced
the direct use of `TextExerciseRepository` in `ExerciseVersionService` by `TextRepositoryApi`. The file does
not exist at `t0`, so the pair `t0..head` does not show the case.

## Decision

`config/repos/artemis.yaml` names two more key snapshots: `pre-13013` (commit 3c318f8b, the parent) and
`post-13013` (commit f159eb7b, the commit of the pull request), and the pair `pre-13013..post-13013`. They get the full analysis
like `t0` and `head`.

## Consequences

The rule finding exists at `pre-13013` and is gone at `post-13013`, and the pair has the drift items of that
one change. A run of Artemis analyses four key snapshots instead of two and takes about twice as long in the
stages that work per snapshot.

## Alternatives rejected

Showing the case only in text: the path from the finding to the line would be missing.
A general option "snapshots around every pull request": no view needs it.
