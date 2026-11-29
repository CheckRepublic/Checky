# 0334. A tile of "Changes by module" filters the Insights page

## Status

Accepted. Builds on 0325 and 0326.

## Date

2026-11-29

## Context

The map "Changes by module" was built for the start page, where a click on a tile cut that page to the module.
With 0325 the map moved to Insights, and its link stayed: a click left Insights, opened the briefing as Engineer
and showed the topics of the module far down the page. The tile says "12 changes", and no page answered which
changes these are. The export holds a part of the changes only (0137), so a view cannot list them.

## Decision

- A tile filters the Insights page to its module (search param `module`). The reader stays on the page and keeps
  the role. The tile of the chosen module, and a mark in the header, clear the filter.
- The map stands first on the page, because it is the control of the charts below it.
- Under the map a panel shows the chosen module: its lines of code, the topics of the briefing that name it (each
  a link to the page of the topic), its merged changes of the comparison with their pull requests, and a link to
  the module on Map.
- The charts below show the module in their data: "Files to be careful with" draws the files of the module, the
  widest merges outline its column, and the chart of the areas marks the row of its area.
- The tile of the smaller modules opens their list under the map, and each of them can be chosen.
- `insights.facts` gets the field `by_module`: for every module its newest 30 merged changes of the window, each
  change once, with title, pull request and day. The number of all changes of a module stays `changes` in
  `landed` of `news.facts`, and a test holds the two against each other. The version of the thinker is 1.1.0, so
  the next run writes the field.

## Consequences

- The note of the long comparison of Artemis grows by about 185 KB (590 rows for 3,202 changes).
- The listed changes are no sources of the note. A source is exported with its relations, and the export would
  grow by every listed change.
- A module with more than 30 changes in a comparison shows the newest 30 and says how many there are.
- An export written before the field shows the panel without the list, with a line that says so.

## Alternatives rejected

- A tile opens the module on Map: one line of code, but Map shows the structure of today and not what changed
  in the comparison.
- Keep the link to the briefing: the reader leaves the page, the role changes without a word, and the briefing
  of the CTO has no filter by module.
- Store every change of the window: the note of a long comparison would hold thousands of rows that no reader
  scrolls through.
