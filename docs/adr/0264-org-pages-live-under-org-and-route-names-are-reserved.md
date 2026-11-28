# 0264. Org pages live under /org, and route names are reserved

## Status

Accepted.

## Date

2026-11-28

## Context

The first segment of every dashboard URL is a repo name: `/shop`, `/shop/findings`. A static segment of the
app wins over the dynamic `[repo]` segment, so a repo called `api`, `login` or `logout` was already hidden
behind a route of the dashboard, and `public/checky` holds the files of the mascot. Nothing stopped such a name.

The org pages need a place of their own that no repo name can take.

## Decision

- The org pages are `/org/<org>` (overview), `/org/<org>/findings` and `/org/<org>/map`, and an open org page
  asks `/api/org/<org>/stamp` for `generated_at` of the org file, as a repo page does (0241).
- `api`, `checky`, `login`, `logout` and `org` are reserved names, checked without regard to case, for repo files, inline
  and discovered members, and org files. A discovered repo with such a name, or a name that is not a repo name
  (`.github`), is skipped with a message.
- The org files are in `results/_orgs`. A repo name starts with a letter or a digit, so no repo folder can be
  called that.
- The dashboard shows an org only when `index.json` lists it. An org listed without its file shows an empty
  state instead of an error.
- The URLs of repos stay as they are. A repo page of a member links back to its org.

## Consequences

- A repo file with a reserved name now fails to load with a message that names the reserved names. None of the
  checked-in repo files uses one.
- An org and a repo may share a name: they live under different URLs and different folders.
- A new top-level route of the dashboard needs its name added to the reserved names.

## Alternatives rejected

- Org pages at `/<org>`: an org and a repo of the same name would collide, and the dashboard could not tell
  which one a URL means.
- Moving repos under `/repo/<repo>`: every link and bookmark of today would change.
- Writing the org files next to the repo folders as `results/<org>.json`: a reader of the folder could no
  longer tell repos from orgs by their kind.
