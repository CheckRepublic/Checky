# 0211. View text needs code evidence

## Status

Accepted. Extends 0082 and 0184.

## Date

2026-11-28

## Context

A title or text could name a file, a line or a symbol without any note that supports it.

## Decision

Use the write gate's code citation check for the title, tab titles, Text and custom MascotCallout
text. Use the notes each text names. The question can still supply a heading's numbers and typed
references.

## Consequences

A claimed line must have a matching range in the evidence. A file or code name must appear in that
evidence.

## Alternatives rejected

Use every candidate note. The view could then cite evidence that the reader cannot see.
