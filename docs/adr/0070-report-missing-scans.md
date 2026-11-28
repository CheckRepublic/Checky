# 0070. Report missing scans

## Status

Accepted

## Date

2026-11-28

## Context

A scanner runs on the newest tree. Some repositories have no imported scanner results. The write gate requires a source for every finding.

## Decision

Make `scan.finding` optional for `import.scan`. When no result applies, emit one `not_analysed` finding with the newest `repo.snapshot` as its source. Honor a scanner result's commit locator when supplied.

## Consequences

The report explains when the scanner has supplied no evidence. Empty imports and missing imports have the same status until the board has a note for a scanner run.

## Alternatives rejected

Requiring `scan.finding` would suppress the missing status. Writing a clean result would require evidence that a scan completed.
