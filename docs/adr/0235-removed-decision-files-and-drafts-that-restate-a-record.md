# 0235. feed.docs reads decision files the team removed, and relate.adr can say that a draft restates a record

## Status
Accepted. Refines 0113 and 0121. Refined by 0269: up to 1,000 pairs, and same_decision between two drafts.

## Date
2026-11-28

## Context
Decisions were read at the head snapshot only, so a record the team removed never appeared. `relate.adr` paired decisions by shared module or title word and took the first 30 pairs by date. A draft and a written record of the same choice had no link.

## Decision
- `feed.docs` walks the snapshots from the newest to the oldest. A decision file that the newer snapshots do not hold is read at the last snapshot that holds it, with `removed_after`, the label of that snapshot. A decision that was accepted becomes "superseded", a proposed or rejected one keeps its status. A file with the same name in another folder, or one that Git reports as renamed between the two snapshots, counts as moved, not as removed.
- `relate.adr` also pairs two decisions that share a cited source, and a draft with a written decision dated within 45 days. Pairs that share more come first, then the limit of 30 cuts.
- For a draft next to a written decision the question has the choice `same_decision`. It is written as `relates_to` with the selector "same decision", so no new relation type is needed.

## Consequences
- A removed decision is not in force: `classify.drift` and `detector.rules` skip superseded decisions.
- Only snapshots are read. A file added and removed between two snapshots is not seen.
- None of the three analysed repositories has decision records, so this shows only on other repositories.

## Alternatives rejected
- Walk every commit that touched a decision folder: exact, and a second way to read history next to the snapshots.
- A relation type "same_as": the gate, the export and the dashboard would each need it for one case.
