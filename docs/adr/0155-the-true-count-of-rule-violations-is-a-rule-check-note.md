# 0155. The true count of rule violations is a rule.check note

## Status

Accepted. Refines 0061 and 0147.

## Date

2026-11-28

## Context

detector.rules writes at most `max_candidates_per_detector` findings per rule and snapshot (40 by
default). Artemis at t0 has 201 violating imports in 60 module pairs, and the board showed 40 findings.
The task asked for one `metric.value` note "rule.violations" per rule and snapshot. `uv run checky catalog`
refuses that: detector.rules reads `adr`, adr.retro writes `adr` from changepoints, changepoints come from
drift items, and drift.diff reads `metric.value`. A metric written by detector.rules closes the cycle
metric.value, drift.item, drift.changepoint, adr, metric.value. The fallback the task named, a field in the
payload of the first finding of a rule, cannot state a count of zero and has no place when the cap is 0.

## Decision

- detector.rules writes one note of the new kind `rule.check` (E2, state, stage 3) per checked rule and
  snapshot, also when nothing breaks the rule. Payload: `rule_id`, `violations` (violating imports),
  `module_pairs`, `findings_written`, `commit`. Subject: the rule, then the repo.
- A rule that is not checked (no binding decision behind it) gets no rule.check note.
- A decision with status "rejected" stands behind no rule, like a superseded one.
- A finding of the rule has the source module as its first subject, so rank.score takes reach and activity
  from the module tables. Its measures `file_edges` and `heuristic_file_edges` count the violating imports
  only, so the confidence of the ranking is the share of them the resolver found through an import.

## Consequences

The decisions page reads the true numbers (0185). The name differs from the requested metric
"rule.violations", and MetricValue in stage2.py is unchanged. A view that wants the counts queries
`rule.check`. Rule violations now rank by the modules they connect, so at the head of the example
repository a rule violation ranks above the module cycle of the same two modules (severity 1.0 against 0.9).

## Alternatives rejected

`metric.value` "rule.violations": a cycle in the catalogue. A field on the first finding: no count of zero.
A second thinker that counts: it would read `adr` too and close the same cycle.
