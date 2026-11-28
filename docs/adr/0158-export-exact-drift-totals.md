# 0158. Export exact drift totals

## Status

Accepted. Extends 0137.

## Date

2026-11-28

## Context

The drift detail limits keep the export small. Counting exported detail on a page understated
the measured drift, especially for endpoint changes.

## Decision

Count measured drift items in the manifest before detail limits apply. Leave coverage notes out (0205). Use the pair frame key
for `drift_totals` by item type and `drift_directions` by direction. Keep the detail selection and
`not_exported` rules. The Drift and Bonus pages use the manifest counts and state how many rows
are shown when lists are shorter. Per-module endpoint counts describe the exported items.

## Consequences

A reader can see the measured counts and the limits of the detail. An earlier manifest without
these fields can still show counts of exported items.

## Alternatives rejected

The omission counts alone cannot recover the totals by type and pair. Removing the detail limits
would make the export larger.
