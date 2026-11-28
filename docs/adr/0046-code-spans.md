# 0046. What a code span is and when a location is dropped

## Status

Accepted

## Date

2026-11-28

## Context

`evidence.spans` turns the locations of candidates and drift items into `code.span` notes. A
judge reads these notes, and the dashboard shows them. A location can be wrong: the file is gone,
or the lines lie behind the end of the file.

## Decision

- A span is read from the snapshot commit. Lines are split at line feeds, as the parser counts
  them. A carriage return at the end of a line is removed.
- A span has at most `span_max_lines` lines (limit, default 60). A longer place is cut. `end`,
  the locator and the permalink then name the last line shown, and the payload has `cut` and
  `full_end`.
- The identity of a span is path, start, end and role. Two findings that name the same lines with
  the same role share one note and have one relation each.
- A location is dropped when the file does not exist at the commit, when start is below 1, when
  end is below start or when end is behind the last line. Nothing is repaired. The run counts
  the dropped locations, logs the number and lists up to 20 of them as rejections in the run
  record.
- A drift item gets spans when its pair ends at this snapshot. A location may give a single line
  as `line`.
- The source of a span is the snapshot note.

## Consequences

- On the three repos no location was dropped (run of 2026-11-28).
- A span never shows text that differs from the permalink it carries.
- Spans exist only for key snapshots. A drift item of a light pair that ends at a light snapshot
  has no span.
- A snapshot without any candidate gets no spans for its drift items, because candidates are a
  needed input of the thinker.

## Alternatives rejected

- Clamping a wrong end to the last line: hides a fault of the producer.
- The role outside the identity: one note for two findings with different statements about the
  same lines, and the summary could only state one of them.
