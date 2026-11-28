# 0044. Where the ranking factors come from

## Status

Accepted. Refined by 0189.

## Date

2026-11-28

## Context

score = severity x reach x activity x confidence. The concept defines reach and activity on
files. Some findings are about modules, and candidates come from several detectors, also from
other build stages. `rank.score` reads only candidates and metric notes.

## Decision

- The first subject of a candidate says what it is about. A file finding takes the highest
  percentile of `file.reach` and of `file.churn_12m` over its files. A module finding takes the
  highest percentile of `module.fan_in` and of `module.churn_12m` over its modules. The payload
  names the tables used (`basis`).
- A large file cycle uses all members for scoring. A rule violation uses the module tables
  for its named modules, with the rule left as the first subject.
- Confidence is read from `measures.file_edges` and `measures.heuristic_file_edges` when the
  detector gives them. Otherwise it is counted on the file edges behind the `graph_selectors`
  ("moduleA->moduleB" or "fileA->fileB"), from the graph note of the snapshot. A finding without
  edges has confidence 1.
- A factor that cannot be computed gets `missing_value` and is named in `missing`. Reach and
  activity have the floor `min_factor`.
- Order: score, then the fields of `tie_break`, then the note id. A candidate with
  `analysis_status` not_analysed has score 0 and comes last.
- When a key pair with drift items ends here, `new_since` only marks an absent key if the
  writer completed successfully and wrote candidates at the earlier snapshot, and the earlier
  count for this detector was below the cap. A missing-input marker gives no coverage for its
  finding type or rule.
- The fingerprint includes the ranking configuration, the graph note ID, and the earlier
  finding keys, eligible writers, detector counts, cap and missing-input groups.
- A ranked note stores its place. The views count the ranked notes to display the total, so new
  candidates below an existing finding preserve that finding's rank note ID.

## Consequences

- A module cycle through the most used module has reach 1. A hotspot gets its reach from the file.
- Hotspots have activity close to 1 by their definition. In a repo without rule violations and
  module cycles the first ranks are hotspots, ordered by reach.
- A scanner finding about the repo has no reach and no activity: both are 0.5, with a hint.

## Alternatives rejected

- File tables for module findings (the highest reach of any file of the module): nearly every
  module has one file with a high reach, so all modules would get about 1.
- Detector names in the ranking to decide file or module: a new detector would need a change in
  `rank.score`.
