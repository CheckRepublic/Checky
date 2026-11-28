# 0220. The text of a pull request after the limit is kept apart

## Status

Accepted. Refines 0110 and 0112.

## Date

2026-11-28

## Context

`checky fetch` cut the text of a pull request to 4,000 characters. In Artemis the text starts with a long
template, and a credit such as "Generated with [Claude Code]" stands after the words of the author. 4,521 of
the 6,585 cached Artemis pull requests were at the limit. Measured on the pull requests merged after the
cutoff of 2025-03-01, with the marker rules of signal.ai_marker: the first 4,000 characters show a marker in
15 Artemis pull requests, the whole text in 37. Kafka: 99 and 100. Hadoop: 122 and 134. The comparison of
changes with and without a visible marker counted the missing ones as unmarked.

## Decision

- The cache and the note keep two fields for a pull request: `body`, the first 4,000 characters as before,
  and `body_rest`, what follows, up to the 65,536 characters GitHub stores.
- Readers of `body` do not change. A reader that needs the whole text joins both. `body_rest` is free text
  like `body`: it vouches for no name in a model text.

- A commit note does the same for a long message: `body` keeps the first 2,000 characters, `body_rest` up to
  20,000 more. Kafka commit 75e66426bf has its only tool credit at character 3,302 of the message.

## Consequences

The cache of a repository must be fetched again to fill the new field. The board of Artemis grows by the
length of these texts. An issue has no `body_rest`.

## Alternatives rejected

A longer `body`: every reader of the start of the text would get the template and the review bot too.
Keeping only the lines that look like a credit: the list of tools would live in two places.
