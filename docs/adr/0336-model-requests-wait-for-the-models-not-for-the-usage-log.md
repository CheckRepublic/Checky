# 0336. Model requests wait for the models, not for the usage log

## Status

Accepted. Extends 0316 (kept answers) and 0327 (requests to the decision model at the same time).

## Date

2026-11-29

## Context

The full data of Kafka and Hadoop must be built on the server for the demo, as fast as possible.

- The rebuild of Kafka on the server answered about two requests to the decision model per second, though
  `CHECKY_JEV_PARALLEL` allowed 128 at once and one answer took 0.15 s (`watch-usage.jsonl`, 02:30 to 02:40 UTC).
  `UsageLog.reserve` read and parsed the whole usage log under its exclusive lock for every request. The log of
  the server had about 30,000 lines (9 MB), and the watcher and every rebuild share it. So all requests of all
  processes waited for each other, and the wait grew with the log. Measured on a log of 30,000 lines: 20
  requests per second.
- `judge.finding`, `briefing.today` and `adr.retro` asked Claude one request after the other.
- A rebuild that the runs page starts runs in the app container. A deploy replaces that container and stops the
  rebuild (the rebuild of Kafka stopped this way at 03:10 UTC). The runs page did not know of a command that it
  had not started itself, so it let a second one start on the same board.
- The limits of 20 USD per day would stop the model thinkers of two rebuilds that run at the same time.

## Decision

- **A tally of the usage log.** Each process keeps the sums of the log per provider, in all and per UTC day,
  and the line that counts for each reservation, by the rule of `_parse_lines`. `reserve` reads only the lines
  written since its last read, still under the lock. A log that got shorter is read again from the start.
  Measured on the same log: 1,239 requests per second.
- **Claude at the same time.** `BoundModels.together(asks)` runs the asks of a run in threads, up to
  `CHECKY_CLAUDE_PARALLEL` (default 8, 16 on the server), and gives the outcomes back in the order of the asks.
  The three thinkers above ask all their requests through it and write to the board one after the other, in
  the old order. An ask calls the models only, never the board. Usage and the status of the run are counted
  under a lock. Without live models the asks run one after the other.
- **The runs page refuses a second command.** It reads the status file of the repo: while another process
  runs and wrote in the last ten minutes (`SILENT_AFTER_MS`), it starts no round, rebuild or restore.
- **400 USD.** Every limit of the server is 400 USD in all and per day: the watcher, the rounds of the runs
  page, the Ask page and the reviews.
- **Full builds run in a container of their own**, in the compose project `checky-jobs`, so a deploy does not
  stop them: `docker compose -p checky-jobs --env-file image.env run -d --no-deps --name <name> watch sh -c
  "checky fetch <repo>; checky rebuild <repo>"`.

## Consequences

- A rebuild and the watcher no longer slow each other down through the usage log.
- Requests of one run that are asked at the same time are all paid, also when the first one ends the run. Their
  answers are kept (0316), so the next run gets them without a call.
- Runs of different thinkers or frames still run one after the other.
