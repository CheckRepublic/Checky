# 0313. Discussions get their own file and feeder, and their text never leaves the board

## Status

Accepted. Builds on 0242 and 0280. Refines 0137.

## Date

2026-11-28

## Context

Team harmony (0314) needs the tone of pull request discussions: comments, review texts, inline comments and the
reactions on them. Checky fetched none of this text so far, only logins and counts (0280). The text names people
and can be personal. The board may hold it, because it stays on the machine like the commit bodies (0038), but the
export goes into a Git repository and `checky ask` puts what it finds in front of a model and a reader.

`select_notes` in `export.py` follows every `derived_from` of an exported note and exports the target with its
payload, also when the kind of the target has `export=False`. A kind that is only "not exported on its own" is not
safe for text that must never be exported.

Measured with `gh api graphql` on 2026-11-28, with the query below for the newest merged pull requests by number
(`rateLimit.cost` read on every call):

| Repository | Pull requests per call | Cost (points) | Time | Answer |
|---|---|---|---|---|
| Artemis | 10 | 5 | 1.7 s | 0.3 MB |
| Artemis | 20 | 11 | 3.1 s | 0.7 MB |
| Artemis | 25 | 13 | 3.1 s | 1.0 MB |
| Kafka | 10 | 5 | 1.2 s | 0.03 MB |
| Kafka | 20 | 11 | 2.4 s | 0.06 MB |
| Kafka | 25 | 13 | 1.8 s | 0.08 MB |

`reactionGroups { content reactors { totalCount } }` is accepted on pull requests, comments, reviews and review
comments. The cost is about half a point per pull request whatever the page size. Kafka has about 8,500 merged pull
requests since 2023: about 425 calls and 4,700 points, close to the 5,000 points per hour of GraphQL. Artemis, with
about 5,400, needs about 272 calls and 3,000 points.

## Decision

- `checky fetch` has a seventh endpoint `discussions`, after `reviews`. It reads the merged pull requests of
  `reviews.jsonl` and writes `discussions.jsonl`, one row per pull request, whole file or nothing. Without
  `reviews.jsonl` it is "not available".
- One query asks 20 pull requests by number, each under an alias (`p0: pullRequest(number: $n0)`), with its
  reactions, `comments(first: 50)`, `reviews(first: 50)` and `reviewThreads(first: 50) { comments(first: 20) }`,
  every text with author and reactions. A 502 or 504 is asked again with half the page, down to 5. There is no inner
  paging: a row whose `totalCount` exceeds what came back has `complete: false`. A body is cut to 8,000
  characters in the file; the feeder cuts the cleaned text to 2,000, so a long quote at the start leaves the
  words after it. A review without text is no comment. A `NOT_FOUND` that names one alias is a pull request GitHub
  no longer has: the rest of the answer is used, and the file keeps a placeholder row (`missing: true`) that the
  feeder skips, so it is not asked again on every fetch.
- A row of the old file is kept unless its pull request merged in the 60 days before the newest merge
  (`REVIEW_DAYS`, as for the approvals). The rest is asked, the newest merge first. Whatever ends the walk early (a
  rate limit, a 5xx at the smallest page, a lost connection) writes what was read and keeps the old rows not asked
  again yet; only the rate limit stops the other endpoints, and every such end gives a non-zero exit. The next fetch
  asks what is missing and, as always, the pull requests of the last 60 days again, also those the cut walk had
  just read. `checky watch`
  fetches the discussions together with the reviews, on the review interval.
- A feeder of its own, `feed.discussion` (0242), writes two kinds, both `export=False`:
  - `github.discussion`, one per pull request: counts of comments of people and of bots, participants, positive,
    negative and other reactions, positive and negative emoji, eligible and sampled comments. No login, no text.
  - `github.comment`, only for the sampled comments of people: the comment id, the pull request, the dates and the
    cleaned text (no code, no quoted line, no link, every `@login` as `@someone`). No author, no reaction.
- Reactions live in `github.discussion`, so a new reaction never changes a comment note and never asks the model
  again. The sample of a quarter is the `harmony.tone_sample_per_quarter` eligible comments with the smallest
  SHA-256 of their id, so a new comment leaves the sample of a past quarter as it was. Bots, comments without a word
  and comments on pull requests opened by bots are never sampled.
- `export.py` has `NEVER_EXPORTED = {github.comment, github.discussion, comment.tone}`: no note of these kinds is
  exported, not even as an envelope, whatever relation leads to it, and the note that points to one counts it in
  `omitted_sources` or `omitted_evidence`. The links from a `team.harmony` note to its sources are never followed
  (`NO_SOURCES_EXPORTED`), because they are review records with logins.
- `retrieve.py` lists the three kinds in `EXCLUDED_KINDS`, so `checky ask` finds none of them, also not one
  relation further.

## Consequences

- The first fetch of the discussions of Kafka may stop at the rate limit once and go on in the next hour. Later
  fetches ask the pull requests of the last 60 days only: a few calls.
- A reaction added more than 60 days after the merge is never seen. A comment beyond the first 50 of a pull
  request, or beyond the first 20 of a thread, is not read; the row says so.
- The text of the sampled comments goes to the decision model (0314), without the author's login and without pull
  request number. Only `@login` mentions are replaced: a name, an e-mail address or a login written without `@`
  inside a comment goes to the model as written.
- No view can show a comment. A reader who wants one opens the pull request on GitHub.

## Alternatives rejected

- Paging through the pull requests of the repository as for the reviews: the walk would read every pull request
  again on each fetch, and comments change long after the pull request was created.
- Fields in `reviews.jsonl` and `github.review`: a new reaction would change every review note and run
  `review.depth` and everything after it again.
- Reactions on the comment note: a new reaction would change its id and ask the model again for the same text.
- `export=False` alone for the comment kinds: an exported note that derives from one would carry its text into the
  export.
- 25 pull requests per call: the same points per pull request and an answer of 1 MB on Artemis.
