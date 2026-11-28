# 0085. answer.agent declares the end kinds of the catalogue as optional inputs

## Status
Accepted

## Date
2026-11-28

## Context
The catalogue says `answer.agent` reads a question and finds its notes through search. The runner orders thinkers only by the kinds they read and write, ties by id. With `question` as the only input the agent ran directly after the feeders, before any finding existed. Its answers showed nothing and were never rebuilt.

## Decision
- This is a deviation from the catalogue row, in the manifest only.
- `question` stays the one required input.
- The agent also declares as optional: `briefing`, `topic`, `cohort.report`, `finding.ranked`, `judgment`, `drift.item`, `drift.verdict`, `drift.changepoint`, `adr`, `rule`.
- It does not read these inputs. It still finds its notes through `retrieve.find` and names its sources itself.

## Consequences
- In a full run the agent comes after the thinkers that write these kinds, so after everything they depend on.
- A change in one of these kinds starts the agent. Fresh answers are kept, stale ones are rebuilt.
- The runner loads the notes of these kinds for every run of the agent. They are small kinds. `metric.value` and `code.span` are left out on purpose.
- If no thinker declares `question` in `produces`, the catalogue check fails. The configuration feeder has to declare it (see 0017).

## Alternatives rejected
- Ordering by build stage: the runner has no such rule, and adding one is a change of the core.
- Running the agent only from `checky ask`: saved questions would not be answered by `checky run`.
