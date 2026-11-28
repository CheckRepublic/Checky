# 0099. Graph details stay on the server

## Status
Accepted

## Date
2026-11-28

## Context
The attachment of a dependency graph has up to 62,000 file-level edges and several megabytes. The note itself carries up to five sample references per module edge, which is about 0.7 MB for Artemis at head. The browser must not get either.

## Decision
- The map page sends the modules (name, group, size, fan-in, fan-out, cycle, findings) and the edges as triples of two indexes and a weight.
- The samples of one edge come from `GET /api/<repo>/edge?src=&dst=&snapshot=` when the edge is opened. The answer holds the weight, the weight of the back edge, up to five samples and their GitHub links.
- The focus view of a module reads the attachment on the server in one pass, sums the references per pair of files and renders the 30 heaviest pairs in and out. The parsed attachment stays in the file cache of `board.ts`.
- The small graph on a finding page is drawn on the server as SVG from the same module graph.

## Consequences
- The Artemis map page is about 200 kB of HTML, the focus view about 300 kB.
- An edge click costs one small request.
- The route `/api` sits next to `/[repo]`. A repo named `api` would not be reachable.

## Alternatives rejected
- Send the samples of all edges with the page: about 0.7 MB more for Artemis.
- A server function instead of a route: it would work, but reading data is what a GET route is for.
- Selection of an edge as a search param that the server renders: the map would not work inside another page, for example the briefing.
