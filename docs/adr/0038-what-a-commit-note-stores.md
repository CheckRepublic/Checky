# 0038. What a commit note stores

## Status

Accepted

## Date

2026-11-28

## Context

Commit notes feed the history, ownership and marker thinkers. They contain personal data of
the authors.

## Decision

- One note per non-merge commit reachable from the default ref since `history_since`.
- The author name is stored. The e-mail is stored only as the first 16 characters of the SHA-256
  of its lower-cased form (`author_key`).
- Subject, body (first 2,000 characters) and trailers are stored as written, because later
  thinkers look for markers such as co-author lines in them.
- Trailers are the last paragraph when every line of it has the form `Key: value`, plus every
  line `...-by: value` anywhere in the body. Squash merges put co-authors in the middle.
- The pull request number comes from `(#123)` at the end of the subject. The note then has a
  second subject of type `pr`.
- At most 300 changed files are listed, sorted by path. `n_files` holds the real number.
- `valid_from` is the author date. The locator holds the commit and, when `github` is set, the
  commit URL.

## Consequences

- A trailer can contain the e-mail of a co-author, as the commit states it.
- Commits of merged branches are included when the repo merges with merge commits.

## Alternatives rejected

- Removing e-mail addresses from bodies and trailers: breaks marker checks that match on them.
- First-parent history only: loses the single commits of a merged branch.
