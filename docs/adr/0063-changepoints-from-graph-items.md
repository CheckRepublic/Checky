# 0063. How drift.changepoint finds a changepoint

## Status

Accepted

## Date

2026-11-28

## Context

A changepoint is a period in which the module graph changed a lot. adr.retro writes the draft of a decision for it. The steps between snapshots are not all a quarter long: the two commits around a pull request are minutes apart. Drift items also cover growth, hotspots and endpoints.

## Decision

- A step is the pair of two neighbouring snapshots. Include it in the baseline only when both snapshots have a dependency graph and the drift comparison completed (0203). A measured step with no qualifying changes has a score of zero. Other pairs, for example t0..head, are only scored when used as a fallback.
- Only items about the module graph count: `new_usage`, `edge_removed`, `edge_weight`, `edge_targets`, `cycle_added`, `cycle_removed`, `cycle_merged`, `cycle_split`, and `metric_delta` on `repo.modules`, `repo.module_edges`, `repo.cross_module_refs` and `repo.cycle_count`.
- Only items at or above `drift_light_min_magnitude` count. A light step holds no smaller ones, so every step is measured the same way.
- Score = sum of the magnitudes times 90 divided by the days of the step. A step shorter than 90 days is not scaled up.
- With at least `changepoint_min_steps` (4) steps: a step is a changepoint when its score is at least `changepoint_min_factor` (2) times the median of all step scores and it is among the `changepoint_top` (3) highest. A score of zero is never a changepoint.
- With fewer steps: the key pair with the highest score is the one changepoint, when it has such items.
- The note lists the 30 largest items and the five modules with the largest sum of magnitudes. It sits in the repo frame, valid from the end of the window.

## Consequences

- Measured: Artemis has two changepoints (2026-04 to the commit before pull request 13013 with score 2.303, and t0 to 2025-04 with score 1.920, both against a median of 0.345). Its quarterly snapshots start at 2024-10. Kafka has one (2024-07 to 2024-10, score 0.584). Hadoop has none.
- Before the limit to graph items, Hadoop had two changepoints that came from hotspot items and commit counts only.
- The step around pull request 13013 has a score of zero: its one graph item is below the floor.

## Alternatives rejected

- Scale every step to a quarter: a step of two minutes with one changed import would get the highest score.
- Count all drift items: growth and activity would be called restructuring.
- A fixed score as threshold: the three repos differ by a factor of ten.
