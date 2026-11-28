# 0144. Selected edge, graph id check and marks for envelope and replaced notes

## Status
Accepted. Refines 0098 and 0099.

## Date
2026-11-28

## Context
A review of the map found two faults. A selected edge stays visible when the filters would hide it. The code did this by marking its two modules as shown, and then judged every other edge against that changed set. So the edge in the other direction between the same two modules came back as well. The edge API answered 409 for any `graph` value that was not the id of the current graph note. 409 means "the map is stale, reload it", which is wrong for a text that is no note id at all.

The note page gave no hint for two kinds of notes of the export (record 0130): the envelope of a note of a light snapshot, which has no payload, and a replaced note that a shown note still points to.

## Decision
- Every edge of the map is judged against the filters alone. The selected edge is the one exception, and its two modules are shown with it. No other edge gains from the exception.
- `/api/<repo>/edge` answers 400 when `graph` is not of the form `n_` plus 16 hex characters. 409 stays for a well-formed id that is not the graph note of the snapshot.
- The note page marks an envelope with "envelope only" and says that payload and attachment are on the board and not in the export. It marks a replaced note with "replaced" and says why the export still holds it. The frame of a note is shown with the label of its snapshot or pair.

## Consequences
- With the group filter "client" and the selected edge `exam->core` the map of Artemis shows 366 edges: the 365 of the group and the selected one.
- A client that sends a broken id gets an error it must not answer with a reload.

## Alternatives rejected
- Hide the two modules of a selected edge that the filters exclude: an edge without its ends cannot be drawn.
- Show an envelope like any other note with an empty payload: the reader would take the note for empty.
