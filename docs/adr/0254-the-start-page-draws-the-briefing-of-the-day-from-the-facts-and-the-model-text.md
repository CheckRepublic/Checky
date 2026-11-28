# 0254. The start page draws the briefing of the day from the facts and the model text

## Status

Accepted. Extends 0094, 0102 and 0241.

## Date

2026-11-28

## Context

The start page of a repository showed the briefing of one snapshot (0102): the findings to fix first, the same on
every day. Two new kinds hold what happened since a comparison point: `news.facts` (0252) with the measured key
figures and candidates, and `briefing.today` (0253) with the headline, the detail and up to three tiles a model
wrote from them, one note per role (0250) and comparison (0251).

The page has to keep three things apart that the notes keep apart: what was measured, what a model wrote, and
what Checky does not look at. A CTO reads it on a phone. A companion that walks Checky across the page needs to
find the pieces of the page by name. And a run without a model must not leave the page empty.

## Decision

- `/<repo>` reads through `getToday(repo, role, compare)` in `dashboard/src/lib/today.ts`. The comparisons are the
  `news.facts` notes whose frame is a pair that ends at the newest snapshot, in the order `prev`, `d30`, then the
  rest with the newest comparison snapshot first. The search param `since` holds the label of the comparison
  snapshot. The default comparison is the first one that has a briefing for the role, else the first one. It
  stays out of the address, like the default role (0094).
- A `briefing.today` note is shown only when it has this role, this comparison label, the frame of the facts note
  and the id of the facts note in `payload.facts`. Without such a note the page is the earlier briefing (0102).
  So with models off, or after a refused answer, the reader gets the earlier page and no half page. When another
  comparison has a briefing for the role, the comparison switch stands above the earlier page, so the reader can
  go back to it.
- No text that the briefing of the day builds names a snapshot by its label (`prev`, `d30`, `t0`, `head`). Those
  are internal names of the repo file and stay in the address. Text from notes (model text, sentences of the
  facts, titles of changepoints) and the earlier page are shown as they are. A comparison is named by its switch name ("Since Thursday", "30 days", "Feb
  2025", else the day of the earlier commit, "Sunday 28 Jun 2026"). A point in time is named by its day: the
  facts write it in `window.from_day` and `window.to_day` ("Thursday 26 Nov 2026"), the strip writes "13 Nov to
  27 Nov", and the points of the trend tile name their day ("27 Nov 2026"). Facts written before those two
  fields existed get the same words from `from_date` and `to_date`. The months are written as `news_facts.py`
  writes them ("Sep", not "Sept").
- The page has a fixed skeleton. The model fills the headline, the detail and the tiles. Every number in the key
  figures, in the large number of a tile and in the strip is read from the facts note. From top to bottom:
  1. A hero in the blue of the header: the day of the newest commit and the comparison, the switch between the
     comparisons (`Segmented`: "Since Thursday", "30 days", the month of `t0`, else the day of the earlier commit;
     a pointer on an entry shows "Compared with the commit of Thursday 26 Nov 2026"), the headline,
     the detail, one button "Show me" that jumps to the first tile, the line "Compared: … · Not covered: …" from
     `coverage`, and the mark "Written by a model from measured facts" with a link to the note. Checky stands
     next to it with the mood of the note.
  2. The key figures of the facts, over the lower edge of the hero. A share reads "3 of 7". The usual value stands
     next to the number, the last 14 days are a small line, and a figure without a value is dashed and shows its
     hint. Only the state `watch` gets a colour.
  3. The tiles of the note, at most three, all in one anatomy: the name of the type, the title, the number of the
     lead candidate with its usual value, the rows with their tag, one link "Details", the reason, and the mark
     "written by a model" or, for a tile the program built (`measured: true`), "measured". "Details" leads to the
     findings filtered to rule violations, to the drift page of the pair, to the Decisions page, to the findings,
     or to the first pull request or issue on GitHub. A row links to its note only when the export holds the note.
  4. For the CTO the card "To raise with your team": the first draft of the `decision` candidate and one button to
     the draft on the Decisions page. The card changes nothing. The strip below then leaves the decision out.
  5. For the CTO the trend tile: one of four repo measures at every snapshot, with true time on the x axis. The
     search param `trend` holds the measure. The values are read from the `metric.value` notes in `today.ts`.
     Each restructuring is a shaded band with a short label above the plot: "Restructuring" and its months
     ("Restructuring, Feb to Mar 2025"). The full title of the changepoint note shows in a tooltip on hover and on
     keyboard focus, and it is the name of the link to the note. Each label has its own line, so two labels never
     overlap.
  6. The strip under the tiles, in three parts: the news beside the tiles ("More news, not in a tile": candidates
     measured as unusual that got no tile), "Within the usual range" (the other candidates without a tile and the
     standing facts of `known`), and the structure lines of the last 14 days ("The structure from 13 Nov to 27
     Nov"). A grey row "Operations · coming soon" ends it. `besideTiles` in `today.ts` is the one source of the
     first two parts: it takes every candidate of the role that is in no tile, and each later candidate of a type
     that is in a tile, and splits them by the flag `unusual` of the facts. The page reads neither `usual` nor
     `left_out` of the briefing: the facts already hold the flag those two lists are made from.
- The Engineer gets the hero, the key figures, the tiles and the strip from the Engineer note. Directly under the
  tiles stands the module map of the newest snapshot (`ModuleMap`) with the module picker. The card and the trend
  tile are for the CTO, so the strip of the Engineer keeps the decision draft.
- The search param `module` cuts the Engineer page to one module. It must be a module of the newest snapshot or
  one the facts name; any other value is ignored, and so is the param on the CTO page. `cutToModule` in
  `today.ts` keeps an entry when its `modules` hold the module, drops a candidate without an entry left, drops a
  tile when none of its candidates is left, and drops a row whose note belongs only to entries that were cut.
  - Nothing is rewritten and nothing is counted again. The headline, the titles, the other rows, the key figures
    and the large number of a tile stay as they are for the repository. The hero says so next to the chip
    "Filtered to <module>". The cross in the chip clears the filter.
  - A tile lists the entries of the module under its rows, as "Measured in <module>". The strip shows only the
    candidates that still have an entry.
  - The map marks the chosen module. Without one it marks the modules the first tile is about.
  - When no tile is left, the page says that no news of this comparison names the module, and the button of the
    hero leads to the Decisions page, as on a page without tiles.
- Four more pieces draw measured data on the same page. For the CTO: the map of changes next to the card. For the
  Engineer: the matrix "Who uses whom" in the place of the module map (search param `view=matrix`), the file
  chart under it, and with a module chosen "Who depends on <module>" next to the chart.
- The map of changes gives as many modules their own tile as it takes for the tile "N smaller modules" to hold at
  most 15 percent of the lines of code; more modules get one while every tile stays readable, up to 24. That
  tile is drawn last, in the bottom right corner, in about the shape of the map, and every area stays exact. By
  its size a tile shows the name and the count, the name alone, or no text. A name breaks after its first hyphen
  when the tile has room for one more line, because many names share a start ("client-exercise",
  "client-exam"). A tile with news keeps its red frame; the warning mark is added only where it does not cut the
  text. The line under the map names every module on hover or tap, also one without text. A phone gets a higher
  map (560 px), so more of the small modules keep their names.
- The page carries names for the companion: `data-checky-target` is `verdict`, `figures`, the candidate type of a
  tile, `raise`, `landed` (the map of changes), `trend`, `map` (the module map or the matrix) and `usual`. The
  button carries `data-checky-go` with the type of the first tile, or an empty value when the page has no tile
  and the button leads to the Decisions page. The element around Checky carries `data-checky-perch` and
  `data-checky-mood`. The top right corner of a tile holds no link.
- Motion says one thing each and runs once: a card arrives (`briefing-in`), a line was measured over time
  (`briefing-draw`), a tile changed after a new export (`briefing-pulse`). The first two are CSS in
  `globals.css`. One client component (`components/briefing/Motion.tsx`) does the rest: a key figure counts up
  while its card still fades in, and after the stamp of the export changed (0241) a tile whose content differs
  from the same view before gets one pulse. A view is the role, the comparison and the chosen module, so a new
  filter is no change. No library is added.
- All motion is off under `prefers-reduced-motion`. The global rule of `globals.css` only shortens an animation
  and keeps its delay, so a tile would stay hidden for a moment and then appear. A rule at the end of the file
  therefore sets `animation: none` for the three animations, and the client component starts nothing. The page
  is complete from the first frame.
- The layout starts from a phone: one column at 390 px, Checky above the text of the hero, the key figures two in
  a row and a fifth one over the full row. The page never scrolls sideways: the module map and the matrix stay
  inside their own box, and the module picker is narrower on a phone so the switch between map and matrix fits
  next to it. A laptop shows one column per figure and up to three tiles in a row. The chart is HTML laid over a
  stretched line, so its numbers keep their size on a phone.
- The sample export (`scripts/build-sample.mjs`) holds facts for three comparisons and a briefing for both roles
  for two of them, so the third shows the earlier page. Its payloads follow `stage5.py`: the days of the window,
  structure candidates without a value, sentences that name days, and `usual` and `left_out` sorted as
  `briefing_today.py` sorts them. `scripts/today.test.mjs` tests the reader, the words for a comparison and a
  day, the strip and the cut to a module.

## Consequences

- The start page of a role is no longer the same on every day. Between two runs on the same board it is the same
  (0253 keeps the note).
- Two start pages exist as long as a run without a model is possible: this one and the earlier briefing.
- A new candidate type needs a name and a target for "Details" in `components/briefing`, else the tile shows the
  raw type and no link.
- A key figure counts up only when the page code starts while its card still fades in. On a slow first load the
  number is simply there.
- An address with `since` for a comparison without a briefing shows the earlier page with the comparison switch
  above it. The menu entry "Briefing" also leads back to the default comparison.
- Model text and sentences of the facts are shown as written. Facts and briefings written before the facts named
  days can still say "since d30" or "at t0" in their text, until the next run writes them again. The title of a
  changepoint ("between t0 and 2025-04") shows in the tooltip of its band as the note has it, and the earlier
  page keeps the labels of its snapshots.
- On a phone some small modules of the map of changes have no text. A tap shows their numbers.
- With a module chosen, a number on the page can be larger than the list under it: a tile can say "3 new
  findings" for the repository and list the one that names the module.
- A row without a note stays when a module is chosen, also when its text is about another module. Only the note
  ties a row to a module.

## Alternatives rejected

- A view spec written by the model (`docs/views.md`): a view holds no number, and the fixed pieces of the page
  (key figures, the open decision, the strip) must not depend on what a model returns.
- A page that draws the facts alone when the briefing is missing: that is a second layout to design and test, and
  the earlier briefing already answers a run without a model.
- More measures in `repoTrend` (`lib/drift.ts`): the drift page draws every series it returns and would get two
  more charts.
- The comparison in a cookie: an address then no longer says what the reader saw. The role is in the address for
  the same reason (0094).
- A chart drawn as one scaled SVG with its text: on a phone the numbers shrink to half their size.
- A motion library: three short animations and one effect do not need one.
- Numbers counted again for the chosen module: the facts keep at most eight entries of a candidate, so the number
  of entries left is not the number of the module.
- A row matched to a module by the words in its text: a module name is often a common word ("core", "exam"), so
  the match would be wrong in both directions.
- A second briefing written by the model for each module: one more model call per module, role and comparison.
- The strip read from `usual` and `left_out` of the briefing: two sources for one split, which can disagree with
  the facts. The flag `unusual` of the facts decides it alone.
- The tile of the smaller modules placed by its size like any other tile: on Artemis it held 46 modules, was the
  largest tile and came first, so the map showed the rest more than the modules.
- The full title of a restructuring as its label above the trend: two long titles collide and are cut at once.
