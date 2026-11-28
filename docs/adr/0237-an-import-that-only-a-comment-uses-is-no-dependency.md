# 0237. An import that only a comment uses is no dependency

## Status

Accepted. Refines 0032 and 0061.

## Date

2026-11-28

## Context

The resolver wrote one edge per Java import that names a file of the repo (0032). An import can exist
only for a Javadoc link. In Artemis at head, `ExerciseRepository.java` imports `ExamResource` and uses the
name once, in `{@link ExamResource#...}`. The architecture test of the repo works on bytecode and does not
see this import. Checky reported it as a violation of the rule `module-api-access` (0061), at rank 3 of
153, and the briefing was "alarmed" because of it.

## Decision

- `parse.treesitter` marks a Java import with `comment_only` when no code of the file names the imported
  type and a comment of the file does. Code is what the syntax tree gives as refs. A comment is a line
  comment or a block comment, which includes Javadoc.
- The refs now also hold the outer type of a nested annotation (`@Outer.Marker`). Without it such an
  import would look unused.
- An import whose type the code writes with its full name stays unmarked: the refs leave out the tail of
  a qualified name, so the parser looks for the full name in the file without its comments and imports.
  In Hadoop `Task.java` imports `org.apache.hadoop.mapreduce.OutputCommitter`, links it in Javadoc and
  uses it in code only under the full name. In Artemis three repositories name a class in full in a query.
- Not marked: a static import (it names a member), a wildcard import, a name that does not start with a
  capital letter (refs hold capitalised names only), and every import of a file with a syntax error (the
  error may hide a use).
- A dead import that no comment names keeps its edge. The compiler needs its target, and the refs can miss
  a use, so the edge is dropped only when the comment explains the import.
- `resolve.imports` writes no edge for a marked import and counts it as `comment_only` in the resolution
  of the graph note. The key is listed only where it occurs. It is not part of the resolution rate.
- Both thinkers get version 1.1.0, so they run again on an existing board.

## Consequences

- The graph loses these edges for every reader: rule checks, cycles, hubs, metrics and drift.
- A rule check comes closer to a check on bytecode. It is still a check on imports (0061).
- The analyses in `results/` were run before this change. They still hold the finding until a new run.
- TypeScript is not covered. A type-only import there is a separate question.

## Alternatives rejected

- Drop every import that no code names: the test repository plants its violations as bare imports, and a
  miss in the refs would remove a real edge without a trace.
- Keep the edge and skip it only in `detector.rules`: the edge would still close cycles and count for hubs.
- A third value of the edge flag: readers add the flag up as the number of heuristic edges.
