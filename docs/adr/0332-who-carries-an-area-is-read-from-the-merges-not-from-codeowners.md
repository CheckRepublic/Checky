# 0332. Who carries an area is read from the merges, not from CODEOWNERS

## Status

Accepted. Changes the label and the second figure of the chart of 0326.

## Date

2026-11-29

## Context

The chart "Who carries the busiest areas" had a label at the right of every row, "one person" or "team", and a
figure "CODEOWNERS names that top author". Both came from the CODEOWNERS file. A reader takes "one person" as
"one person does the work here", which the file does not say: it names who is responsible, and it seldom
changes. The question of the chart is whether one person contributes to an area all the time or several do.

## Decision

- The label says who carries the area in the recent months, from the merges: the merges of the area's top
  author of those months over all merges of the area in those months. From 60% on it reads "one person", from
  40% "mostly one person", below "several people". The share stands next to it. The steps are the ones of the
  cell colours.
- A month in which another person was on top counts with nothing for the top author, so the share is a lower
  bound.
- The second figure counts the areas where one person makes 60% or more of the merges.
- The dashboard computes this from the cells of the `insights.facts` note. The note does not change, so no run
  is needed. Its fields about CODEOWNERS stay in the note and are not shown.
- No person is named, as before (0314).
