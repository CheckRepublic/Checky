# 0312. The module map is a ring of chords

## Status

Accepted. Supersedes 0097 and 0098.

## Date

2026-11-28

## Context

The map drew the module graph in layers with arrows (0097) and hid the weaker edges of a dense graph so
the picture stayed readable (0098). On Artemis at head that showed 132 of 789 edges. 32 of the 34 modules
of each side are in one cycle, so the layers carried no order and nearly every card and arrow was red.
Client and server share no edge and stood in one canvas, which halved the zoom of both.

A ring and a matrix were built next to the graph and compared on Artemis and Hadoop. The product owner on
2026-11-28: remove the graph, keep the ring and make it the map.

## Decision

- The map is a ring per part. The modules stand on a circle, the most used at the top and then clockwise,
  and a larger dot is more code. Every reference is a chord. No layout runs, so the same graph gives the
  same picture at once.
- A chord is a needle: wide at the module that uses, a point at the module that is used, and wider and
  stronger with more references (logarithmic, on one scale for the whole graph). The two directions of a
  pair bend a little differently, so a pair that uses each other reads as a double line and each
  direction can be picked.
- Groups that share no edge are separate graphs and get a ring each, side by side and of the same size
  (client and server of Artemis). Up to four groups are buttons, more are a menu. Groups that share edges
  stand on one ring.
- All edges are drawn from the start. The slider "Min references" starts at the lightest edge.
- Pointing at a module lights its chords and fades the rest: what it uses in the colour of the data
  marks, what uses it in grey. A click keeps the module selected, and a second click lets it go. The
  panel lists what the module uses and what uses it, heaviest first, and a row or a chord opens the edge
  with its sample references. While a module is selected only its chords take the pointer. The focus view
  of a module opens from the panel, not from a click on the ring.
- A dot is filled for a module in a cycle and hollow for one in none. A graph without any cycle fills
  every dot. Red is no longer the colour of a cycle in the map: with nearly every module in one it said
  nothing.
- A first word that at least 80% of the names of a ring share is left out of the names, and names far
  longer than the rest are cut. The ring says which word it left out, and the panel has the full name.
- The ring takes the width of its place and draws its names at 12 px. Below a radius of 110 px the
  picture is scaled instead.
- Search, group, cycles only, the selected module and the selected edge stay in the address as before.

## Consequences

- The map page no longer loads React Flow and ELK. The drift graph and the pipeline still use them.
- Every edge is in the first picture. In a dense ring single chords cannot be told apart until a module
  is pointed at. Before that the ring shows which modules are hubs and how large they are.
- The ring shows no layers. Which module sits below which is read from the order on the ring (most used
  first) and from the two lists of the panel.
- The findings counter on a module is gone from the picture. The count is in the panel and in the table
  below.
- A ring with about 75 modules (Hadoop) is taller than a laptop screen.
- The numbers (four group buttons, 80%, 110 px, six rows per list) are choices made on Artemis and
  Hadoop. They live in `ModuleRing.tsx` and `ModuleMapCanvas.tsx`.

## Alternatives rejected

- Keep the layered graph as a second picture: three pictures of one graph, and the weakest one first.
- A matrix as the map: it reads every edge exactly and shows a clean triangle for a graph without
  cycles, but the product owner chose the ring. The briefing of the Engineer keeps its matrix of the
  largest modules.
- One ring for client and server: two graphs without a shared edge on one circle, and half the radius
  for each.
- Arrowheads or dashes for the direction: several hundred arrowheads at the dots, and dashes break up
  on a curve.
