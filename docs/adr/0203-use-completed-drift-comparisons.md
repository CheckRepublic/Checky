# 0203. Use completed comparisons for the changepoint baseline

## Status

Accepted. Refines 0063.

## Date

2026-11-28

## Context

Both dependency graphs can exist when no drift comparison has finished. Filling these gaps with zero lowers the median.

## Decision

Require both graphs and a completed comparison. Include pair completion in the run fingerprint. A completed comparison can contribute a zero even when it wrote no items.

## Consequences

A successful retry can change the baseline without producing any drift items.

## Alternatives rejected

Requiring a drift item in every step would discard measured zeroes.
