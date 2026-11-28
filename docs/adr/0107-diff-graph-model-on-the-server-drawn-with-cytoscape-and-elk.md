# 0107. Diff graph: model on the server, drawn with Cytoscape and ELK

## Status
Accepted

## Date
2026-11-28

## Context
The drift view shows the module graph of the later snapshot with what changed since the earlier one. A real export has a few hundred modules and a file-level graph attachment of several megabytes. Drift is not bad by itself, so the picture must not paint a new edge red.

## Decision
`lib/drift.ts` builds the model on the server from `payload.modules` and `payload.module_edges` of the two `code.dependency_graph` notes and from the `drift.item` notes of the pair. The attachment is never read. An edge is new or removed when the two graphs say so; `new_usage`, `edge_removed` and `edge_weight` items mark edges too, which also works when one graph is missing from the export. Each edge and each cycle module carries the ids of its drift items, with title, direction, magnitude, verdict and changes.

The browser draws the model with Cytoscape.js and the ELK layered layout (`cytoscape-elk`, loaded only on pages with the graph). ELK also routes the edges at right angles. Elements are sorted by id, the seed is fixed and nodes cannot be dragged, so the same data gives the same picture. The wheel scrolls the page; zoom is three buttons.

Colour and line style: unchanged edges are thin and light, new edges violet and solid, removed edges dotted with a hollow arrow, changed weights blue. Red is kept for a new cycle (underlay on its edges, border on its modules), green for a module that left a cycle. Above 60 modules the graph shows only modules that a change touches, with a link to show all; above 260 modules or 1600 edges it always does.

## Consequences
- The page sends some kilobytes of model, not the graph attachment.
- Selecting an edge shows its drift item, and the item links to its note and its verdict.
- A list of the changed edges next to the graph selects the same edges, for keyboards and for a failed canvas.
- The layout runs in the browser and takes time on large graphs. The focus on changes keeps it small.
- The canvas reads the colours from the CSS variables and restyles when the colour scheme changes.

## Alternatives rejected
- Green for new and red for removed edges: says a new edge is good and a removed one bad.
- Layout on the server with elkjs and a preset layout in the browser: a second ELK install on the server side for no visible gain at this size.
- Diff from drift items alone: an export without drift items would show an empty graph although both graphs are there.
