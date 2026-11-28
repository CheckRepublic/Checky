# 0150. The CI feeder and the API surface belong to build stage 3

## Status

Accepted

## Date

2026-11-28

## Context

The concept places `feed.ci` and `api.surface` in build stage 4. Two thinkers of stage 3 read their
output: `link.change` joins CI runs and releases to a change, and `drift.diff` reports endpoints that
were added, removed or changed between two snapshots. The stages are stacked pull requests, and each
must work and be tested on its own. Without the two thinkers stage 3 could neither show API drift nor
test the CI part of a change.

## Decision

`feed.ci` and `api.surface` have `stage = 3` and ship with the stage 3 pull request. Their ids, kinds
and levels are those of the catalogue.

## Consequences

Stage 3 shows drift of the API surface and changes with their CI runs and releases. Stage 4 keeps
the scanner import, the test map, the finding for hotspots without a direct test reference, and
the questions.

## Alternatives rejected

Skipping the affected tests in stage 3: the stage would ship code paths nobody ran.
Making the two inputs appear only in stage 4: API drift is part of the drift story, not of the breadth.
