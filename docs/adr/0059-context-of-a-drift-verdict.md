# 0059. Which context a drift verdict rests on

## Status
Accepted. Refined by 0154 and 0204.

## Date
2026-11-28

## Context
Drift is not bad by itself. `classify.drift` can only say whether a difference was wanted when it knows what the team wanted. That is stated in changes (title and intent of a pull request) and in decisions.

## Decision
- Changes: kind `change`, merged after the first and up to the second snapshot of the pair, with at least one module of the drift item. For a module set change, use the added and removed modules (0204). A change the item names in `payload.changes` always counts and comes first. Then: most shared modules, most files, id. The first 5 are used.
- Decisions: kind `adr`, not superseded or rejected, with a decision text, not dated after the end of the pair (0154, 0204), whose subject holds a module of the item or whose title, context, decision or consequences name one as a whole word. Oldest first, at most 5.
- No change and no decision: the verdict is `goal_unknown`, written without a model call, with empty `basis` and empty `model`.
- Otherwise yes/no questions, one per change and per decision (0154). `basis` lists the contradicted notes for against_goal, else the changes and decisions used. All of them are the sources of the verdict. The thinker passes the drift item and the basis as the evidence pack, and the write gate checks `basis` against it.
- `against_derived_adr` is true when the verdict is `against_goal` and every contradicted note is a decision with origin "derived" (0154).
- Only the largest items by `magnitude` are classified (limit `classify_top_n`).

## Consequences
- A drift item in a module nobody wrote about costs nothing.
- A verdict against a draft decision is marked, so a view can show it as a weaker signal. It never becomes a rule violation.
- A derived decision can be written from the same window as the drift item it is compared with. The model sees date and origin of each decision and has to weigh that.

## Alternatives rejected
- A second question that asks which decision is contradicted: more cost for a detail the views do not need yet.
- Changes of the whole history as context: a goal stated before the first snapshot does not explain a difference after it.
