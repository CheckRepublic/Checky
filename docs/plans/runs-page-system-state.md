# Plan: the Runs page shows the state of the system

Status: agreed on 2026-11-28 and built. The decision record is `docs/adr/0294`.

Changed while building:
- The cost page is at `/<repo>/runs/cost`, below the runs page, so the navigation needs no new entry.
- The tile "origin is ahead" is left out. The watcher fetches and analyses in one round, so the head of the export is the head of the clone whenever the watcher runs, and without a watcher nobody knows the remote head.
- The layout is not computed by ELK. Columns by level with the run order inside are fixed, so a new thinker moves nothing else.
- The status route is `/api/<repo>/status` and reads the file every 500 ms.
- A question is not shown in the live strip. Since `docs/adr/0290` a question runs beside the analysis without waiting for it, and two rounds would write one status file. Its round still counts on the cost page.
- The sample data of the dashboard has no catalogue. Its runs page shows a notice in place of the graph.

## Decisions of the review with Matthias

1. The page is for people who watch (a jury, a visitor), and holds every detail one click deeper.
2. Every login sees cost, tokens, budget and gate rejections. Error texts of question thinkers stay with the admin.
3. When nothing runs, the page shows the last round and can replay it from the recorded times. A question on the Ask page is a real run to watch. An admin starts a real round with "Run now".
4. "Run now" is a normal round: fetch, then run what has new input. It forces nothing. A round with nothing to do says so.
5. The pipeline is a React Flow graph (the dashboard has `@xyflow/react` and `elkjs`). Nodes are thinkers and the first inputs only, no node per kind. A thinker node lists the kinds it writes. Edges are faint until a node is selected or runs.
6. A thinker without input kinds states its `sources`. The export passes them on, and the page draws one node per source.
7. One pull request. Order of work: data, graph, live.


## Goal

The page "Runs and cost" answers three questions at a glance: what happens right now, where the pipeline stands, and what it cost.
Today it is a ledger of every run ever made and mixes replaced attempts with the current state.

## The page, top to bottom

1. Live strip. While a run is under way: the thinker and frame that run now, a progress bar (step n of m in this pass), how many steps ran and how many were unchanged, the cost of the round so far, and who started it (watch, run, ask, review). When nothing runs: "Idle, last round 14:02, next in 40 s" for the watcher, or "No watcher seen since ..." when the heartbeat is old.
2. Three tiles: the head that was analysed and whether origin is ahead, spend today against the budget per day and provider, and what is open (thinkers whose last attempt did not end done, occasions and verdicts that wait).
3. Pipeline. One lane per level that the catalogue has, in order. One tile per thinker of the catalogue, with one dot per frame it runs on: repo thinkers one dot, snapshot thinkers one per key snapshot, pair thinkers one per key pair. A dot shows the last attempt: done, running, partial, failed, waits (skipped, with the reason on hover), never ran. Light frames are one summed dot. A click on a tile opens its runs below, with model, version, tokens, cost and the gate rejections (the table of today).
4. A short cost summary (the tiles of today) with a link to the new page "Cost".

## Nothing on the page names a thinker

A new thinker, level, frame or status appears without a change of the dashboard.
- The lanes, the tiles and their order come from `thinkers` and `levels` in the manifest. The page holds no list of thinker ids and no fixed number of lanes: the lanes wrap, and a lane with many thinkers grows downward.
- The dots of a tile come from the frames of the manifest that match the frame type of the thinker.
- The name of a level comes from the export (`levels`: number and name, stated once in Python beside the catalogue). A level without a name shows as "E5".
- A status the page does not know shows as a grey dot with the status as text on hover.
- A test of the dashboard renders the pipeline from a manifest with a made-up thinker on a made-up level.

## The page "Cost" (`/<repo>/cost`)

What each run cost and how many tokens it used, on two levels.
- Rounds: one row per `checky run`, round of the watcher, question or review that executed something. Time, who started it, duration, runs, input and output tokens, cost. Open a round to see its thinker runs.
- Thinker runs: one row per run with thinker, frame, start, duration, status, model, version, input tokens, output tokens, cost, notes, rejections. Sort by any column, filter by thinker, model, status and day. Replaced runs are marked, not hidden.
- Sums on top: cost and tokens of the analysis shown, of everything ever spent, of today, and per model and per thinker (the tables of the page of today move here).
- Runs from before rounds were recorded are grouped by day.

## What the export gains

- `manifest.json`, `runs[]`: `started_at`, `finished_at` and `round`. The board has the two times.
- `manifest.json`, `thinkers`: the catalogue, one entry per thinker with id, type, level, frame, version, and the kinds it reads and writes. `levels`: number and name.
- `manifest.json`, `rounds`: id, source (run, watch, ask, review), start and end. The runner keeps the list in the meta of the board, so the table of runs needs no new column. A run belongs to the round in whose time it started. Only rounds that executed a run are kept.
- `manifest.json`, `budget`: per provider the limit, the limit per day, spent in all and spent today, from the usage log and the environment (as `checky usage` computes them).
- A new small file `results/<repo>.status.json`, beside the folder of the export because an export swaps that folder. The runner writes it at the start and the end of a round and whenever a run starts or ends, with a temp file and a rename:
  `{source, round_started_at, updated_at, state: running | idle, step, steps, ran, unchanged, cost_usd, current: {thinker, frame, started_at, progress: {done, total} | null}, head: {analysed, origin}, watch: {interval, next_round_at} | null}`
  `steps` is the number of thinker and frame pairs of one pass. A second pass starts the count again and the file says which pass it is.
- Progress inside a thinker: `ctx.progress(done, total)`, optional. Step 1 wires it for `adr.retro` (batches) and `judge.finding` (findings). A thinker without it shows a bar without a share.

## What the dashboard gains

- `GET /api/[repo]/status/stream` is a stream of server-sent events, behind the login like the stamp route. It sends the status file once on connect and again whenever the file changes, plus a comment line every 15 seconds so a proxy keeps the connection. It holds no error text.
- The runner is another process, so the file stays the bridge: the route looks at the modification time of the file every 500 ms while a page is connected. No watcher on the folder, because the file is replaced by a rename.
- A client component on the Runs page opens an `EventSource`. The browser connects again by itself after a break. The pipeline itself comes from the manifest and reloads through the existing stamp check when the export changes.
- The runner writes the file at most twice a second, so a thinker that reports progress often costs nothing.
- The running dot comes from the status file, all other dots from the manifest.

## Order of work

1. Export: timestamps, `thinkers`, `levels`, `rounds`, `budget`, with tests. Pages: pipeline and tiles from the manifest, and the page "Cost". This alone fixes the mix of history and state.
2. Status file in the runner and the watcher heartbeat, the route, the live strip, with tests.
3. `ctx.progress` in the two model thinkers.
4. Decision record, `dashboard/README.md`, `docs/views.md`.

## Left out

- A forecast of what the next run will do and cost: it needs a dry run over every input hash.
- A timeline of runs and spend over days: the timestamps of step 1 make it possible later.
- Cost per single model call: the usage log has it per machine, the page stops at the thinker run.

## Open questions

- A stale status file after a crash: the page takes a running state older than 10 minutes without an update as "no sign of life".
- The status file on the server: the watcher and the dashboard must share the results folder, as they do for the export.
