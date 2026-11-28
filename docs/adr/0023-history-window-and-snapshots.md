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
- Quarterly snapshots from 2024 are planned only for Artemis and only if time allows.

## Consequences
- A repo file can override the date, the cutoff and the limit. The test fixture starts its history at 2024-01-01.
- Artemis has 9,606 commits before the cutoff and 3,202 after it (plan, counted on 27 November).

## Alternatives rejected
Counting bulk commits in co-change: they make unrelated files look coupled.
