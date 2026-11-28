# 0056. Limits of the model thinkers are repo limits and part of the fingerprint

## Status
Accepted. Refined by 0151 and 0266.

## Date
2026-11-28

## Context
Model calls cost money. How many items a model thinker handles, and in which snapshots, must be visible and changeable per repo.

## Decision
- The snapshot thinkers (`triage.finding`, `judge.finding`, `topic.cluster`) work only in the snapshots named in the limit `model_snapshots`, default `["head"]`. In other snapshots the run ends without output.
- Item counts come from `ctx.repo.limit`: `triage_top_n` (40), `judge_top_n` (10), `classify_top_n` (40), `adr_max_changepoints` (4).
- Fixed in code, because nobody needs to tune them yet: 8 code spans and 5 drift verdicts per judgment, 60 lines per span, 5 changes and 5 decisions per drift item, 20 drift items and 8 changes per decision draft, 30 pairs of decisions, 6 topics. Lists in a prompt are cut to 20 entries, texts to 2000 characters.
- Each thinker returns its limits from `fingerprint`, so a changed limit causes a new run. The keep rule (0055) makes that run cheap.
- Token budgets per run: 300000 for `judge.finding`, 200000 for `triage.finding`, `classify.drift`, `adr.retro` and `relate.adr`, 100000 for `topic.cluster`.
- A finding with `analysis_status` "not_analysed" is skipped by `triage.finding` and `judge.finding`. It only says that a source is missing.

## Consequences
- The first snapshot gets no model text by default. The drift thinkers cover the time between the snapshots.
- When a budget ends a run early, the notes written so far stay. The run is partial: the next invocation runs the thinker again, and the keep rule makes it go on where it stopped (0151).

## Alternatives rejected
- Model text for every snapshot by default: doubles the cost for a view few readers open.
