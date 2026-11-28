# 0147. A count at the cap of a detector is shown as a lower bound

## Status

Accepted. Refines 0125. Refined by 0155 and 0185.

## Date

2026-11-28

## Context

The decisions page counted rule violations over all snapshots together: 44 for Artemis, where the newest snapshot has one. Counted per snapshot the numbers are 40, 2, 1 and 1. The 40 at t0 is not a count: a detector writes at most `max_candidates_per_detector` findings per snapshot (default 40, `detector.rules` per rule), the strongest first. The export does not state the limit or how many findings were dropped. The same holds for the findings per detector in the cohort report.

The cohort report of the real pipeline also has other field names than the sample the bonus page was built on (`median_files_per_change`, `share_multi_module`, `metrics`, `per_1000_files`, `findings_by_detector`; groups with `share_hotspot` and `rework_share`), so most of the page said "no data".

## Decision

- Rule violations are counted per key snapshot from the rule.check notes, and without them from the ranking (0185). The page shows the counts as bars with one sentence above them ("fell from 40 or more at t0 to 1 at head"), each count links to the findings of that snapshot, and the sum of the imports behind the findings stands next to it.
- The dashboard knows the default cap (`CANDIDATE_CAP` in `lib/decisions.ts`). A count at the cap without a rule.check note reads "at least 40", and the page says why. No change and no rate per 1000 files is computed from such a count.
- A decision card lists the violations of the newest snapshot only.
- The bonus page reads the fields of `cohort.ai`. Every number of a group states the size of the group next to it ("54%, 53 of 99 changes"). Structure and findings are labelled with the snapshot they were measured at. A field the page does not know still shows under its name (0125).
- When a repository has several cohort reports, the page shows the one of the pair that spans the cutoff.

## Consequences

- Artemis: "40 or more" at t0 with at least 172 imports, then 2, 1 and 1. The fall is real, its size is a lower bound.
- A repository that sets another cap in its configuration is read with the wrong number until the export states the cap.
- Hadoop shows "40 or more" for four detectors at both snapshots, so their change cannot be read from the report.

## Alternatives rejected

- Showing 40 as it is: it reads as an exact count and understates t0.
- Reading the cap from the run log: the dashboard reads only the export.
