# 0224. The cap of a detector is recorded with its run

## Status

Accepted. Refines 0147.

## Date

2026-11-28

## Context

A detector writes at most `max_candidates_per_detector` findings per snapshot. A view needs that cap: a
detector at its cap may have dropped a finding, so a count is a lower bound (0147) and a finding of the
earlier snapshot is not "gone". The runner recorded one cap per board, at the end of an invocation. Reviews
showed three ways in which that number was wrong for the findings on the board:

- An invocation that ran only a feeder, with another cap in the configuration, replaced the cap of the
  detector runs that had written the findings.
- Keeping the smaller of two caps stayed wrong after the detectors had run again with a larger cap.
- A board of an older version had no cap. The next invocation recorded the configured one for findings that
  an earlier run had written with an unknown cap, and a view then took a capped detector for complete.

## Decision

- The runner records the cap when a run of a thinker that can write findings ends as done or partial, under
  the thinker and the frame of the run (board meta `limits.runs`). No other invocation changes it. A run
  that is skipped because its input is unchanged keeps the entry of the run that wrote its findings.
- The manifest states one cap: the smallest among the runs that wrote the current findings. When one of
  these runs has no entry, the manifest states no cap.
- A view without a stated cap takes no detector for complete: nothing is "gone".

## Consequences

- After a change of the cap in the configuration the detectors run again, because the cap is part of their
  input, and the manifest follows them.
- When an invocation ran only some detectors with a new cap, the manifest states the smaller cap, so a count
  between the two caps shows as a lower bound although it is exact. This errs to the careful side.
- A board of an older version states no cap until its detectors have run again.

## Alternatives rejected

- One cap per board, recorded by the last invocation: wrong in the three ways above.
- A cap per detector in the manifest: exact also for mixed caps, but every view that compares snapshots
  would have to read it per detector and per snapshot. The mixed case arises only from partial invocations.
