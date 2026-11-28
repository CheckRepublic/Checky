# 0280. Reviews come from the GraphQL API into a file and a feeder of their own

## Status

Accepted. Refines 0110, 0111 and 0242.

## Date

2026-11-28

## Context

How a change was reviewed can be measured for every pull request, with or without an AI marker. The REST list
`GET /pulls` holds no reviews, no merger and no line counts. One call per pull request for the pull request and
one for its reviews would be about 22,000 requests for the 11,000 pull requests Kafka has had since 2023, against
a limit of 5000 per hour. The GraphQL API gives all of it in one query per page. It needs a login.

Measured with `gh api graphql` on 2026-11-28, with the query below (`rateLimit { cost remaining }` read on every
page):

- A page of 100 merged pull requests cost 2 points and took 7 to 10 s on Kafka and 10 to 13 s on Artemis, where one
  page failed: GitHub stops a query that runs too long. A page of 50 cost 1 point and took 3.4 to 6.7 s.
- Merged pull requests since 2023-01-01: Kafka 8504, Artemis 5423, Hadoop 2235. With pages of 50 that is 171, 109
  and 45 points, 325 for all three, of the 5000 points per hour GraphQL has. That budget is apart from the 5000
  REST requests per hour, so the other endpoints are not affected.
- Wall time at about 5 s a page: Kafka about 15 minutes, Artemis about 9, Hadoop about 4.
- Bots review a lot: on the newest 100 Artemis pull requests a review bot wrote 117 reviews. More than 50
  reviews on one pull request occurred once in 400.

## Decision

- `checky fetch` has a sixth endpoint `reviews`, also in the default of `--what`. It writes `reviews.jsonl`, one row
  per merged pull request created on or after `--since`, sorted by number, keys sorted, whole file or nothing.
- One query per page: `pullRequests(states: MERGED, orderBy: CREATED_AT DESC, first: 50)` with author, merger,
  additions, deletions, changed files, `comments.totalCount`, `reviewThreads.totalCount`,
  `latestOpinionatedReviews(first: 20)` and `reviews(last: 50)` with the inline comment count of each. The walk
  ends at the first pull request older than `--since`, as in 0111.
- Approvals and change requests are the latest approving or requesting review of each person
  (`latestOpinionatedReviews`). Inline review comments are the sum over the reviews of people other than the
  author. Bots are no reviewers: their inline comments are kept apart in `bot_review_comments`. When a pull request
  has more than 50 reviews, `reviews_complete` is false and the comments count the latest 50. That count is a
  lower bound, so `review.depth` never calls such a pull request thinly reviewed.
- `Transport` has a method `graphql(query, variables)`. `GhTransport` sends the body on standard input to
  `gh api -i graphql --input -`. `HttpTransport` posts it to `/graphql` and, without `GITHUB_TOKEN`, sends nothing
  and raises `LoginNeeded`. That counts as "not available" like 403, 404 and 410: the file stays, the exit code
  is 0. A 401 that GitHub sends for a rejected token stays a failure.
- A GraphQL answer with `errors` is an error: `NOT_FOUND` counts as 404, `FORBIDDEN` as 403, `RATE_LIMITED` as the
  rate limit, the rest as failed. A page whose `rateLimit.remaining` is below its cost is the last one: the walk
  stops at the next page with the reset time, as 0111 does for REST. A 502 or 504 is asked again with half the
  page, down to 12.
- A feeder `feed.pull_review` of its own reads `reviews.jsonl` into notes of the kind `github.review`, with a
  fingerprint over that file only (0242).
- `checky watch` fetches the reviews on an interval of their own, `--review-interval`, one day by default. The
  hourly fetch of `--github-interval` leaves them out.

## Consequences

- A board gets review data for every merged pull request in the cache, marker or not. Without a login the
  endpoint says "not available" and every review view stays empty, as for a repo without the cache.
- `feed.github`, `GithubItem` and the `change` kind are unchanged. Their notes feed `classify.drift`, `adr.retro`,
  `judge.finding` and `signal.ai_marker`, which call a model, so a new field there would run those again on every
  board.
- Review data in the watcher is at most a day old. An hourly walk would cost few points but about half of each
  hour in wall time for the three repositories, and the rounds of the watcher run one after the other.
- Open and closed unmerged pull requests are not in the file. Their reviews still change, and no view reads them.

## Alternatives rejected

- Two REST calls per pull request: over the hourly limit on Kafka alone.
- Pages of 100: the same points per pull request, but close to the time limit of GitHub, and one page failed.
- Fields in `pulls.jsonl` and `feed.github`: the model thinkers above would run again everywhere.
- The reviews in the hourly fetch of the watcher: see the consequences.
- Counting bot reviews as review: an automatic comment is no sign that a person read the change.
