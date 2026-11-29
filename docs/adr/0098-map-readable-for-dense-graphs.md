# 0098. Map stays readable for dense graphs

## Status
Superseded by 0312

## Date
2026-11-28

## Context
Artemis has 67 modules and 757 module edges at head, and almost every module is part of one of two large cycles. Hadoop has 75 modules in seven groups, and 65% of its module edges run between groups. Drawn in full, both are a ball of lines with names too small to read.

## Decision
- **Edge budget.** A map draws at most two edges per module at the start, and at least 60. When the graph has more, the slider starts at the smallest weight that fits the budget, and a note above the canvas says so. The task asked for this above about 150 modules. The rule follows the number of edges instead, because 67 modules with 757 edges already need it. Edges below the start weight take no part in the layout and appear when the slider goes down.
- **Group boxes.** A group gets a box when there are at most six groups and at most 10% of the edges run between groups. Otherwise the groups are a filter and a column of the table only. With many crossing edges the boxes stretched the Hadoop layout so far that no name was readable when the whole graph was in view.
- **Names by zoom.** A long name wraps after `-`, `.`, `_` or `/`. Below a zoom of 0.6 only the 14 largest modules and the active ones (marked, selected, found, neighbours of the pointed module) show their name, in a size that stays readable. Closer in, every module shows its name.

## Consequences
- The first picture of a large repo shows its strongest dependencies and the names of its largest modules.
- A reader who wants every edge moves the slider to the left. The counts next to the controls say how many edges are shown.
- The numbers (two per module, 60, six groups, 10%, 14 names) are choices made on the three real graphs. They live in `mapData.ts` and `ModuleMapCanvas.tsx`.

## Alternatives rejected
- Always draw all edges: unreadable for Artemis.
- A start weight only above 150 modules: none of the three repos has that many modules, and two of them need it.
- Always draw group boxes: unreadable for Hadoop and Kafka.
