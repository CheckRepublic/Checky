# 0023. History window since 2023-01-01 and the snapshots t0 and head

## Status
Accepted

## Date
2026-11-28

## Context
Churn and co-change need history, but the full history of Hadoop or Kafka costs time. The challenge bonus compares the state before and after March 2025. Bulk commits distort co-change.

## Decision
- History for churn and co-change starts at `history_since`, default 2023-01-01.
- Commits that change more than 50 files do not count for co-change (limit `cochange_max_files`, default 50).
- Two snapshots per repo: `t0` is the last commit before the cutoff 2025-03-01 on the first-parent line of the default branch. `head` is the default ref.
- The two snapshots form the pair `t0..head`. The pair frame feeds the drift analysis.
- Snapshots are ordered by the date of their commit. Two snapshots of the same moment keep the order of the repo file, whatever their labels are.
- All three repos also get a light snapshot at every quarter start: the last commit before the first
  day of the quarter, labelled `YYYY-MM`. The repo file switches this on with `quarterly_since`.
  Kafka and Hadoop start at 2024-01-01. Artemis starts at 2024-10-01.

## Consequences
- A repo file can override the date, the cutoff and the limit. The test fixture starts its history at 2024-01-01.
- Artemis has 9,606 commits before the cutoff and 3,202 after it (plan, counted on 27 November).
- Artemis has no light snapshot before October 2024. Until the third quarter of 2024 the server code
  sits under the package root `de/tum/in/www1/artemis` in a layout by layer (domain, service, web).
  The module patterns do not cover it, so such a snapshot has no server module and more than 1,500
  unmapped production files (measured: 1,517, 1,619 and 1,680 for 2024-01, 2024-04 and 2024-07).
  A pattern for the old root would turn the layers into false modules.
- A snapshot whose layout the module patterns do not cover shows up as a high
  `unmapped_production_files` in its dependency graph note. Measured over all snapshots on
  28 November: Artemis 7 to 11, Kafka 0 to 1, Hadoop 0.

## Alternatives rejected
Counting bulk commits in co-change: they make unrelated files look coupled.
