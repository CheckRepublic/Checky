# 0232. A budget per provider and day

## Status

Accepted. Extends 0050 and 0152.

## Date

2026-11-28

## Context

The budget per provider is a total over the whole usage log (0050). A command that runs for weeks needs a
limit that renews, or one bad day uses up the total.

## Decision

- `CHECKY_BUDGET_ANTHROPIC_PER_DAY_USD` and `CHECKY_BUDGET_TYPESAFE_PER_DAY_USD` set a budget per provider
  and UTC day. A provider without the variable has no limit per day.
- Before a request the usage log adds the cost of the lines of the current UTC day and every open
  reservation. A request whose worst case would cross the budget of the day is refused with `BudgetExceeded`.
- The total budget and its stop at 90% stay as they are. Both limits apply.
- `checky usage` shows what is spent today when a budget per day is set.

## Consequences

- A run that the budget stops is partial or skipped (0151). The first round of the next day runs it again.
- The budget per day has no 90% margin: the worst case of each request is reserved first, so it cannot be
  crossed.
- A line of the log without a timestamp counts for the total only.

## Alternatives rejected

- A budget per round: a short interval would multiply it.
- Resetting the usage log each day: the log is the only memory of what was spent.
