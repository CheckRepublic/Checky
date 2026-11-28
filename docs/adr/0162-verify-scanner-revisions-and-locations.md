# 0162. Scanner revisions and locations

## Status

Accepted. Revises 0115. Extended by 0217.

## Date

2026-11-28

## Context

A scan can describe an older checkout. Its paths and line ranges can also point outside the scanned
Git tree. Labelling it as a scan of the head made both claims appear verified.

## Decision

- Prefer the revision recorded by the report. A sibling file named like the report plus .commit
  supplies the revision when the report gives none. Its content is part of the input fingerprint.
- A scan of another known revision contributes no finding for head. When this leaves no results for
  head, the status finding names the scanned revision. Results of unknown revision are imported with
  a visible revision hint and without code links.
- Decode file URIs and use the mapped scan root or the configured clone root. Keep a file locator
  only for a tracked file at the scanned commit. If the report gives a line range, verify both ends
  against the file before keeping it. Other findings have a repository subject and keep any package.
- Resolve rule definitions by id or index. Skip passing, inapplicable and unlevelled informational
  results. For duplicates of the same revision, tool, rule, path, line and package, keep the highest
  severity. Break ties by the sorted content of the result. Findings from head have first use
  of the total cap (0217).

## Consequences

A manifest or lock file can have a file link without line numbers. Moving head leaves the original
scan and its evidence on the board.

## Alternatives rejected

Inferring the scanned commit from the current head gives the wrong result after pull or checkout.
