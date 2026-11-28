# 0019. One SQLite file per repo outside the repository, JSON export as the submission

## Status
Accepted

## Date
2026-11-28

## Context
A board of a large repository is too big for Git. The submission and the dashboard still need the results in the repository.

## Decision
- Each analysed repo has one board file, `<data dir>/boards/<repo>.sqlite`, with attachments in `<board>.att/`. The data dir is `CHECKY_DATA`, else `<root>/.checky`. `CHECKY_BOARDS` can move the boards.
- The plan puts boards in `checky-task-data/boards/`.
- `checky run` and `checky export` write JSON to `results/<repo>/` in the repository.
- Layout: `manifest.json`, `notes/<kind>.json`, `relations.json`, `attachments/<note_id>.json`, plus `results/index.json`.
- The export is the submission and the only source of the dashboard. The dashboard never reads the board.

## Consequences
- The results can be reviewed in Git. The board stays local.
- Each export deletes and rewrites the folder of its repo. Notes and relations are sorted, so the order in the files is stable.

## Alternatives rejected
Keeping the boards in the repository: too large for Git.
