# 0146. The diff graph draws the largest changed edges

## Status

Accepted. Refines 0107.

## Date

2026-11-28

## Context

Between t0 and head 850 module edges of Artemis changed. Most of them belong to the 37 modules that exist only at head or the 16 that exist only at t0. The diff graph of 0107 drew all of them: no module name could be read. For pre-13013..post-13013 no edge was new or removed, so the graph fell back to all 676 unchanged edges and did not show the one edge the pair is about. That edge kept its weight and got another import behind it, which only an `edge_targets` item says.

## Decision

- A fourth edge status, "retargeted": the edge stayed, with other imports behind it. It comes from the `edge_targets` item, is drawn dashed in the blue of a changed weight and labelled with the imports added and removed.
- Every changed edge has a size: the references of a new or removed edge, the difference of a changed weight, the imports added and removed of a retargeted edge. The focused graph draws the 28 largest changed edges and their modules, and says how many there are in all. The list next to the graph has the same order.
- With 12 changed edges or fewer, the unchanged edges between the drawn modules are drawn too, as context.
- The focused graph is the default above 30 modules (before: 60). "Show all modules" stays as a link while the whole graph has at most 260 modules and 1600 edges.
- A pair without any changed edge shows one sentence instead of a graph of unchanged edges.
- The side panel of an edge shows the drift item with its verdict, its linked changes (0145) and its first code places.

## Consequences

- Artemis t0..head: 25 modules and 28 edges are drawn, labels are readable at the default zoom. Kafka draws 28 of 59, Hadoop all 28.
- pre-13013..post-13013 draws exercise and text with the one dashed edge. A click shows the item, the verdict and pull request 13013.
- The graph is no overview of all changes any more. The tables below it are.
- "Show all modules" on Artemis lays out 83 modules and 958 edges in about six seconds in the browser.

## Alternatives rejected

- A higher limit (60): tried, the labels were unreadable at the zoom that fits the canvas.
- Leaving out the edges of modules that exist at one snapshot only: the graph would hide what the two dependency graphs say.
