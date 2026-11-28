# 0282. The bonus report compares thinly reviewed changes and shows review per quarter

## Status

Accepted. Refines 0157 and 0221.

## Date

2026-11-28

## Context

The AI part of the before/after page compares changes with and without a visible marker. Markers give a lower
bound on use (0156), so the unmarked group is mixed. Review depth (0281) is known for every change with a review
record, marker or not, and shows how the way of working changed over time.

## Decision

- `cohort.ai` reads `change.review` as an optional input.
- `cohorts` gets two more groups after the cutoff, `thin_review` and `reviewed`, with the same measures as the
  marker groups (n, dates, median files per change, share multi-module, share hotspot, 14-day rework share and its
  eligible base). Their base is the changes after the cutoff with a review record that a person opened: `share` is
  of that base, which each of the two groups states as `base`. Rework still counts a later touch by any change.
- A block `review` holds `rule` (the three thresholds), `coverage` (changes after the cutoff, those from a pull
  request, those with a record, bots, the base and the share with a record) and `quarters`.
- `quarters`: one entry per calendar quarter from `history_since` to the later snapshot, with the changes and
  those with a record, and for the pull requests of people with a record: merged pull requests, changed lines,
  review comments, review comments per 100 changed lines, median minutes from opening to merging, and the shares
  thinly reviewed, merged by their author and without approval. A quarter that the window cuts is `partial`.
- Caveats: this is observed review activity, not its cause or quality; inline comments are not the only form of
  review; the rule; the coverage of the records; changed lines include tests and generated files; bots left out;
  a partial last quarter.
- `detector.review` is in the table of detectors (0221), so the periods count `thin_review` findings per snapshot.

## Consequences

- The page can show a cohort that needs no marker next to its counterpart, and a trend per quarter.
- Every change in the two review groups has a review note, which only a merged pull request gets, so the page
  calls them merged pull requests. It opens the panel with the two 14-day rework shares as an observed
  difference, and does not compare them when either group has fewer than 100 pull requests with 14 days of
  follow-up.
- Without any `change.review` note (no login, an old cache, an old export) the report has the same keys, text and
  caveats as before. A dashboard of an older version ignores the new keys.

## Alternatives rejected

- The share of all changes after the cutoff as the base: lone commits and pull requests outside the cache would
  count as not thin, so a gap in the cache would look like good review.
- A separate report kind: the page already reads `cohort.report`, and the periods and the marker groups are the
  frame of the comparison.
- Quarters from the cutoff only: the trend needs the time before it.
