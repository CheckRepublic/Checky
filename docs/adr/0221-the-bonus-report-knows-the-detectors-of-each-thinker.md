# 0221. The bonus report knows the detectors of each thinker

## Status

Accepted. Refines 0073.

## Date

2026-11-28

## Context

`cohort.ai` lists, per period, how many findings each detector has and which detectors were checked
(`detectors_analysed`). It read the detector names from the candidates of the two snapshots. A detector
that finds nothing at both snapshots leaves no candidate, so it was missing from the list although its
thinker had finished. In the Kafka analysis `knowledge_island` was missing in this way, and the page could
not tell "checked, nothing found" from "not looked for".

## Decision

- `cohort_ai.DETECTORS` names the detectors each finding thinker checks.
- A thinker with a completed run at one of the two snapshots contributes all its detectors. The count at a
  snapshot is 0 when the thinker completed there and wrote no candidate, and it stays empty when the thinker
  did not complete there.
- A thinker that never ran at either snapshot contributes nothing, as before. Hadoop has no rule, so its
  report has no row for `rule_violation`.
- Detector names found on candidates still count, so a detector outside the table shows up as soon as it
  has a finding.

## Consequences

- The table repeats names that the detector thinkers hold. A test reads the sources of the six thinkers and
  fails when a name is missing or wrong.
- Reports get rows with 0 at both snapshots, for example `cycle.module` for Kafka.
- The version of `cohort.ai` rises, so every board writes its report again.

## Alternatives rejected

- A `detectors` field in the manifest of every thinker: the better home, but it changes the contract of
  build stage 1 for one reader in build stage 5.
- Reading the detector names from the severity table of `config/ranking.yaml`: it does not say which thinker
  writes a detector, and it holds `new_usage`, which is a drift item.
