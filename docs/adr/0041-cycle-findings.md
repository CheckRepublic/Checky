# 0041. One finding per cycle, with a stable key and its thinnest links

## Status

Accepted

## Date

2026-11-28

## Context

A cycle is a strongly connected component. Artemis at head has two module cycles of 32 and 33
modules, and its largest file cycle has 1,051 files. The catalogue asks for the edge with the fewest references as
the candidate to cut. A module edge has a weight. A file edge has none: the graph keeps one edge
per pair of files.

## Decision

- Each component with more than one node is one finding, never one finding per edge.
- A module cycle names the module edge with the lowest weight (ties: by name) and shows up to
  five of its import lines. Its key is the sorted list of its modules.
- A file cycle of up to five files is named by its files, and its key is the sorted list of the
  paths. Its locations are its edges. An unmapped cycle still has a file-based title and locations.
- A larger file cycle gets the key `<modules>|<size class>`, with the classes 6-20, 21-100,
  101-500 and over-500. So the key stays the same when one file joins. A second cycle with the
  same modules and class gets `#2`.
- For a larger file cycle the edges are grouped into links: from one module to another, or inside
  a module from one folder to another, or inside one folder. The five links with the fewest
  references are named, links between modules first, each with one import line.
- The display lists at most 30 files of a large cycle: the ends of the thinnest links first.
  When this list is cut, the payload stores every member separately for rank.score.
- Cycle findings carry `file_edges` and `heuristic_file_edges` in their measures.

## Consequences

- The 1,051 files of Artemis are one finding with five places to look at, not thousands.
- A cycle that grows past a class border gets a new key and counts as new.
- Cutting the named link does not break a large cycle by itself. The finding says "thinnest",
  not "the fix".

## Alternatives rejected

- A minimum feedback edge set: the right answer to "what to cut", but slow on 5,000 edges and
  hard to explain in one sentence.
- The file paths as the key of every cycle: the key of a large cycle would change with every
  file that joins or leaves.
- Each file edge with weight 1: then every edge is equally "weakest" and the choice is arbitrary.
