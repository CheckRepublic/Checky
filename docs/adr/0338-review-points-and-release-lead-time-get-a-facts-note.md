# 0338. Each reviewed pull request as a point without identity, and the time from merge to release, get their own facts note

## Status

Accepted. Builds on 0137, 0281, 0314 and 0326.

## Date

2026-11-29

## Context

Two views of the dashboard want to show how work flows: one point per reviewed pull request (its size against
its review comments, and how long it waited for the merge), and per quarter how long a merged change waited for
the release that holds it.

The dashboard reads only the export. A change and a review record (`change.review`, 0281) are exported only when
another note points to them (0137), so a view sees a small part of them: on Artemis the board has 6,314 changes
and 5,274 review records. A view can neither draw every reviewed pull request nor count lead times from that.

A review record holds the login of the author and of the person who merged. Checky names no person anywhere
(0314). A point that keeps its number, title or time leads back to a pull request and so to a person.

## Decision

- A new thinker `flow.facts` (deterministic, repo frame, stage 4, no model) writes one note of the new kind
  `flow.facts` per repository. It reads `change`, and `change.review` and `deploy.event` when the board has them.
  No existing thinker, kind or model input changes. The kind is exported whole.
- `window_from` and `window_to` are the first and the newest merge of a change on the board. The current quarter
  is the quarter of `window_to`, not a clock of the machine, so the same board gives the same note.
- `reviews` is null when the board has no review record. Otherwise it covers the pull requests of people (not of
  bots) with a review record merged in the twelve calendar months up to the newest of them. A point holds the
  changed lines, the review comments (the inline comments of people, as `review.depth` counts them), whether
  `review.depth` called it thin, and the minutes from opening to merge. It has no number, no title, no author
  and no time. The points are sorted by lines, then comments, so their order says nothing about time either.
- `merge_time` gives the median and the 90th percentile of the minutes and six fixed buckets from "under 1 hour"
  to "over 7 days". A lower limit belongs to its bucket. A pull request without an opening time is a point but
  is in no bucket.
- `release` is null when the board has no release event. A release is a name, and its date is the earliest
  `created_at` of a release event with that name. `link.change` already names for each change the first release
  published at or after its merge (`change.release`); this thinker takes that name and does not match again.
  The lead time of a change is the time from its merge to the date of that release, in days.
  - A change without a release name is unreleased.
  - A change whose release name has no event is left out of the lead time.
  - A change merged before the first release on the board is left out of the lead time too: a release that is
    older than the releases on the board may hold it, and its lead time would be wrong by years on a repository
    whose release list starts later than its history. On Artemis this leaves out 2 of 6,314 changes.
- A row per UTC quarter with a merged change gives the number of changes with a lead time, its median and 90th
  percentile in days, the releases published in the quarter, and `partial` for the quarter of `window_to`.
- The note holds counts, times and booleans. The logins in the records are read to count and never written. Its
  sources are the newest release events, review records and changes, at most 50, and `flow.facts` is in
  `NO_SOURCES_EXPORTED` of `export.py` beside `team.harmony`: the export follows none of these links, so no
  review record and no change comes into the export through this note.

## Consequences

- A view can draw every reviewed pull request of the last year and the lead time per quarter from one note. On
  Artemis the note has 2,003 points and 16 quarters, 112 KB in the export, and the run takes under a second.
- A board without review records (Kafka) or without releases gets a note with that part null, and the view draws
  nothing for it.
- A new review record or release changes the note on the next run. No model is asked, so this costs nothing.
- The lead time trusts the release names of `link.change`, which compares dates and not the commits a tag holds.
  A change merged on a release branch only, or a hotfix release, can count against the next release by date.
