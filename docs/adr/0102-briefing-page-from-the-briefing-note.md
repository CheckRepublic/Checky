# 0102. Briefing page from the briefing note

## Status
Accepted

## Date
2026-11-28

## Context
The start page of a repo answers the question of one persona. The `briefing` note of that persona and the newest snapshot carries headline, mood, `fix_first`, `module_lights`, `trend` and a view spec. The shape of `trend` is not fixed by the schema, and a repo may have no briefing at all.

## Decision
`/[repo]` shows the briefing when a briefing note exists for the persona of the search param `persona` and the newest snapshot. Otherwise it shows the overview of the shell. With a briefing, the facts of the overview follow below it under "Board".

The page opens with the headline, then Checky with `payload.mood` pointing at the first entry of `fix_first`, then at most ten cards. A card shows the rank, why the finding ranks there (the four factors), what was measured, what the model says, and the buttons "Show in graph" and "Show code". After that, per persona:
- cto: trend and the lights per module.
- developer: a module picker (search param `module`). With a module, the cards are the ranked findings of that module in rank order, and a panel lists `drift.item` notes of the type `new_usage` that name the module.
- newcomer: the module map before the cards, and the cards drawn as warnings.
- architect: the rule violations of the snapshot and the links to Decisions and Drift before the cards.

`trend` is read as a list under `metrics`, `items`, `dimensions` or `rows`, or as one object per name, each with `before`, `after`, optional `delta`, `direction` (worse, better, neutral), `label` and `notes` (the two metric notes). Without rows the page computes the same table from the `metric.value` notes of scope `repo` of the two newest snapshots and says so. Any other shape is shown as plain fields.

`payload.view` is not used on this page. Another part of the dashboard renders view specs.

## Consequences
- The start page is the same between two runs, because every number comes from notes.
- A thinker can change the shape of `trend` within the forms above without a change here.
- The lights are drawn as the note states them. The page does not check them against the findings.

## Alternatives rejected
- Compute fix first on the page from the ranked findings: the order per persona is the job of the briefing thinker.
- Hide the overview once a briefing exists: snapshots, levels and cost would have no place.
