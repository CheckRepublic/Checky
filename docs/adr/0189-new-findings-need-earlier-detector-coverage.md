# 0189. New findings need earlier detector coverage

## Status

Accepted. Refines 0044 and 0141.

## Date

2026-11-28

## Context

A finding can be missing from the earlier snapshot because the writer did not report there or
because the detector reached its candidate cap. The dashboard also counted new findings directly
from the difference between two lists.

## Decision

- Mark an absent key as `new_since` only when its writer completed and wrote candidates at the
  earlier snapshot, the detector wrote fewer candidates there than the cap, and there is no
  missing-input marker for the finding type or rule.
- Include the earlier keys, writer coverage, candidate counts, cap and missing-input groups in
  the ranking fingerprint.
- Count new findings in the dashboard from `new_since`, as the briefing does.

## Consequences

A head-only scan and a detector at the cap give no new marks. The mark has no effect on ranking.

## Alternatives rejected

Using completion alone as evidence of coverage. Some writers complete without checking the earlier snapshot.
