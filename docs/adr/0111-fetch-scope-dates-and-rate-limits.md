# 0111. Fetch walks newest first, filters on the creation date and stops at a rate limit

## Status

Accepted

## Date

2026-11-28

## Context

The newest Artemis item has the number 14,840 (pull requests and issues share the numbers). We want the history since
`history_since` (default 2023-01-01), not everything. The API has a `since` parameter on the issues endpoint, but it
filters on the last update, not on the creation date. A repo can have issues switched off (Kafka and Hadoop report
`has_issues: false`), and the rate limit is small without a login.

## Decision

- Pull requests come from `/pulls`, not from the issues endpoint. `/pulls` gives `merged_at` and `merge_commit_sha`
  in the same call. `merge_commit_sha` is kept only for a merged pull request: the API also fills it for an open one (seen on the open Artemis pull request 14838, where `merged_at` is null), so it is not a merge.
- Issues come from `/issues` with the items that have a `pull_request` key left out. When the repo says
  `has_issues: false` the endpoint is not called and an empty `issues.jsonl` is written.
- Every list is read with `sort=created&direction=desc` and the walk stops at the first item that is older than
  `--since` (default `history_since`, compared with `created_at`). The result is sorted by number (runs: date, then id)
  before it is written. The API `since` parameter is never sent.
- The same item can come twice when a new item shifts the pages. Items are deduplicated by their API `id`.
- Runs: branch is the `default_branch` of the repository answer, at most 1000. A run without a result gets its
  status as conclusion (`in_progress`), because `CiRun.conclusion` must be a string. Deployments: at most 300.
  Releases: drafts are left out; the date is `published_at` (the API `created_at` of a release is the date of the commit);
  the commit comes from the tag list, never from `target_commitish`, which is usually a branch name. The raw value is kept as `target`.
- Rate limit: a 429, a 403 with `x-ratelimit-remaining: 0` or a rate limit message, or the last allowed request ends the
  command with exit code 1 and a message with the reset time. It does not wait and does not retry. The endpoint that was
  running and the later ones are not written, so the old files stay as they were. Partial files are never written,
  because a cache of "the newest 3000 of 6500" would look complete.
- Another error on one endpoint (404, 403, 410 count as "not available", the rest as "failed") is printed, the file
  stays as it was, and the next endpoint runs. Exit code is 1 only for "failed" and for a rate limit.

## Consequences

- A full fetch of Artemis (all five endpoints, since 2023-01-01) took 236 seconds with `gh api`.
- A repo with little history is read in full, at one request per 100 items.
- Item numbers of Jira-based projects (Kafka, Hadoop) appear only in titles. That is a matter for `link.change`.

## Alternatives rejected

- Issues endpoint for everything: no `merge_commit_sha`, and for the repos with `has_issues: false` it listed only pull requests (the newest 30 items of Kafka and of Hadoop were all pull requests).
- Waiting for the reset: a hackathon run must not hang for an hour.
- Writing partial files on a rate limit: see above.
