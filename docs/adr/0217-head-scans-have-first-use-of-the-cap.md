# 0217. Head scans have first use of the cap

## Status

Accepted. Extends 0115 and 0162.

## Date

2026-11-28

## Context

Errors from an earlier revision could fill the scanner limit before a result from head. The importer
then had no findings for head.

## Decision

Resolve reported revisions before joining duplicates. Full and short hashes of the same commit
share one set of findings. Put findings from head first, then fill unused slots in severity order.
Keep the same total cap.

## Consequences

The importer receives known head findings even when older reports fill the cap. Historical findings
remain when there is space.

## Alternatives rejected

Raise the cap or cap each revision separately. Many reports could still increase the number of
notes.
