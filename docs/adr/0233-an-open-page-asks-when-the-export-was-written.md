# 0233. An open page asks when the export was written

## Status

Accepted. Extends 0090.

## Date

2026-11-28

## Context

Every page is rendered on request from the export, and the file cache checks the time and size of each
file. A reload already showed a new export. An open page did not notice one.

## Decision

- `/api/<repo>/stamp` answers with `generated_at` of the manifest.
- The repo layout holds a component that asks for the stamp every 30 seconds while the tab is visible. When
  the stamp differs from the one the page was rendered with, it calls `router.refresh()`: the server
  components are rendered again, and what the reader typed or selected stays.
- The dashboard still reads only the export.

## Consequences

- A page shows a new export at most 30 seconds after it was written.
- An answer on the Ask page writes the export too, so every open page of that repo refreshes once.
- A hidden tab asks nothing and catches up when it is visible again.

## Alternatives rejected

- Server-sent events: a connection per open page and a watcher in the server, for data that changes once a
  minute at most.
- Reading the board from the dashboard: the export is deliberately smaller than the board (0137), and the
  dashboard would need the rules of the export a second time.
- A notice with a button instead of a refresh: one more click for the same result.
