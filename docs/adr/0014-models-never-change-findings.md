# 0014. Models never change the set or the order of findings

## Status
Accepted

## Date
2026-11-28

## Context
Two runs on the same repository must give the same top findings. The decision model Jev is not deterministic. The challenge rewards facts first and a model only on top of them.

## Decision
- The ranking is a deterministic step that runs before any model (see 0024).
- Models write notes that stand next to the findings: triage, judgment, drift verdict, topics. They never add, remove or reorder findings.
- The briefing takes its order from the ranked findings.
- A model result that fails the write gate is refused. The finding stays with its facts.

## Consequences
- Switching models off, to fake or to live changes the text next to a finding, not the finding list.
- Two runs on two empty boards give the same top findings in the same order. The build plan requires a double-run test for this.

## Alternatives rejected
Letting a model reorder or filter the ranked list.
