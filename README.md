<div align="center">

<img src="dashboard/public/checky/a/waving.svg" alt="Checky, the small blue mascot, waving" width="170" />

<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="dashboard/public/checky/logo-white.svg" />
    <img src="dashboard/public/checky/logo-blue.svg" alt="Checky" width="300" />
  </picture>
</h1>

**Checky reads a Git repository and tells you what to fix first.**<br />
Every statement it makes leads back to the lines of code behind it.

[![CI](https://github.com/CheckRepublic/Checky/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/CheckRepublic/Checky/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/live%20demo-checky.rocks-0a2a9a)](https://checky.rocks)
![hackaTUM 2026](https://img.shields.io/badge/hackaTUM-2026-0065bd)
![CHECK24 challenge](https://img.shields.io/badge/challenge-CHECK24-063773)

[Quick start](#quick-start) ·
[Screenshots](#screenshots) ·
[How it works](#how-it-works) ·
[Dashboard](#dashboard) ·
[Results](#results) ·
[Docs](docs/)

</div>

![The briefing of the day for Artemis: a headline, key figures with sparklines, and what to keep an eye on](docs/screenshots/briefing.png)

Built at hackaTUM 2026 for the CHECK24 challenge "Visualise and judge a codebase".

## What it does

- Every finding leads down to the lines of code behind it, because each note records what it was derived from.
- Most of the 47 thinkers use no model. A model is used only where a deterministic approach cannot do the job,
  and it never decides the order of the findings.
- An analysis of Kafka, Hadoop or Artemis costs 1 to 1.60 USD with the models used here, about 0.02 USD with
  Haiku for every thinker, and nothing with `--llm off`.
- It drafts the architecture decisions that nobody wrote down from the history, and the people who know the code
  confirm or reject them. On Artemis that gave 290 drafts, 285 with a reason that a pull request or issue states.
- `checky watch` picks up new commits, and an open dashboard page shows the new export within 30 seconds.
- Checky, the small blue figure, walks you through a page, tours the tabs and answers questions.

## Screenshots

All of them show the analysis of [Artemis](https://github.com/ls1intum/Artemis) in `results/`, which a dashboard
started from a checkout shows without a run.

| | |
|---|---|
| **One finding**<br />The statement, the graph behind it, Checky's review, then the lines.<br />![One finding: a cycle of 32 modules with its graph and Checky's review](docs/screenshots/finding.png) | **Findings**<br />Every finding as a dot on the score axis, then the list to fix first.<br />![153 findings placed by score in four bands](docs/screenshots/findings.png) |
| **Map**<br />Modules on a ring, references as chords, cycles marked.<br />![The module graph of client and server as two rings](docs/screenshots/map.png) | **Drift**<br />What differs between two snapshots, and whether it was planned.<br />![The dependencies between modules at every snapshot, with the unusual steps marked](docs/screenshots/drift.png) |
| **Decisions**<br />The decisions found in the history, as an agenda for the team meeting.<br />![Three decision drafts with the reason a pull request states](docs/screenshots/decisions.png) | **Runs and cost**<br />The pipeline of thinkers by level, with the state and cost of every run.<br />![The pipeline as a graph from the first inputs to the topics](docs/screenshots/runs.png) |

A recording of Checky leading from the briefing to a finding:

![Checky greets, leads from the briefing to the finding and opens its graph and its code](docs/checky-leads.gif)

## How it works

Checky is a blackboard. Feeders write observations (commits, pull requests, files). Thinkers derive notes
from them level by level: models of the code, signals, insights, topics. Each note records what it was
derived from, so a click on any finding walks down to the code.

```mermaid
flowchart LR
    S["Sources<br/>git clone, GitHub cache,<br/>scanner reports, questions"] --> E0["E0 observation<br/>commits, pull requests,<br/>files, CI runs"]
    E0 --> E1["E1 model<br/>symbols, imports,<br/>history, API surface"]
    E1 --> E2["E2 signal<br/>metrics, detectors,<br/>finding candidates"]
    E2 --> E3["E3 insight<br/>ranking, drift,<br/>decisions, verdicts"]
    E3 --> E4["E4 topic<br/>briefing, topics,<br/>answers"]
    E4 --> D["Export<br/>results/ and the dashboard"]
```

`uv run checky catalog` lists every thinker with its level and what it reads and writes. `docs/thinkers.md` is
the contract.

## Quick start

The analyses in this repository open in the dashboard without a run and without a key:

```sh
cd dashboard
pnpm install
pnpm dev             # http://localhost:3000, reads ../results
```

To run an analysis yourself, follow [Set up](#set-up), [Get the data](#get-the-data) and
[Run an analysis](#run-an-analysis). The short form, without any model:

```sh
uv sync
export CHECKY_DATA=~/checky-data
git clone https://github.com/apache/kafka.git $CHECKY_DATA/repos/kafka
uv run checky run kafka --llm off
```

## Contents

| Use it | Understand it | Extend it |
|---|---|---|
| [Set up](#set-up) | [How it works](#how-it-works) | [Add a repository](#add-a-repository) |
| [Get the data](#get-the-data) | [Decisions nobody wrote down](#decisions-nobody-wrote-down) | [Add a source](#add-a-source) |
| [Run an analysis](#run-an-analysis) | [Tests that are switched off](#tests-that-are-switched-off) | [Add a thinker](#add-a-thinker) |
| [Keep it up to date](#keep-it-up-to-date) | [Results](#results) | [Layout](#layout) |
| [Ask a question](#ask-a-question) | [Bonus comparison](#bonus-comparison) | |
| [Dashboard](#dashboard) | [Public deployment](#public-deployment) | |

## Set up

Requirements: Python 3.13, [uv](https://docs.astral.sh/uv/), Git, and Node 22 or newer with pnpm for the dashboard.
The GitHub command line tool `gh` is optional: `checky fetch` uses its login when it has one.

```sh
uv sync
uv run checky catalog    # the 47 thinkers in run order, and a check that the note kinds form no cycle
uv run pytest            # builds a small example repository and runs every thinker on it, no network, no model
```

## Get the data

Clones, boards and caches are large and live outside this repository, under `CHECKY_DATA`.

```sh
export CHECKY_DATA=~/checky-data
git clone https://github.com/ls1intum/Artemis.git $CHECKY_DATA/repos/artemis
git clone https://github.com/apache/kafka.git $CHECKY_DATA/repos/kafka
git clone https://github.com/apache/hadoop.git $CHECKY_DATA/repos/hadoop
uv run checky fetch kafka    # pull requests, issues, CI runs, releases, deployments, reviews, discussions -> $CHECKY_DATA/github-cache/kafka
```

`fetch` sends only the public repository name to the GitHub API. Without `gh` and without `GITHUB_TOKEN` the
anonymous rate limit stops it early. A run without the cache works: changes then come from the commit messages.
The reviews of merged pull requests (`reviews.jsonl`) come from the GraphQL API, which needs a login: without one
they are "not available" and the review views stay empty. On Kafka they take about 15 minutes and 171 of the 5000
GraphQL points per hour ([ADR 0280](docs/adr/0280-reviews-come-from-the-graphql-api-into-a-file-and-a-feeder-of-their-own.md)).
The discussions of those pull requests (`discussions.jsonl`: comments, review texts, inline comments, reactions) come
the same way, 20 pull requests per call. The first fetch on Kafka needs about 4,700 points and may stop at the limit
once; the next fetch asks what is missing and the pull requests of the last 60 days, and later fetches only those. Their text never reaches the export
([ADR 0313](docs/adr/0313-discussions-get-their-own-file-and-feeder-and-their-text-never-leaves-the-board.md)).

For each pull request merged in the last 60 days, `fetch` also asks whether a review approved it at or before
the merge. That is one request per pull request, asked once: the next `fetch` takes the answer from the cache
([ADR 0255](docs/adr/0255-the-fetch-reads-once-whether-a-merged-pull-request-was-approved.md)).

## Run an analysis

```sh
uv run checky run kafka --llm off     # no model: the model thinkers are skipped, everything else runs
uv run checky run kafka --llm fake    # model thinkers answer with the fixed answer each of them builds itself
uv run checky run kafka               # live when a key is set, else off
uv run checky status kafka            # notes per kind on the board. "checky usage": the cost of the models so far
uv run checky doctor kafka            # check that the tables of the board agree. Reads only, code 1 on a broken rule
```

The same for `artemis` and `hadoop`. A run from an empty board takes about one minute per repository on the
development machine (18 cores). A second run does only what has new input. `--only a,b` and `--max-stage N`
run a part. A board of an older version is refused: delete `<repo>.sqlite` and its `.att` folder.

| Mode | Model thinkers | Use |
|---|---|---|
| `off` | skipped, the run record says so | findings, ranking, drift and briefing without any model |
| `fake` | answer from their own deterministic function | tests, and a full run without a key |
| `live` | call Claude and the decision model Jev | the real analysis, with a budget per provider |

Keys, models, budgets and proxy settings are environment variables. `docs/models.md` lists them. Put them in
a file `.env` in the repository root. It is not checked in and never printed.

| Variable | Meaning | Default |
|---|---|---|
| `CHECKY_DATA` | clones, boards, caches, usage log | `./.checky` |
| `CHECKY_REPOS` | folder with the clones | `$CHECKY_DATA/repos` |
| `CHECKY_BOARDS` | folder with one board file per repository | `$CHECKY_DATA/boards` |
| `CHECKY_RESULTS_DIR` | export folder as an absolute path, also read by the dashboard | `./results` |
| `CHECKY_LOG_FILE` | the log of every command: each round, each run with its full error, each refusal of the write gate, each fetch; rotated at 10 MB, five files kept | `<data dir>/logs/checky.log` |
| `CHECKY_LOG_LEVEL` | the level of that log | `INFO` |
| `CHECKY_THINKER_TIMEOUT_SECONDS` | seconds one run of a thinker may take; a run past it ends as failed and the round goes on. A thinker can state its own (`timeout_seconds`) | `1800` |
| `CHECKY_LLM_MODE` | `off`, `fake` or `live` | `live` with a key, else `off` |

## Keep it up to date

```sh
uv run checky watch kafka                        # a round every 60 s, the sources every hour
uv run checky watch kafka hadoop                 # several repositories, one after the other
uv run checky watch kafka --fetch-interval 120   # `git fetch` every two minutes, for a demonstration
uv run checky watch kafka --once                 # one round with a fetch of every source, then end
uv run checky rebuild kafka                      # set the board aside and compute everything again
uv run checky restore kafka                      # list the boards that were set aside
uv run checky restore kafka 20261128T201500Z     # switch back to one of them
uv run checky demo-step artemis-demo             # a demo: the next real commit, then one round
uv run checky demo-reset artemis-demo            # the demo ten commits back, then one round
```

A rebuild keeps the clone, the GitHub cache, the verdicts of reviewers and the usage log, and it deletes
nothing: the board goes to `<data dir>/backup/<repo>/`
([ADR 0293](docs/adr/0293-a-rebuild-sets-the-board-aside-and-a-restore-switches-back.md)).

`checky watch` is `checky run` in a loop: one process, no server and nothing else to install
([ADR 0238](docs/adr/0238-checky-watch-is-checky-run-in-a-loop.md)). A round runs every thinker that has new
input and writes the export when something changed. The sources are fetched at the start and then at most
once per interval: `git fetch` on the clone every `--fetch-interval` seconds, `checky fetch` every
`--github-interval` seconds, both 3600 by default, and the reviews and discussions every `--review-interval` seconds (one day)
([ADR 0239](docs/adr/0239-the-sources-are-fetched-at-most-once-per-fetch-interval.md)). A new commit on the
default branch gives a new `head` snapshot, and every model thinker asks again for it (about 0.25 USD per
repository in the three analyses here), so set `CHECKY_BUDGET_ANTHROPIC_PER_DAY_USD` for a long run. A clone that is
missing is made from GitHub first. Without a network the rounds go on with the last state. Stop with Ctrl+C.
To feed another source, see "Add a source".

The same in containers, with the dashboard on http://127.0.0.1:3000 (`deploy/compose.local.yaml`):

```sh
CHECKY_WATCH=kafka docker compose -f deploy/compose.local.yaml up --build
```

It keeps its data in `CHECKY_DATA` (default `./.checky`), reads keys from `./.env` and runs without models
unless `CHECKY_LLM_MODE=live` is set: the image uses the Opus models of `deploy/models.yaml`. `deploy/smoke.sh`
starts this stack on the example repository of the tests and checks that a new commit reaches the dashboard.
CI runs it.

## Ask a question

```sh
uv run checky ask kafka "Which modules depend on each other in a cycle?" --persona engineer --llm fake
```

The question becomes a note, `answer.agent` builds a view from notes on the board, and the export is written
again. `--json` prints what the dashboard reads. `docs/views.md` describes views, queries and answers.
A question never waits for the analysis: it runs beside a round of `checky watch`, `run` or `review`, and
several questions run at once. While another command holds the board (such a round, or another question
that writes the export), the question skips the export. A later export holds the answer; the next round of
the watcher writes one ([ADR 0290](docs/adr/0290-a-question-never-waits-for-the-analysis.md)).
The roles are `cto` and `engineer`; `docs/roles.md` defines them by the questions they ask.

## Decisions nobody wrote down

Most repositories hold no record of their architecture decisions. Checky reads the history, writes a draft for
each decision it finds, and lets the people who know the code confirm or reject it. **`docs/decisions.md` explains
all of it**: the words, how a draft comes to be, what is checked, how to review, the settings, and what it cannot do.

In short:

1. `triage.change` sorts every change with the decision model: architecture decision, feature decision, none,
   unclear.
2. `adr.retro` reads only the changes that may hold an architecture decision, with the texts of their pull
   requests and issues, and writes drafts. A draft says what was decided, which kind of decision it is (structure,
   technology, convention, cross-cutting), the reason a pull request or issue states, and its sources.
3. A program checks each draft against what the model was shown. A draft never causes a rule violation.
4. A person reviews a draft on the page "Decisions", or with `checky review`. A confirmed decision keeps its text
   in every later run and may stand behind a rule. A rejected one is not written again.

Every occasion is asked once, so the first run reads the whole history and later runs only what is new:

```sh
uv run checky run artemis                                              # goes on where the last run stopped
CHECKY_ADR_BUDGET_TOKENS=4000000 uv run checky run artemis --llm live  # the first run over a long history, in one go
uv run checky review artemis derived-pr-11666 --verdict confirmed --reviewer "Ada Example"
uv run checky apply-reviews artemis                                    # let rules, drift verdicts and topics follow the verdicts
```

Measured on Artemis (6,292 changes since 2023): the first sort costs 0.18 USD, the drafts 5.65 USD, and they gave
290 drafts, 285 with a reason that a pull request or issue states. A run after that asks nothing.

## Tests that are switched off

`detector.disabled` reads the test files of every key snapshot and writes one finding `disabled_tests` per module:
how many tests are switched off there, since when, and the text next to each marker. A marker is `@Disabled` or
`@Ignore` in Java and `it.skip`, `test.skip`, `xit`, `xtest`, `describe.skip`, `xdescribe` or `test.describe.skip`
in TypeScript. A test that runs under a condition does not count, and neither does one that is off by design: an
override that takes an inherited test out for one subclass, a test without a statement, a base class whose tests
run in its subclasses. The date is that of the commit before which the test was not switched off, with its short
hash. A commit that only rewrote the marker, as a move from JUnit 4 to JUnit 5 does, is passed over, and where the
history of the clone ends first the finding says "at least since". The text is the one in the annotation, or else
the comments right above the test and between its annotations and its name. The finding counts the tests without
such a text and does not call a text a reason. Measured at the newest snapshots, without models: Artemis 100 tests
in 5 findings (98 of them since one commit of March 2025), Kafka 5 in 3, Hadoop 65 in 14
([ADR 0321](docs/adr/0321-switched-off-tests-are-one-finding-per-module-dated-by-the-commit-that-switched-them-off.md)).

## Dashboard

```sh
cd dashboard
pnpm install
pnpm dev             # http://localhost:3000, reads ../results
pnpm dev:sample      # the same with the sample data in dashboard/sample-results
```

`dashboard/README.md` lists the pages. The dashboard reads only the export. Checky's chat runs `checky ask`.
An open page asks every 30 seconds when the export was written and loads its data again after a change.

### Checky

<img src="dashboard/public/checky/a/happy.svg" alt="Checky, happy" width="90" align="right" />

Checky, the small blue figure, is on every page of the dashboard
([ADR 0261](docs/adr/0261-checky-is-one-companion-in-the-root-layout-and-a-page-offers-him-a-place.md)).
The recording under [Screenshots](#screenshots) shows him at work.

- He greets you on the first page of a visit.
- He walks you through a page. On the briefing, "Walk me through this page" stops at every box of the page
  with one line each. He gets there by pressing the links and the tabs of the page
  ([ADR 0262](docs/adr/0262-checky-leads-by-pressing-the-real-controls-and-a-question-to-him-runs-the-existing-ask-action.md)).
- He answers questions. Click him and type. A view name such as "drift" or "show me the map" takes you
  to that view. Anything else is a question. Its answer opens on his desk: a large sheet over the page,
  with him and the chat on the left and the answer on the right. "Copy link" gives an address that opens
  the same answer, and "History" lists every question
  ([ADR 0320](docs/adr/0320-checky-s-desk-replaces-the-ask-page.md)). A saved question opens its stored
  answer at once.
- "Tour all tabs" is a tour of every tab the repository has data for, with one sentence at each stop.

Every reply says how he knows it: "from the board, no model" or "blocks chosen with a model, facts from the
board" ([ADR 0263](docs/adr/0263-checky-speaks-in-character-lines-and-fact-lines-and-at-most-once-per-page-unasked.md)).
An answer to a typed question takes about 7 seconds and costs about 0.05 USD, measured on Artemis with Opus
at effort `low` ([ADR 0260](docs/adr/0260-the-answer-agent-asks-opus-at-low-effort.md)).

## Public deployment

https://checky.rocks runs the dashboard for the presentation ([ADR 0227](docs/adr/0227-the-public-dashboard-runs-in-docker-behind-cloudflare.md),
[ADR 0228](docs/adr/0228-a-password-per-role-and-a-24-hour-session-token.md)).

- Nothing is served before a login. There are three passwords: `read` sees every page, `ask` may also ask,
  `admin` may also save a question and sees every question. A login lasts 24 hours; "Log out" in the top bar of every page ends it.
- Each login sees its own typed questions and the saved ones. Asking is limited to one question per login every
  15 seconds and 12 per minute for all logins together; the model budget stops at 45 of 50 USD.
- A merge to `main` does not deploy. Only a manual run of CI on `main` does: Actions, CI, "Run workflow" on `main`,
  or `gh workflow run ci.yml --ref main` ([ADR 0304](docs/adr/0304-a-deploy-is-a-manual-run-of-ci-on-main.md)).
  In that run ([ADR 0271](docs/adr/0271-ci-builds-the-image-once-and-deploys-it.md)) `.github/workflows/ci.yml` builds `deploy/Dockerfile` once, tests it, pushes it to
  `ghcr.io/checkrepublic/checky` and starts it on the server through the restricted user `checky-deploy`.
  The deploy fails when `/` answers without a login, so a wrong `CHECKY_AUTH` in `app.env` turns the job red.
- Without GitHub Actions, deploy from your own machine: `just deploy` builds the image of the commit that is checked
  out (linux/amd64), copies it to the server `patsvm` over SSH and starts it there, together with `compose.yaml` and
  `nginx.conf` of the same commit; the earlier files are kept as `*.bak-<time>`. It needs SSH with sudo on the host and
  a clean working tree. `just ship` runs the checks first, `just logs` shows the last lines of the containers
  ([ADR 0323](docs/adr/0323-a-deploy-can-run-from-a-machine-of-the-team.md)). A deploy through CI changes only the
  image: after a change to `deploy/compose.yaml` or `deploy/nginx.conf`, use `just deploy`.
- On the server, `/opt/checky` holds `compose.yaml` and `nginx.conf` from `deploy/`, the root-only `app.env`
  (keys, `CHECKY_JWT_SECRET`, `CHECKY_PASSWORD_HASHES` from `dashboard/scripts/hash-password.mjs`) and `data/`
  (boards, export, usage log). Copy boards with `sqlite3 <board> ".backup <file>"`, not while a run writes.
- The container `watch` runs `checky watch artemis --fetch-interval 120` from the same image
  ([ADR 0243](docs/adr/0243-the-watcher-is-a-container-of-the-same-image.md)): a new commit on the default branch
  of Artemis shows on the dashboard a few minutes later. It clones Artemis into `data/repos/artemis` on its
  first start; `data/repos` must be writable for uid 10001. Its model calls have a usage log of their own (`data/watch-usage.jsonl`) with 100 USD in all and
  20 USD per day, shared with the rounds an admin starts on the page "Runs and cost" and apart from the budget of
  the questions typed in the dashboard. A `GITHUB_TOKEN` in `app.env` lets it read pull
  requests and issues; without one the GitHub cache stays as it is. To watch another
  repository or fetch at another interval, change the defaults in the `command` line of `watch` in the
  `compose.yaml` on the server, not `image.env`: the deploy script writes that file again on every deploy. The new
  `compose.yaml` must be copied to the server by hand once.

To try the login locally: `CHECKY_AUTH=on CHECKY_COOKIE_SECURE=off CHECKY_JWT_SECRET=<32+ characters>
CHECKY_PASSWORD_HASHES=read:<hash>,ask:<hash>,admin:<hash> pnpm start` in `dashboard/`.

## Results

`checky run` writes `results/<repo>/`: `manifest.json` (snapshots, pairs, runs, tokens and cost, drift totals, and what was
left out of the export), `notes/<kind>.json`, `relations.json`, `attachments/`. `uv run checky export <repo>` writes it again
from the board. It holds what a view reads, not the whole board: see the rules in `docs/adr/0137`.

### The analyses in this repository

`results/` is demo data: a dashboard that is started from a checkout shows it without a run. The image leaves
the folder out (`.dockerignore`), so the server shows only what its own watcher computed into `/data/results`.

`results/checky` is Checky on its own repository (`config/repos/checky.yaml`). Only the dashboard is parsed,
because the analysis reads Java, TypeScript, Go and PHP and the core is Python. The history, the pull requests and the
decision records cover the whole repository.

`results/` holds one analysis per repository, each run on 2026-11-28 in mode `live` with the decision model
`jev-1.14.0`. The `model` of each run is in `manifest.json`.

- Artemis ran with `config/models.yaml`: `adr.retro`, `judge.finding`, `topic.cluster` and `briefing.today` with
  `claude-sonnet-5-5`, `answer.agent` with `claude-haiku-5-5`. It holds 292 derived decisions: 287 drafts and 5 that
  a reviewer confirmed. 285 name a reason that a pull request or issue states. `triage.change` sorted all 6,292
  changes for it. It has no scanner findings: the machine of this run has no SARIF file, so `import.scan` reports
  the repository as not analysed by a scanner.
- For Kafka and Hadoop the current runs of `judge.finding`, `topic.cluster`, `briefing.today` and `answer.agent`
  (for Kafka also `adr.retro`) were written by `claude-opus-5-5` (`deploy/models.yaml`). Both analyses are older
  than the record of decisions (`docs/adr/0231` to `0235`, `0266` to `0270`): Kafka holds one decision draft and
  Hadoop none. A new run writes them in the new form.

The table counts the current runs, typed questions included.

| Repository | Snapshot before the cutoff (`t0`) | Newest snapshot (`head`) | Snapshots | Runs | Findings at `head` | Tokens in | Tokens out | Cost |
|---|---|---|---|---|---|---|---|---|
| Artemis (`ls1intum/Artemis`) | `93eba08f0530`, 2025-02-28 | `dc9713efd8bf`, 2026-11-28 | 28 | 267 | 154 | 5,314,786 | 366,617 | 0.967 USD |
| Kafka (`apache/kafka`) | `45f932819e9c`, 2025-02-28 | `1eee080cdfbe`, 2026-11-27 | 28 | 234 | 204 | 477,035 | 41,101 | 1.564 USD |
| Hadoop (`apache/hadoop`) | `e5615d89da64`, 2025-02-28 | `429bf2ee95ad`, 2026-11-27 | 27 | 223 | 220 | 372,630 | 33,387 | 1.338 USD |

Artemis has four more snapshots with the full analysis: the commits before and after pull request 13013
(`3c318f8bfe64` and `f159eb7b90e7`), and the relative ones 30 days before the head and the day before it. The other
snapshots are quarter starts and the 13 days before the head, with metrics and drift only. Most of the tokens of
Artemis are the first sort of every change by the decision model, which costs 0.18 USD.

The token use of an analysis is in its `manifest.json`: `usage_analysis` is the sum over the runs the export shows.
`usage`, with `by_thinker` and `by_model`, is everything ever spent on the board, also by runs that a later run
replaced. The boards were run more than once, so the table states the runs that are current, and `usage`
states 8.703 USD (Artemis, of which 6.64 USD built the record of decisions), 2.698 USD (Kafka) and 2.357 USD (Hadoop) in all. Every entry of `runs` has its own tokens, cost
and model. The page "Runs and cost" of the dashboard shows the same numbers, and next to them the source at `head`
in estimated tokens (bytes over four): Checky sends a few percent of what putting every source file into a
model would (`head_source` in the manifest, docs/adr/0264). For Kafka and Hadoop most of the cost are the
judgments and the briefings of the day, written by `claude-opus-5-5`. With Haiku for every thinker an analysis costs
about 0.02 USD (`CHECKY_CLAUDE_MODEL=claude-haiku-5-5`, or the lines in `config/models.yaml`).

## Bonus comparison

For a snapshot pair that spans the cutoff, the bonus page compares change activity before and after
the date. It also compares later changes with a visible AI marker and without a visible marker.
The marker can be an explicit tool credit or a recognised AI bot account in a commit or pull request.
A change without a visible marker may still involve an AI tool.

![Before and after March 2025 on Artemis: changes per month, files per change, changes across modules and changes with a visible AI marker](docs/screenshots/bonus.png)

Each group shows its observed dates. The same-period comparison uses the date range of the group
with a visible AI marker. The 14-day rework share counts only changes with 14 days of follow-up by
the later snapshot. These measures describe observed differences. They establish no cause.

A third comparison needs no marker: thinly reviewed changes after the cutoff against reviewed ones. A pull request
is thinly reviewed when it changed at least 50 lines, at most one person approved it and it drew at most one
inline review comment per 400 changed lines (`review_thin_*` in `config/ranking.yaml`). Only changes with a review
record count: a lone commit or a pull request missing from the cache is in neither group. A series per quarter
shows merged pull requests, changed lines and review comments since `history_since`. The finding `thin_review`
names a module with high fan-in that took many such lines in the year before a snapshot
([ADR 0281](docs/adr/0281-thinly-reviewed-lines-are-placed-per-module-by-fan-in.md),
[ADR 0282](docs/adr/0282-the-bonus-report-compares-thinly-reviewed-changes-and-shows-review-per-quarter.md)).

## Add a repository

Write `config/repos/<name>.yaml`. `config/repos/hadoop.yaml` is the shortest example. The fields:

- `name`, `path` (may use `${CHECKY_REPOS}`), `github` (`owner/name`), `default_ref`, `history_since`, `cutoff`
- `snapshots`: labels with `before: <date>`, `commit: <sha>`, `ref: <ref>` or `days_before_head: <N>`.
  `compare`: the pairs to compare. `quarterly_since` adds a light snapshot at every quarter start, for charts
  over time
- `days_before_head: N` is the last commit before 00:00 UTC of the day of the head commit minus N days. 0 is
  the day before the head (label `prev`), 30 is a month back (label `d30`). `daily_light: 13` adds one light
  snapshot per day before `prev`, with the date as its label. These snapshots move with the head. They are
  compared only through `compare`, so add `[d30, head]` and `[prev, head]` after the first pair
  ([ADR 0251](docs/adr/0251-relative-snapshots-are-counted-back-from-the-day-of-the-head-commit.md))
- `languages` (`java`, `typescript`, `go`, `php`), `source_roots`, `test_patterns`, `generated`, `exclude`
- `modules`: path patterns, first match wins. `{module}` takes one path segment
- optional: `rules` (architecture rules the repository states), `questions` (saved questions), `sarif`
  (scanner result files), `ranking` (other numbers than `config/ranking.yaml`), `limits`, `demo_upstream`
  (the repository a demo steps through, as in `config/repos/artemis-demo.yaml`)

Then clone it to `$CHECKY_REPOS/<name>`, run `checky fetch <name>` and `checky run <name>`.

## Add a source

A new source of events is a file and a feeder ([ADR 0242](docs/adr/0242-a-new-source-is-a-file-in-the-cache-folder-and-a-feeder.md)):
whatever knows the events writes JSON lines into a file of its own in the cache folder of the repository
(`$CHECKY_DATA/github-cache/<repo>/`, whole file, then rename), and one feeder reads that file. `checky watch`
runs the feeder in the next round after the file changed. `docs/thinkers.md` has the steps.

## Add a thinker

One module in `src/checky/thinkers/` with one `Thinker` subclass, and one test module. The runner finds it.
`docs/thinkers.md` is the contract: manifest, frames, run context, the rules of the write gate, models.

## Layout

| Path | Content |
|---|---|
| `src/checky/board`, `runner` | The board (notes, relations, runs, write gate), the thinker contract and the run loop |
| `src/checky/kinds`, `thinkers` | One schema per note kind, one module per feeder or thinker |
| `src/checky/llm` | The one door to the models: off, fake, live, budget and usage log |
| `src/checky/commands` | The commands with a module of their own: `fetch`, `watch`, `ask`, `chat`, `explain`, `review`, `rebuild`, `doctor`, `usage` and the demo |
| `src/checky/export.py`, `views.py`, `retrieve.py` | The export, view specs and queries, finding notes for a question |
| `config` | `repos/` (one file per repository), `ranking.yaml`, `personas.yaml`, `models.yaml` |
| `dashboard`, `results` | The Next.js dashboard, and the export per repository that it reads |
| `docs` | `thinkers.md`, `views.md`, `models.md`, `decisions.md`, and one record per decision in `adr/` |
| `tests` | Tests, and the example repository in `fixtures/build_fixture.py` |
