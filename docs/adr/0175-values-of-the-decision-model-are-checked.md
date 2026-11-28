# 0175. The values of a decision-model answer are checked, and a triage note has ranges

## Status
Accepted. Refines 0058.

## Date
2026-11-28

## Context
The gateway checked only that a Jev answer has a number for each question. A review showed that a probability of 1.1, a confidence of 1.2 and a score of 5 on a scale with five levels (0 to 4) were accepted. `triage.finding` then wrote "severity 6 of 5".

## Decision
- `checky.llm.gateway.check_answers` is the one check for answers to typed questions: a `noul` and a `confidence` are finite numbers from 0 to 1, a `choice` is one of the options, a `score` is a finite number from 0 to the number of levels of its criteria minus 1.
- The live gateway refuses any other answer with `ModelRefused`. The answer was billed, so the exception carries its cost.
- `triage.finding` runs the same check on the answer it gets, because a gateway of another mode does not. An answer that fails is recorded with `ctx.reject`, and no note is written. Version 1.1.0.
- The schema of `finding.triage` states the ranges: `plausible` and `severity_confidence` from 0 to 1, `severity_score` from 1 to 5. The write gate refuses a note outside them.

## Consequences
- A refused triage answer makes the run partial (0151), so the finding is asked again at the next invocation.
- The check knows the scale only when the criteria of a `score` question are a list. Without a list it checks that the score is not negative.

## Alternatives rejected
- Clamp a value into its range: the answer is wrong, and a clamped value would look like a measurement.
- Check only in the thinker: `classify.drift` and `relate.adr` ask the same service and would need the same code.
