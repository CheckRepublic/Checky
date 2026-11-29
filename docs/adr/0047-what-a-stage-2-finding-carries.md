# 0047. What a finding of the stage 2 detectors carries

## Status

Accepted. Refined by 0190, 0274 and 0322 (what the title and the summary of a hotspot say).

## Date

2026-11-28

## Context

Three detector thinkers write nine kinds of findings. The ranking, the spans, the judge and the
dashboard read them. The contract says a finding key is the detector plus its subject refs.

## Decision

- The subject starts with what the finding is about: the modules, or the files (at most five).
  The other type follows. A knowledge island also has the author as a subject of type person.
- The key holds only the refs the finding is about: module names, or file paths. It holds no
  author and no module of a file, so it stays the same when these change. Duplicates add the
  first line of each place, as the task asks.
- Every location is a real place: an import line from the file edges of the graph, the lines of a
  function from the symbol table, or the first lines of a file. A hidden coupling shows line 1 of
  both files, because the finding is about what is missing between them.
- A detector keeps its 40 strongest findings (`max_candidates_per_detector`) and logs how many it
  dropped. "Strongest" is stated per detector in its module.
- Evidence relations go to the graph note with a selector and to the metric and history notes the
  numbers came from. These notes are also the sources of the finding.
- The summary is one sentence with the numbers. A hidden coupling says which commits it counts.
  A hotspot in a file the parser read with syntax errors says that its complexity is an estimate.
  A knowledge island requires at least 365 days of observed history at the current path and
  names the first counted change in the file's history.
- A hidden coupling needs both files in the dependency graph. Without that "no reference" is not
  known.

## Consequences

- `rank.score` and the briefing can tell a file finding from a module finding without a list of
  detector names.
- One file can have several findings: hotspot, knowledge island and a hotspot without a test.
  They stand next to each other in the ranking.
- A pair of a Java file and a TypeScript file can never have a reference. Such pairs are kept:
  they show a contract across the boundary between server and client.

## Alternatives rejected

- All subject refs in the key: the key of a knowledge island would change with its author.
- One note per detector with a list of places: a reader could not open, judge or rank a single
  place.
