# 0151. A model run that is not complete is partial, and it runs again

## Status
Accepted. Refines 0009, 0015, 0056, 0123 and 0130.

## Date
2026-11-28

## Context
A review found two faults in how the runner treats a model thinker that could not finish. First: a run that stopped at a budget, or that had refused answers, was recorded as `done`. The next `checky run` found a completed run for the same input set and asked nothing, so the missing answers never came (0056 named this as a consequence). Second: a service error (`ModelUnavailable`) at item N recorded the run as `skipped` and submitted nothing, so the paid answers of the items 1 to N-1 were lost.

## Decision
- A run has one more status: `partial`. Its output is current like that of a `done` run: views, the export, `ctx.inputs` and `carry_relations` treat both the same. But `find_done_run` does not match it, so its input set does not count as processed.
- The runner records a run of a model thinker (`llm`, `decision_model`) as `partial` when `ModelUnavailable` or `BudgetExceeded` ended it after it emitted or kept something, or when its `rejected` list is not empty after the gate. A deterministic thinker with refused notes stays `done`: the same input gives the same refusals.
- When `ModelUnavailable` or `BudgetExceeded` ends a run, the runner submits what the thinker emitted and kept up to that point. A run that was stopped before it emitted or kept anything is `skipped`, also for `BudgetExceeded`. What an earlier run wrote stays current then.
- One rule for all model thinkers (docs/thinkers.md): they catch `ModelRefused` per item and never catch the other two. They emit a note together with its relations before the next model call, so what was emitted is complete at every call. Keep reusable answers before the first call (0201).
- The next invocation runs a partial run again with the same run id. One invocation tries a run id once, as before. The earlier attempt keeps its row (`<id>~<seq>`) with its tokens and cost, and now also its relations and notes: `start_run` moves them to the renamed row instead of deleting the relations. So the output of the partial attempt stays current while the retry runs, and the keep rule (0055, 0131) finds it.
- A thinker that can write a part of its output without a model writes that part first. In mode `off` the run is then `partial` with that part, and the reason is in `error`.

## Consequences
- A refused answer is asked again at every invocation until it is accepted or the input changes. This costs one request, or two with the retry of the thinker, per refused item and invocation.
- A thinker that works item by item needs the keep rule. Without it a partial run pays for every item again.
- After a budget stop, the next invocation goes on where the run stopped.
- The runs page shows a partial run as a run to check, because its status is not `done`.
- The layout of the board file did not change, so the schema version stays 4. A board written before this change has no partial runs.
- A run that stops early shows only what it emitted and kept up to that point. So a model thinker keeps every earlier output that is still valid before its first model call, for all its items, and only then asks (docs/thinkers.md, "Keep first, then ask"). The runner does not carry earlier notes over by itself: it cannot know which of them still hold for the inputs of this run.

## Alternatives rejected
- Catch `ModelUnavailable` in every thinker and stop the loop there: the same code in seven thinkers, and a new thinker can forget it.
- Keep `done` and add a flag "incomplete" to the run: every reader of `status = 'done'` that decides whether to run again would need the flag too.
- A new run id per attempt: the run id is the hash of the input set (0009), and the rename of earlier attempts exists already (0130).
- Record a budget stop without output as an empty partial run: it would replace the earlier output with nothing.
