# 0142. Long lists fold on the finding page and in the trace

## Status
Accepted. Refines 0095 and 0101.

## Date
2026-11-28

## Context
The finding page is the click path from a statement to the lines of code. With real data some parts grew far beyond a screen. The module cycle of Artemis names 100 edges and is linked to 32 metric notes. A rule violation has ten excerpts in five files, and a live run may give thirty. A file cycle carries `thinnest_links`, a list of records that was printed as JSON text. The trace of a briefing drew 133 cards, and its page was 1.2 MB.

## Decision
- Code: the excerpts keep the order in which the detector lists its places and are grouped by file. Six excerpts are open, at most three per file. The rest is folded per file and per group of files. When something is folded, a box at the top lists every file with every line range as a permalink, so no place is hidden.
- Evidence on E0 that is no excerpt (what a scanner reported) is listed under the code with its path and a link.
- Measurement: eight metric notes are open. A measured value that is a record or a list of records is drawn as a table with the details of the detector. Details with a list of more than eight entries start folded.
- Graph: twelve named edges are open. The small graph prefers the modules of the first named edges when more than twelve modules are involved.
- Trace: a level shows its first eight notes as cards and the rest as one line per note with kind and summary. The limits of the walk (24 per note, 300 in total) stay.
- The page of a `code.dependency_graph` note shows the 15 largest modules and the 15 heaviest edges as tables, with links into the map, in place of the two full lists.
- Folding uses `details` and `summary`, so it works without a script and a link to a folded target opens it.

## Consequences
- The heaviest finding page is 415 KB, the heaviest note page 570 KB. All pages measured stay below one megabyte.
- Every excerpt and every note of the trace is still on the page. Only the tail of a list needs one click.

## Alternatives rejected
- Lower the limits of the walk: a trace could then stop before E0.
- Load folded parts on demand through an API route: more code and a second state, for a page that is small enough folded.
