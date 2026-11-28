# 0090. Dashboard reads exported JSON

## Status
Accepted

## Date
2026-11-28

## Context
The board of a repo is a SQLite file written by the Python side. The dashboard must run in the demo without Python, without a database driver and without a network. Three repos are shown. Records 0019 and 0020 define the export. This record defines how the dashboard reads it.

## Decision
The dashboard reads only the files that `checky run` exports to `results/<repo>/`: `index.json`, `manifest.json`, `notes/<kind>.json`, `relations.json` and `attachments/<note_id>.json`. The folder comes from `CHECKY_RESULTS_DIR` and defaults to `../results`.

All access goes through `dashboard/src/lib/board.ts`, which runs on the server only. Parsed files are cached per process and checked by modification time and size, so a new export shows up on the next request. Every page is rendered on request. A missing or broken file gives an empty result and the page shows an empty state.

## Consequences
- The export layout is a contract between the exporter and the dashboard. A change needs a change on both sides.
- The dashboard cannot write to the board. Typed questions need another path later.
- The first request after an export parses the note files of a repo once. Large kinds make this request slower.
- Path parts from the URL are checked against a fixed pattern before a file is opened.
- Levels are counted from the notes and not from a list of kinds, because a kind can sit on more than one level.
- A note can state an attachment that the export does not hold, and sources that the export left out (`omitted_sources`). The pages say so.

## Alternatives rejected
- Read SQLite from Node: adds a native dependency and ties the dashboard to the table layout.
- An HTTP API on the Python side: one more process that can fail in the demo.
- Static export at build time: a new analysis run would need a rebuild.
