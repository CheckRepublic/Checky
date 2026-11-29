# 0294. The runs page shows the state of the system, from the catalogue in the export and a status file

## Status
Accepted. Refined by 0340.

## Date
2026-11-28

## Context
The page "Runs and cost" was a ledger: every run ever made, summed per thinker. It mixed replaced attempts with the current state. On the Artemis board it reported 14 runs to check, and all 14 were old attempts that later runs had replaced. It could not say what runs right now, when a run was made, what a round cost, or how the thinkers hang together. The export is written when a round ends, so a run under way was never in it. People who watch Checky, such as a jury, want to see what happens in the background, and the catalogue grows: a page that lists thinkers by name would need a change for each new one.

## Decision
- The pipeline is code, not data. The dashboard asks `checky catalog --pipeline` for the catalogue once and keeps it until the server restarts, which a deploy does. The export holds the same catalogue, as the fallback when the command cannot run and for readers of the export alone. Only the state of each thinker comes from the export.
- The export holds the catalogue. `manifest.json` gains `thinkers` (id, type, level, frame, detail, version, the kinds read with `optional`, the kinds written), `levels` (number and name) and `sources` (the first inputs with the thinkers that read them). The page draws the pipeline from these alone and names no thinker, level or kind.
- A thinker that reads no note kind states its `sources`, for example `("git clone",)`. A command that writes notes has a name too (`EXTERNAL_SOURCES` in the runner: a question of a user).
- The board remembers its rounds. A round is one run of the runner that executed at least one thinker: a `checky run`, a round of the watcher, a question, a review. The runner appends its source and its times to the meta value `rounds`, the last 200. The export states them as `rounds`, and every run names its round and its times (`started_at`, `finished_at`, `round`). The table of runs gets no new column: a run belongs to the round in whose time it started. Later, after a review: a question takes no lock (0290), so its round can enclose a round of the watcher and took its runs and their cost. A round of a question now names its runs in `rounds` (`runs`, kept on the board, not in the export); the time window places only the runs of the other rounds, which hold the board lock and never overlap each other.
- `budget` in the manifest states per provider the budget, the limit per day, and what is spent in all and today, as `checky usage` counts it.
- The runner writes a status file while it works: `<results>/<repo>.status.json`, beside the folder of the export, because an export swaps that folder. It is written with a temporary file and a rename at the start and the end of a round and when a run starts or ends, and holds the source, the step of the pass, the thinker and frame that run, how many ran, the cost so far and the budget. A thinker reports its own progress with `ctx.progress(done, total)`, which is written at most twice a second. A round that breaks still writes "idle". A reader takes a running state without a new write for ten minutes as dead.
- The dashboard sends the status file on as server-sent events (`/api/<repo>/status`). The route reads the file every 500 ms while a page is connected. It holds no error text, so every login gets it.
- The page shows, from top to bottom: what runs now with a progress bar, key figures, the pipeline as a graph (React Flow, one column per level, the first inputs on the left, one dot per frame for the last attempt of a thinker, the kinds it writes), the frames whose last attempt did not get through with the reason, and the thinkers without input. Edges are faint until a thinker is in focus. Cost in detail is on a page of its own, `/<repo>/runs/cost`: per round, per run, per thinker and per model.
- The status file says what happens in words and does not stay silent: a rebuild writes it from its first second with the phase ("fetching pull requests, issues and CI runs from GitHub") and the last line of the fetch, a round adds the export as a phase, and the runner keeps the last 30 runs of the round with their status, time, cost and the first line of their error. A round that breaks writes the state `failed` with the reason, also when it broke before the first thinker ran. The strip of the page is red for a broken round, orange for a round that stopped writing, and lists the runs of the round with their errors. A failure is never shown as "nothing runs".
- A card says who writes its notes: an icon, a word and a stripe for deterministic, decision model, LLM and feeder. Every part of a card has a tooltip that says what it is. A thinker that works has a spinner, a breathing ring and a moving progress bar. During a rebuild every card waits dashed until its turn, so the rebuild can be followed over the whole graph.
- A thinker that stopped or failed cannot be missed in the graph: a card whose last attempt failed, stopped or wrote only a part, in the export or in the round under way, gets a red or orange frame, a warning icon and the first line of the reason on the card itself. A run that a limit stopped says which limit: the token budget of the thinker, or the USD limit of a provider in all or per day, with the setting that raises it. The page showed only the USD budget, which looked fine while `adr.retro` stopped at its token budget.
- A rebuild and a round write the status at least every 30 seconds, also while a fetch or a thinker works for many minutes without a word. Without that a long step looked like a dead process after ten minutes.
- Decision models are teal instead of slate, so the three kinds of authors read apart at a glance: grey deterministic, teal decision model, amber LLM.
- A run of a thinker has a time limit: `timeout_seconds` of the thinker, else `CHECKY_THINKER_TIMEOUT_SECONDS`, else 30 minutes; three hours for `triage.change` and `adr.retro`, which read the whole history. A run past it ends as failed with the reason, and the round goes on. Without it a thinker that hung held every thinker after it and the watcher, while the heartbeat kept the status "running". The limit is an alarm signal, so it needs the main thread of a Unix process; elsewhere, as in a test that runs the runner in a thread, a run has no limit. A model request cut by it leaves its reservation in the usage log, which closes with its worst case after an hour.
- Every command writes a log file, `<data dir>/logs/checky.log` (`CHECKY_LOG_FILE`), rotated at 10 MB: the start and end of every round, every run with its time, tokens and cost, every refusal of the write gate, every line of a fetch, and every failure with its full traceback. A line names the time in UTC, the process and the command, so two commands that run at once can be told apart.
- A replay plays the last round in the browser from the recorded times. It is not to scale: the shown time of a run grows with the logarithm of the real one.
- An admin starts a round from the page. It is `checky watch <repo> --once`: fetch every source, run what has new input, end. It forces no thinker to run again.
- Every login sees cost, tokens, budget and what the gate refused. The error text of a question thinker stays with the admin, as before.

## Consequences
- A new thinker, level or source shows up after the next export without a change of the dashboard. A test draws the pipeline from a made-up catalogue.
- A new thinker without input kinds must state `sources`, or a test fails.
- The watcher and the dashboard must see the same results folder, as for the export. The status file is not in Git (`.gitignore`).
- Rounds exist from this version on. Older runs are grouped by day on the cost page, and a replay of an older board plays the last stretch of runs.
- The budget in the manifest is as of the export, and one usage log counts every board of a machine: it is not the spend of one repo.
- While a round runs, the dots of the runs that ended come from the events and can miss one, because the file holds the latest state only. The export after the round sets them right.
- "Run now" with a new commit runs every model thinker for the new head and costs money. The button states what is spent today before it starts.
- An export of an older version, and the sample data, hold no catalogue: the page says so in place of the graph.
- The proxy must not buffer the stream. The route sets `X-Accel-Buffering: no` and sends a comment line every 15 seconds, below the read timeout of 120 seconds in `deploy/`. On the server two nginx stand in a row, and the inner one consumes that header: it has a location for the stream with `proxy_buffering off` that passes the header on, so the nginx of the host does not buffer either. Without it the browser got no byte of the stream.
- The first deploy of this version showed no pipeline on the server, because the export there was older and the page read the catalogue from it. That is why the page asks the command first.
- A round of the watcher writes the export only when the board changed. A deploy that adds fields to the manifest would not reach an unchanged board, so the manifest states `export_code`, a fingerprint of the export code and the catalogue, and a round writes the export again when it differs. So the cost page and the dots follow a deploy within one round.

## Alternatives rejected
- A node per note kind between the thinkers: about 80 nodes, too many to read on one screen.
- A layout by the depth of the dependencies: about twelve columns of three thinkers, far wider than a screen. Columns by level stay stable when a thinker is added.
- A list of thinkers or sources in the dashboard: every new thinker would need a change there.
- Asking for the status every few seconds from the browser: one request per reader and interval, and the progress lags by the interval.
- A socket or a queue between the runner and the dashboard: one more process to run. The file is enough for one reader per page.
- A forced rerun of a thinker from the page: a model would write other text for the same input, and the budget would pay for it.
- A forecast of what the next run will do and cost: it needs a dry run over every input hash.
