# 0255. The fetch reads once whether a merged pull request was approved

## Status

Accepted. Extends 0110.

## Date

2026-11-28

## Context

The briefing of the day shows the figure "Merged without an approval". The list of pull requests that
`checky fetch` reads (0110) does not say whether a review approved a pull request. The reviews are a
request of their own per pull request: `repos/{repo}/pulls/{n}/reviews`. The fetch runs every hour
(0239) and reads the whole list again each time. In the cache of 2026-11-28 the 60 days before the newest
merge hold 591 merged pull requests for Artemis, 544 for Kafka and 127 for Hadoop.

## Decision

- A row of `pulls.jsonl` gets the field `approved`. It is `true` when a review with the state `APPROVED`
  was submitted at or before `merged_at`, and `false` when no such review exists. An approval after the
  merge does not count: it did not let the change in.
- The reviews are read for the pull requests merged in the 60 days before the newest `merged_at` of the
  list, the newest merge first. Open, closed and older pull requests have `approved: null`, which means
  "not read", not "not approved".
- Before the fetch the old `pulls.jsonl` is read. A merged row that has `true` or `false` there keeps its
  answer, with no request, also when it is older than 60 days by now. So the first fetch asks once per
  merged pull request of the 60 days, and an hourly fetch asks only for the newly merged ones.
- A rate limit during the reviews does not lose the list: the file is written with the answers that came,
  the rest stays `null`, the command stops and returns 1 as for a rate limit of any endpoint. The next
  fetch asks for the rest.
- The requests are REST and GET, through the transport that is there. `feed.github` passes the field on
  (`GithubItem.approved`), and its version goes to 1.2.0.

## Consequences

- The first fetch of a repository is slower by one request per merged pull request of the last 60 days.
- An answer is never read again. That is right for a merged pull request: a later review cannot be at or
  before the merge.
- `approved: false` says only that GitHub has no approving review before the merge. A project that
  approves in another place shows every merge as not approved.
- A request for reviews that fails for another reason than the rate limit counts as a failed endpoint, as
  before: `pulls.jsonl` is not changed and the next fetch asks again.
- A reader that wants a share needs the merged pull requests with a value that is not `null` as the base.

## Alternatives rejected

- GraphQL, which can answer for many pull requests in one request (not tried here): it needs POST, so a
  second method on both transports and on the test transport. With the reuse, REST asks only for the newly
  merged pull requests after the first fetch.
- Reviews for every merged pull request since `history_since`: thousands of requests per repository for
  a figure that looks at the last days and weeks.
- Asking again every hour without the reuse: up to about 600 requests per hour for one repository, for
  answers that cannot change.
- Keeping the reviews or the names of the reviewers in the cache: the figure needs only a yes or a no.
