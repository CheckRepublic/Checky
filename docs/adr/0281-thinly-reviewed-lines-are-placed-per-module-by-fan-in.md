# 0281. Thinly reviewed lines are placed per module by fan-in

## Status

Accepted. Builds on 0280.

## Date

2026-11-28

## Context

The harm of code nobody read depends less on who typed it than on where it lands. A change of five lines needs no
discussion, a change of 2000 lines with one approval and no comment does, and more so in code that much else
depends on. The rule for "thinly reviewed" must be written once, and a missing review record must not read as
"unreviewed": lone commits have none, and neither has a pull request that is not in the cache.

## Decision

- A deterministic thinker `review.depth` writes one `change.review` note per change that came from a pull request
  with a row in `reviews.jsonl`: approvals, change requests, inline review comments, comments per 100 changed lines,
  minutes from opening to merging, self-merge (author login equals merger login), changed lines, the title of the
  change, and the lines added to production files per module and per file. The title lets a view name the pull
  request without the `change` note, which is not exported on its own. A lone commit and a pull request without a row get no note.
- Changed lines are additions plus deletions as GitHub reports them. When a row has none, the commit numstat on
  the `git.commit` notes stands in (`lines_source: "git"`). The lines per module always come from the numstat.
- The opening time comes from the review row and, when that has none, from the `github.pull_request` note.
- The rule, in `review_depth.thinly_reviewed` and nowhere else: at least `review_thin_min_lines` (50) changed lines,
  at most `review_thin_max_approvals` (1) approvals and at most `review_thin_max_comments_per_100` (0.25) inline
  review comments per 100 changed lines. All three are in `config/ranking.yaml` and in the fingerprint.
- A pull request opened by a bot is never thin and is left out of every rate.
- A pull request whose review list was cut off (`reviews_complete` false) is never thin: its comment count is a
  lower bound.
- `detector.review` (detector `thin_review`, category `change_risk`, severity 0.5) works per module at every key
  snapshot. It sums the lines added to the production files of a module by thinly reviewed pull requests merged in
  the `review_thin_window_days` (365) before the snapshot. It fires when the module is at or above
  `review_thin_reach_percentile` (0.8) of the module fan-in, the sum is at least `review_thin_min_module_lines`
  (500) and it is at least the share `review_thin_min_share` (0.5) of the lines added there by pull requests with a
  review record.
- The subject starts with the module, so `rank.score` reads reach (`module.fan_in`) and activity
  (`module.churn_12m`) as for every module finding. The ranking formula is unchanged.
- Locations are the first lines of the three files that took the most of these lines. The evidence is the
  `change.review` notes of the 20 largest of these pull requests, and the fan-in note. Each review note derives
  from its change, its `github.review` note and its `github.pull_request` note, so the trace ends at the pull
  requests.

## Consequences

- The title is short and shaped like those of the other detectors: "exam took 1,840 lines through 23 thinly
  reviewed pull requests". The summary adds the window and states the measured numbers: the share, how many had no
  approval or were merged by their author, the review comments, the place of the module by fan-in, and the rule
  itself.
- The candidate also carries `impact` and `action`, written by the detector from its measures with no model: what
  the module carries (how many of the other modules depend on it) and a next step (read the largest of these pull
  requests after the fact, naming the first, or require one approval more than the rule allows for changes to the
  module). A model judgment, when there is one, stays separate.
- The window ends at the snapshot, so the earlier snapshot of the before/after page has its own count. The finding
  of the mockup counted from the cutoff instead; a window that starts at the cutoff would give every snapshot
  before it nothing to count, and the count at `t0` against `head` in the report would then say nothing.
- A file finding would fire on dozens of files of one busy module. Per module there is a handful.
- The example repository overrides three thresholds, because its changes are a tenth of real ones and its eight
  modules share their fan-in.

## Alternatives rejected

- A note with an explicit "no review record" state for lone commits: thousands of notes that say nothing, and the
  report counts the coverage from the change notes it already reads.
- Reach per file (`file.reach`): `rank.score` reads the module tables for a module finding, and nearly every module
  holds one file that much else reaches (0044).
- Self-merge as a part of the rule: on Kafka 30 and on Artemis 43 of the newest 100 merged pull requests were
  merged by their author, usually after an approval. It is reported, not judged.
