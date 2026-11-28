# 0106. Charts are server-rendered SVG in one hue

## Status
Accepted

## Date
2026-11-28

## Context
The generic Chart block draws one number per note as a line or as bars. The design tokens give colour one meaning in the whole app: who wrote a note. Blue is deterministic, amber is LLM, green and red say better and worse. No set of tokens is free for series colours, and a check of the token hues as a categorical palette failed (the grey has no chroma, blue and violet are too close in dark mode).

## Decision
Charts are drawn on the server: lines as hand-written SVG, bars as HTML rows. There is no chart library and no script in the browser. All marks use the blue of deterministic notes, because a chart shows measurements.

The field `color` of a spec splits the notes into series. Each series gets its own small chart on shared axes, labelled with its name, instead of its own hue. At most 12 series are drawn. Bars are horizontal, so long labels stay readable, and each bar links to its note. Every chart has a fold-out table with its data and a link per note. A hover shows the value through the SVG title of an enlarged hit area.

## Consequences
- Two runs give the same picture, also without JavaScript.
- Series are told apart by position and label, so the chart reads the same for colour-blind readers and in both themes.
- A spec that expects several lines in one plot gets small multiples. Lines cannot be compared by overlap.
- There is no crosshair and no zoom.

## Alternatives rejected
- A chart library (Recharts, Observable Plot): client code and a bundle for two chart forms.
- Series colours of their own in the chart stylesheet: breaks the rule that colour means authorship.
- Reusing amber, green and red for series: a reader would take a series for model output or for a regression.
