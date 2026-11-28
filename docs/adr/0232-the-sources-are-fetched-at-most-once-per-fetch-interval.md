# 0232. The sources are fetched at most once per fetch interval

## Status

Accepted. Extends 0022, 0023 and 0111.

## Date

2026-11-28

## Context

Nothing fetched the clone, and `checky fetch` was a manual step. The `head` snapshot is resolved from a ref
at run time (0023). The frame is part of the note id, and a model thinker keeps an earlier answer only
within the same frame. Measured on the example repository with the fake gateway: after one new commit on the
default branch 37 of 52 runs are executed again and all 33 model calls are made again. A full live analysis
of Artemis, Kafka or Hadoop cost 0.22 to 0.24 USD in the checked-in exports. `checky fetch` reads everything
since `history_since` again on each call (0111).

## Decision

- `checky watch` runs `git fetch --prune` on the clone at the start and then at most once per
  `--fetch-interval` seconds (default 3600). Nothing is checked out.
- It runs `checky fetch` for all endpoints at the start and then at most once per `--github-interval`
  seconds (default 3600). The two intervals are apart because a `git fetch` is cheap and a fetch of the
  GitHub cache reads everything again: a demonstration sets only the first one to minutes.
- The head therefore moves at most once per fetch interval. Between two fetches a round sees only what
  changed on the machine: a cache file, the configuration, a question.
- A failed `git fetch`, a rate limit or a missing login is logged. The round goes on with the last state.

## Consequences

- With the default and the models of `config/models.yaml` the model cost of a moving head is at most about
  6 USD per day and repository. With the Opus models of the deployed image a new head of Artemis costs about
  1.50 USD (read from the export of 2026-11-28). The budget per day (0233) is the hard stop.
- A `default_ref` that is a local branch moves when someone commits to it, without a fetch.
- Old heads stay on the board, so the board grows with every new head. Pruning is not part of this record.
- The GitHub cache is at most one GitHub interval old.

## Alternatives rejected

- A webhook: needs a public endpoint and rights on the analysed repository, and does not work on a laptop.
- A watcher on the clone: nothing changes in the clone without a fetch.
- A new head frame on every commit: every model thinker asks again each time.
- Runs without models between two full runs: the head would show without judgments until the next full run.
