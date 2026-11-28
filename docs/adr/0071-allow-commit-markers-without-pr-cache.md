# 0071. Allow commit markers without a PR cache

## Status

Accepted. Refined by 0130 and 0156.

## Date

2026-11-28

## Context

Git messages are available from a clone. Pull request bodies and author types require a PR cache.

## Decision

Make `github.pull_request` optional for `signal.ai_marker`. Prefer a matching trailer over other commit text, and matching PR text over the bot author. Use `other` for markers without a dedicated tool value and require a recognised AI tool login for an author-only marker.

## Consequences

A clone can supply commit markers on its own. Importing a PR cache can add PR markers later.

The marker notes are the output of the current run from the current commits and pull requests (0130). The thinker does not look at markers of earlier runs. When a pull request is fetched again with another text, author or merge date, its marker is written again from that state, and the earlier marker is not current any more. A pull request that lost its marker text has no current marker.

## Alternatives rejected

A required PR cache would block commit markers for repositories that already have the Git data.
