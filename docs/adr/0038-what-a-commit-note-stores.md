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
  thinkers look for markers such as co-author lines in them. What follows the first 2,000 characters
  is kept in `body_rest`, up to 20,000 more (0220).
- Trailers are the last paragraph when every line of it has the form `Key: value`, plus every
  line `...-by: value` anywhere in the body. Squash merges put co-authors in the middle.
- The pull request number comes from the last `(#123)` of the subject that has no double quote
  after it. Hadoop subjects go on after the number: `... (#9002). Contributed by X.` A quoted
  revert, `Revert "... (#123)"`, names the pull request of another commit and gives no number.
  The note then has a second subject of type `pr`.
- At most 300 changed files are listed, sorted by path. `n_files` holds the real number.
- `valid_from` is the author date. The locator holds the commit and, when `github` is set, the
  commit URL.

### Moved files

The log is read with `--no-renames`. A moved file counts as a deleted file at the old path and an
added file at the new path, each with all its lines. So the line counts (`added`, `deleted`) and
`n_files` of a commit that moves files are inflated. Commit counts per file are not inflated: the
commit counts once for each path. The stage 2 metrics `churn_12m` and `hotspot` count commits.

The reason: with rename detection git prints a move as `{old => new}` inside the path. This is
display text, and it cannot be parsed safely, because a path can contain the same characters.

## Consequences

- A trailer can contain the e-mail of a co-author, as the commit states it.
- Commits of merged branches are included when the repo merges with merge commits.

## Alternatives rejected

- Removing e-mail addresses from bodies and trailers: breaks marker checks that match on them.
- First-parent history only: loses the single commits of a merged branch.
- Reading the log with rename detection: see "Moved files". Without any flag the result would
  also depend on the `diff.renames` setting of the user.
