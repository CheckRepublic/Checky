# 0192. Hotspot percentiles display below one hundred

## Status

Accepted. Refines 0043.

## Date

2026-11-28

## Context

Rounding the percentile to a whole number displayed 99.91 as 100 in hotspot summaries.

## Decision

Round the displayed percentiles down to one decimal. Display a maximum of 99.9. Keep the
numeric measures at their original precision.

## Consequences

The summary never rounds a near-maximum percentile up to 100. Scores and ranks use the original measures.

## Alternatives rejected

Using 99 as the maximum display. A decimal place gives more detail at the high end.
