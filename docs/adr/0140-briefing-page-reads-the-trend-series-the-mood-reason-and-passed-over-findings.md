# 0140. Briefing page reads the trend series, the mood reason and passed-over findings

## Status
Accepted. Refines 0102.

## Date
2026-11-28

## Context
The briefing page was built against sample data. On the real exports of Artemis, Kafka and Hadoop three parts of the payload of `briefing.persona` did not reach the reader. `trend` is one object per metric with `series`, `against`, `before`, `after`, `relative_to`, `change` and `verdict`. The page looked for `direction`, so the column "Reading" said "not set", and it showed the plain difference where the thinker had divided by the size of the repository. `mood_reason` was not shown, so the reader saw an alarmed Checky without the rule behind it. The resolution statistics of the manifest were printed as raw fields, 25 example lines per snapshot.

A change to the thinker is on its way: a limit of findings per detector in `fix_first`. The field that carries the left-out counts did not exist when this was written.

## Decision
- The trend table has one row per metric: a readable name, the value at every snapshot as a small line with a dot per key snapshot, the two values that are compared, `change` as a percentage with "per file" or "per module" when `relative_to` is set, and `verdict` as the reading (worse, better, steady). The header names the snapshot of `against`. At the first key snapshot only the line and the current value are shown.
- `mood_reason` stands next to Checky.
- A line under the cards says how many findings per detector the briefing left out: "and 12 more hotspots". Each count links to the findings of that detector. The page reads `payload.passed_over` as `{detector: count}`. This shape is an assumption. Without the field the line is absent.
- The newcomer map marks the modules that the `ModuleMap` block of `payload.view` lists.
- The card of a repository on the start page of the dashboard shows the first entry of `fix_first` and the mood.
- The resolution statistics are a table with one row per key snapshot. The examples of unresolved references stay on the page of the graph note.

## Consequences
- The page answers "is it getting better or worse" with the verdict of the thinker and with the whole history, not only with two numbers.
- When the backend names the field for left-out findings differently, one line in `Briefing.tsx` changes.
- The older list forms of `trend` (`metrics`, `items`) are still read, because the sample export uses them.

## Alternatives rejected
- Compute the verdict on the page from the two values: the band for "steady" and the division by the size are settings of the thinker.
- A chart panel per metric: three small lines in the table say the same in less room.
