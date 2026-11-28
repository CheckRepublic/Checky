# 0149. The ask page passes absolute folders to the command

## Status

Accepted. Refines 0108.

## Date

2026-11-28

## Context

The ask page starts `uv run checky ask` in the repository root (0108). The dashboard itself runs in `dashboard/`. A relative `CHECKY_RESULTS_DIR`, for example `./sample-results`, names one folder for the dashboard and another for the command, so the command would write the answer where the page does not read. The first run against a real board also failed with "not a Git repository": the command resolves the snapshots from the clone and needs `CHECKY_REPOS` or `CHECKY_DATA`.

## Decision

- The command gets the environment of the server. `CHECKY_RESULTS_DIR` is always set to the folder the dashboard reads, as an absolute path.
- A relative value of `CHECKY_DATA`, `CHECKY_BOARDS`, `CHECKY_REPOS` or `CHECKY_CONFIG` is relative to `dashboard/`, like `CHECKY_RESULTS_DIR`, and is passed as an absolute path. A value that starts with `~` is passed as it is.
- The page adds no `--llm` option. `CHECKY_LLM_MODE` decides, and without it the command uses a model when a key is set.
- `dashboard/README.md` lists the variables.

## Consequences

- Run with headless Chrome on copies of the three real boards, with `CHECKY_LLM_MODE=fake`: nine typed questions, three per repository, each answered in 2.3 to 4.0 seconds. Every block rendered, the first 60 note links of each answer opened, and after a reload the answer came from the export the command had written.
- A server that is started without `CHECKY_LLM_MODE` and with a key in `.env` of the repository root asks a paid model for every question.
- The board and the export must belong together. The page cannot check this.

## Alternatives rejected

- `--board` and `--llm` as arguments of the command line: two more places that must agree with the environment.
