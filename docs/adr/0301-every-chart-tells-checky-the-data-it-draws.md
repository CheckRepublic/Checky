# 0301. Every chart tells Checky the data it draws

## Status

Accepted. Extends 0287.

## Date

2026-11-28

## Context

Checky reads a box by its visible text (0287). A chart has little text: axis ticks, a few labels, and
the line or the bars he cannot read. So a drop on "Merged changes" said the number of the card but
nothing about its curve, and a question about a chart reached the agent with ticks instead of data.

## Decision

- Every chart root carries `data-checky-data`: a short summary of the data it draws, computed on the
  server (or in the component) from the same data the chart gets. No DOM scraping, no model.
- `src/lib/chartSummary.ts` holds the pure helpers: `seriesSummary` for a line or a spark, `topList` for
  the largest bars, tiles or cells, `joinClauses` for the length. Fixed en-US number format, so server
  and browser write the same text.
- A summary is clauses joined by "; ", at most 200 characters, no ". " inside and no em dash. The first
  clause is the most notable fact: the peak of a line with its day ("highest 8 on 17 Nov"), the largest
  bars, the busiest modules, the finding with the highest score. The mean is called "average", never
  "usual": the usual value is a measured value the card already shows.
- `describeBox` reads the summaries of the charts inside a box that the reader sees, once each (a chart
  drawn for two widths counts once). The line of the box gets the first clause of its first chart after
  its own fact ('This is "Merged changes": 6, usual 5 a day; highest 8 on 17 Nov.'), only when both fit
  in 200 characters. A box with no fact of its own is told by its chart. The name in front of the clause
  is left out when the sentence says it already. The context for the agent lists the summaries right
  after the title, as "Chart: ...", so the 600 characters keep them.
- Each key figure card of the briefing is a box of its own (`data-checky-box`, its label as title), so a
  drop on "Merged changes" is about that figure and its line. The tour, `findBoxes` and `matchBox` take
  outer boxes only, so they still see the row of figures as one box.

Charts with a summary: the sparks of the key figures and of "Within the usual range", the trend tile,
"Where the changes landed", the verdict table, the module map, "Who uses whom", "Which files to be careful
with", the score chart of the findings, the hotspot chart of a finding, the shifts, "Was it planned?",
the lines over time and the ribbon of the drift page, the quarter charts of the bonus page, the history
and the rule bars of the decisions page, and the answer views (line and bar chart, time line, mini graph,
diff graph, briefing sparkline, score factors).

## Consequences

- Checky can name a peak, a top module or a worst row in his one sentence without a model and without
  waiting, and the agent gets the data of a chart with a question about its box.
- A new chart needs one attribute and one call of a helper. A chart without it is read by its text, as
  before.
- The runs page shows its numbers as text next to small share bars, so those bars carry no summary.

## Alternatives rejected

- Read the SVG in the browser: paths and pixel positions are not values, and a chart drawn with divs or
  on a canvas has none.
- The aria label as the summary: it is written for a screen reader (first and last value), names no peak,
  and some charts have none.
