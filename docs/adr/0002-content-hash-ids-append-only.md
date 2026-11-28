# 0002. Note ids are content hashes, the board is append only

## Status
Accepted

## Date
2026-11-28

## Context
A run can be repeated on the same input. It must not create duplicates. A correction must not hide what was said before.

## Decision
- The id is `n_` plus 16 hex characters of a SHA-256 over canonical JSON (sorted keys, no spaces).
- The hash covers kind, subject, valid_from, valid_to, payload, locator, finding key and the attachment hash.
- Summary, level, status, run, frame and recorded_at are not part of the hash.
- Notes are inserted with `INSERT OR IGNORE`. A note is never updated or deleted.
- A correction is a new note with a `supersedes` relation.

## Consequences
- The same input gives the same ids. A repeated note is ignored, and the run still lists it as its output.
- Two runs on two empty boards give the same ids for the same input.
- Only the `runs` rows change after the start, when a run finishes.

## Alternatives rejected
None named in the build plan.
