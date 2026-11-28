# 0112. feed.github and feed.ci: subjects, dates and what a release means

## Status

Accepted

## Date

2026-11-28

## Context

Later thinkers link pull requests, CI runs and releases to commits. The notes need subjects they can look up,
and the CI feeder must not claim more than the API says. A release in the GitHub API is a tag with text. It does not
say that anything was deployed. The Artemis deployments API lists the environment `playwright-e2e-tests`, a test
environment.

## Decision

- Both feeders run in the repo frame at E0 and read only the cache folder. No file, no notes, one log line.
  `fingerprint()` is a hash of the bytes of the cache files (name and bytes, not the modification time).
- `github.pull_request` and `github.issue`: subject `pr` or `issue` with the number as text, plus `person` with the
  author login. A row without an author (deleted user) gets no person subject, because an empty ref fails the gate.
  `valid_from` is `created_at`, `locator` is `{url}` (the row URL, else built from the `github` name of the repo).
  A row without `created_at` is recorded as refused. The payload is the schema fields plus `merge_commit_sha`
  (added to `GithubItem`); the body is cut to 4000 characters again.
- `ci.run`: subject is the commit `head_sha` (the repo when there is none), locator `{commit, url}`. A run without a result keeps the
  empty or `in_progress` conclusion.
- `deploy.event`: subject is the commit, or the repo when the row has no sha. A `deployment` keeps its `environment`.
  A release has `environment: null`. The summary of a release says "was published on <date>; the data does not say
  whether it was deployed". The word production is not used in any summary.
- Rows of one file are sorted before they are emitted; pull requests and issues are deduplicated by number.

## Consequences

- A consumer that wants "went to production" must read `environment` of deployments and decide itself, with its own rule.
- Releases without a commit (the tag list had no entry) have a repo subject and no commit locator; they cannot be linked to a commit.

## Alternatives rejected

- Subject `pr` for CI runs: a run belongs to a commit, a commit can belong to no pull request.
- Treating the newest release as the production state: not backed by the data.
