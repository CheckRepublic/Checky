# 0272. The balance against the time before the cutoff is a ledger of counted rows

## Status

Accepted. Builds on 0139, 0155 and 0252.

## Date

2026-11-28

## Context

The challenge asks one question: is the project better than before? The board holds the parts of an answer in
many places. `rule.check` has the true count of rule violations per snapshot (0155). Hotspots without a test
and duplicates exist only as findings, at most `max_candidates_per_detector` per detector and snapshot.
`module.in_cycle` marks every module of a cycle. `change` notes carry the files of every merged change. A model
could weigh all of this into a sentence, but then the headline of the page would be model text that no rule
can check.

The repositories grow between t0 and head. A count that stays flat on twice the code is an improvement, and a
raw count would call it unchanged.

## Decision

- A new deterministic pair thinker `verdict.balance` (stage 5, E3) writes one note of the new kind
  `verdict.balance`. Only the key pair that spans the cutoff and ends at the newest snapshot gets it. When
  several do, the one whose earlier snapshot is the latest. Every other pair has a fingerprint of `False`.
- The note has five rows in a fixed order, each with the good direction "lower":
  rule violations (sum of `rule.check.violations` over the rules checked at both snapshots), hotspots without a
  test (count of `untested_hotspot` findings), duplicated lines (sum of `measures.lines` of the `duplicates`
  findings), all three per 1,000 lines of code of the same snapshot; modules inside a cycle as a share of
  `repo.modules`; and the median files per merged change, before the cutoff against from the cutoff on.
  The median is a figure of a period, so it is not divided by lines. With fewer than `verdict.min_changes`
  (20) merged changes in either period the row is `not_measured`: a median of a handful of changes swings with
  one large change. `not_comparable` stays reserved for capped counts.
- The value of a row is rounded to 6 decimals and then compared. Its relative change within
  `verdict.same_band` (`config/ranking.yaml`, 0.02) is `same`. Zero at both ends is `same`, from zero to more
  is `worse`, else `better` or `worse` by the direction.
- A count of findings at the cap (or with no recorded cap) is a lower bound, `at_least: true`. The status
  stands only when that side is the worse one, because a lower bound on the larger value cannot change the
  direction. Otherwise, and when both sides are cut, the row is `not_comparable` with a reason.
- A row whose source one snapshot lacks is `not_measured` with one plain sentence, and the log names it
  (0139): no rules, a detector run that did not finish, a finding that says "not analysed", no line count,
  no module graph, too few merged changes in one period. The row stays in the payload so the page can say what was
  not measured.
- A worse row carries at most 5 `drift.verdict` notes of the pair whose drift item belongs to the measure,
  largest item first: `cycle_added`, `cycle_merged` and `metric_delta` on `repo.cycle_count` for the cycle
  row, `hotspot_emerging` for the hotspot row. The other rows have no drift item type. These verdicts are the
  decision model's (`classify.drift`): `intended` means the model read in a change that the difference was
  wanted, not that the team recorded a decision. `worse_with_decision` is the number of worse rows with at
  least one verdict `intended`; the field keeps its name.
- The headline `verdict` is a fixed function of the counts: `better`, `worse`, `mixed`, `unchanged`, or
  `not_measured` when no row could be compared. The summary sentence counts rows too. Every count, status
  and the headline are deterministic; no model takes part in them.
- The sources are the repo metrics, then one note of each row in turn until there are 50. A row's notes are
  its attached verdicts first, then its rule checks, its findings of both snapshots alternately, the
  `module.in_cycle` notes of the modules in a cycle, or its changes of both periods alternately. So the export keeps every
  link, and every measured row keeps a trace even when one row has hundreds of notes behind it.

## Consequences

- Hotspots are a percentile within the repository
  (`hotspot_percentile`), so their number grows with the number of files by construction: per 1,000 lines the
  row mostly shows how many of the top files lack a test, not an absolute amount of risk.
- On a large repository the finding counts often sit at the cap. Such a row is a lower bound, and it is
  `not_comparable` whenever the cut side reads better.
- "Lines merged with one review or none" is not a row. The board knows `approved` only for pull requests of
  the last 60 days (0255), so there is no value before the cutoff.
- A worse row explains itself only through the drift items that got a verdict: the top 40 per pair. With
  `--llm off` every verdict is `goal_unknown`, so `worse_with_decision` is 0.
- A repository without rules, as Hadoop, has a rule row `not_measured`. The headline still counts the others.

## Alternatives rejected

- A model writes the headline: it could not be checked against the counts, and the page leads with it.
- Raw counts: growth would hide every improvement.
- Rule violations from findings: the cap cuts them (0155).
- Leave out a row that cannot be measured: the page could not say what it did not measure.
- One band per row: one band is enough for five rows, and a second number per row would be a second thing to
  tune.
