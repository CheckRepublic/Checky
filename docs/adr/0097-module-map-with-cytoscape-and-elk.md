# 0097. Module map with Cytoscape and a fixed ELK layout

## Status
Superseded by 0307

## Date
2026-11-28

## Context
The map draws the modules of one `code.dependency_graph` note and the references between them. The real graphs have up to 75 modules and 757 module edges. Two runs on the same repo must give the same picture, and a filter must not make the picture jump.

## Decision
The canvas is Cytoscape.js with the layered layout of ELK through `cytoscape-elk`. Both load only on pages that show a map. The server sorts modules by group and name and edges by source and target before it sends them. The layout runs once per graph with fixed options: direction right, random seed 1, a fixed aspect ratio (the plugin would otherwise take it from the window), and the Coffman-Graham layering with a bound per layer, so that many modules that all use one central module do not form one long layer. Nodes cannot be dragged.

Group, minimum weight, cycles only and search only hide or dim elements. They never start a new layout. After a filter that removes modules the view is fitted again, the positions stay.

Module cycles are the strongly connected components of the module graph, computed on the server (Tarjan). Members and the edges inside a component are red.

A click on a module opens its focus view. Pointing at a module shows its neighbours. A module is selected through the search (one hit) or the search param `select`. A click on an edge opens the edge in the side panel.

A table of all modules with fan-in and fan-out sits below the canvas, so the view works without the canvas.

## Consequences
- The same export gives the same picture at every window size.
- The browser loads about 2 MB of script for the map (Cytoscape and the ELK build that `cytoscape-elk` brings).
- ELK reads the options of a nested graph from its parent node. The options are therefore set on the root and on every group node.
- Edges are straight lines of Cytoscape. ELK's own edge routes were tried and rejected: with labels counted into the node size the routes end beside the circles.

## Alternatives rejected
- Layout on the server with `elkjs`: smaller page, but the task names `cytoscape-elk`, and the canvas needs Cytoscape anyway.
- A force layout: not the same picture in two runs.
- A new layout on every filter change: the picture jumps and the reader loses the place.
