# 0214. Historical graphs track their frames

## Status

Accepted. Refines 0084 and 0183.

## Date

2026-11-28

## Context

A historical answer can name a graph through a label such as head without citing a note. The label
can move past the answer's cutoff.

## Decision

Store the frame key for each graph label in a historical answer. Keep or offer that answer for reuse
only while its labels point to the same frames. Include the current key graph frames in the run
fingerprint when any question has a cutoff. The dashboard uses the recorded frame even if its
label has changed. If the frame is no longer a key snapshot or pair in the export, it shows a notice.

## Consequences

A frame move starts a run even when the note inputs stay the same. The answer is checked again
before it can use the new frame. An export can advance before the answer is checked again. The
saved answer then keeps its original graph when that frame is still available.

- An answer with a cutoff that records no frame (written before frames were recorded) shows no graph, with a notice to ask again.

## Alternatives rejected

Track named notes only. A graph need not name a note. Add the set of graphs in the last answer to
the run fingerprint. Writing the answer would change its own input.
