# 0187. A page says when the export holds no detail of a finding

## Status

Accepted. Refines 0137 and 0144.

## Date

2026-11-28

## Context

At an earlier key snapshot the export keeps the candidate of a finding in full only for the first 20 ranks
(0137). The others are envelopes without payload. The finding page dropped an envelope and then said "The
candidate carries no measured value" and "names no single line", under a title that names the lines.

## Decision

- A finding keeps its envelope candidate in a field of its own (`detailOmitted`). `candidate` stays empty, so
  no view reads a payload that is not there.
- The finding page then says that measures, places and code are not in the export and are on the board, shows
  the summary of the envelope as the statement, and links the envelope. Rank, score and factors come from the
  ranked note and stay complete.

## Consequences

The page of a finding below rank 20 of an earlier snapshot no longer states something false. The detail itself
stays out of the export.

## Alternatives rejected

Exporting every candidate of every key snapshot: the export of Artemis would more than double.
Showing the envelope as an empty note: 0144 rejects it.
