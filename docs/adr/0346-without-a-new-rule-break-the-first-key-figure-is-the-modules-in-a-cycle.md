# 0346. Without a new rule break the first key figure is the modules in a cycle

## Status

Accepted. Refines 0252.

## Date

2026-11-29

## Context

The first of the five key figures of a briefing is the count of new rule breaks (record 0252). Artemis checks its
rules in its own build, so a break does not reach the default branch, and the figure says 0 on nearly every day
and for every span. Over the span since February 2025 it says 0 as well, because it compares two snapshots:
200 imports broke the rules then, none does now, so no break of today is new. A card that always says 0 tells
the reader nothing.

## Decision

- While at least one rule break is new, the first key figure stays `rule_breaks`, as before.
- Otherwise the first key figure is `modules_in_cycle`: the modules in a dependency cycle at the newer snapshot,
  of all modules. Its hint is the same count at the earlier snapshot ("65 of 67 modules on 27 Nov 2026"). Its
  state is `watch` with more modules in a cycle than at the earlier snapshot, `better` with fewer and `same`
  with as many. Its series is the line `modules_in_cycle` of the facts, one point per day.
- A snapshot without the two metrics (`repo.cycle_count`, `repo.modules`) keeps `rule_breaks`.
- The candidates of the rule breaks, the summary of the note and the rule checks do not change.

## Consequences

- The first card of a repo without written rules is no longer a dashed card that says "No written rules found".
- A new rule break still takes the first card, and its candidate still stands under "What is wrong".
- The number of rules checked is no longer on the start page while no break is new. The decisions page lists
  the rules and their checks.
- The series of this figure holds a level per snapshot of the last days, not a count per day as the other
  figures do.

## Alternatives rejected

- New dependencies between modules as the first figure: 0 on a quiet day, the same problem.
- The rule breaks as "200 to 0" for a long span: right for one span, and still 0 for a day and for a month.
- Always the modules in a cycle: a new rule break is the strongest news of a day and would lose its card.
