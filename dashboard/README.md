# Checky dashboard

Next.js app that reads the JSON export of `checky run`. It needs no Python, no database and no network.

```sh
pnpm install
pnpm dev:sample        # sample data from ./sample-results, http://localhost:3000
pnpm dev               # real export from ../results
pnpm build && pnpm start
pnpm lint && pnpm typecheck
```

- `CHECKY_RESULTS_DIR` sets the folder with `index.json` (default `../results`).
- The ask server action accepts up to four running questions per repository; a fifth one gets a message to try again. Each one runs in a command of its own and none waits for another one or for the analysis ([ADR 0290](../docs/adr/0290-a-question-never-waits-for-the-analysis.md)). `CHECKY_ASK_MIN_INTERVAL_MS` sets a minimum time between two starts for the same repository in the same server process (default 0: no minimum).
- Navigation: `src/lib/nav.ts` defines the header links. The entry marked `search` (Questions) gets no chip: one asks Checky. It leads to `?desk=history`, his desk with the history, and the footer and the start page list it. The others are chips in the second row. Data access: `src/lib/board.ts`.
- Styling: Tailwind v4 and shadcn/ui. The components are in `src/components/ui`; add one with `pnpm dlx shadcn@latest add <name>`. The tokens are CSS variables in `src/app/globals.css`, used as Tailwind colours (`bg-card`, `text-muted-foreground`). Light and dark theme, switched in the header (`next-themes`). Fonts are Inter and IBM Plex Mono from `src/fonts`.
- Colour rule: blue is for interactive things only (links, buttons, focus). The author of a note is grey for deterministic, amber for LLM, dashed slate for the decision model. Data marks (bars, sparklines, score badges) are navy, `chart-1`.
- View specs: `src/components/views/ViewRenderer.tsx` renders them with the components in `registry.ts`. The query of a block: `src/lib/viewQuery.ts`. It returns the same notes in the same order as `run_query` in `src/checky/views.py` (the contract is `docs/views.md`). A component may draw fewer notes than the query returns and then says so.
- Review: the form has a name, one optional note and the buttons Confirm, Reject and Not architecture (a rejection with `--ground=not_architecture`), plus Take back for a decision with a verdict. Confirm with a note sends the verdict `corrected` with the note as `--reason`. A verdict runs `uv run checky review <repo> <adr id> --verdict=<v> --reviewer=<name> --json` in the repository root, with the environment of Ask. Where `CHECKY_ASK_CMD` ends in `ask`, the same program runs with `review`. The command prints one JSON line per step: recorded, applied, done. The page answers after "recorded" and asks for the page again every 2.5 seconds until the decision has changed. With `CHECKY_REVIEW_APPLY=now` the rest runs in the background, can take minutes and can call a model. Up to six review commands per repository may be under way, they wait for each other on the board. With a login, only an admin gives a verdict. A verdict is shown at once and the analysis behind the decisions does not run with it: the page warns how many reviewed decisions wait, and an admin starts the rest with the button "Apply now" (`checky apply-reviews <repo> --json`), or it runs with the next commit (`docs/adr/0270`).
- Roles: `src/lib/persona.ts` holds the two roles, `cto` and `engineer`, with their questions. The role is the search param `persona`; the default `cto` is left out of the address. The earlier ids `developer`, `newcomer` and `architect` are read as `engineer`. "Operator" in the role menu is a disabled entry marked "soon", not a role. `docs/roles.md` defines the roles.
- Ask: Checky's chat runs `uv run checky ask <repo> <text> --persona <p> --json` in the repository root (`CHECKY_ROOT` sets another folder). `CHECKY_ASK_CMD` replaces `uv run checky ask`, for example `CHECKY_ASK_CMD="node dashboard/scripts/fake-ask.mjs"` for a test without a model. See "Ask" below for the environment.
- Sample data: `sample-results/sample-b` holds drift, decisions, questions and the cohort report. `node scripts/make-sample-b.mjs` writes it again.
- Triage: on a finding page an admin either creates a GitHub issue or dismisses the finding. "Create issue" opens GitHub's issue form filled with the finding; the developer submits it with their own account. The body ends with a hidden `<!-- checky-finding: <key> -->` marker, and the dashboard links every open issue with that marker on the finding page and in the lists (`src/lib/triage.ts`, cached for a minute). Set `GITHUB_TOKEN` (read access is enough) for private repositories and for more than 60 GitHub requests per hour. Dismissals are kept by finding key, so they hold for the same finding in later snapshots, in `CHECKY_TRIAGE_FILE` (default `triage.json` in `dashboard/`), outside the export, which every run replaces.
- Mascot: `/checky` shows all drawings. The default is one constant in `src/lib/mascot.ts`.
- Companion: one Checky on every page. The code is in `src/components/checky/` (`Companion.tsx`, mounted in `src/app/layout.tsx`), his lines are in `src/lib/checkyLines.ts`, and the line per page is in `src/lib/checkyGuide.ts`. See "Checky, the companion" below.

## Views

| Address | Shows |
|---|---|
| `/<repo>` | The briefing of the day for the role (`briefing.today` on `news.facts`): what Checky says, the key figures, the verdict ledger ("Is the project better than before?" from the `verdict.balance` note of t0..head: the answer, the counts and one row per measure that opens the findings behind its count; the same for both roles, and absent when the export has no such note), up to three tiles of news, then a strip in three parts: the news beside the tiles (measured as unusual, no tile), what stayed within the usual range, and the structure lines of the last 14 days. The strip splits the candidates by the flag `unusual` of the facts (`besideTiles` in `lib/today.ts`); `usual` and `left_out` of the briefing are not read. The page names a comparison by its switch name ("Since Thursday", "30 days", "Feb 2025") and a time by its day ("Thursday 26 Nov 2026", from `window.from_day` and `to_day`); no text it builds uses the label of a snapshot (text from notes is shown as written). The CTO also gets the open decision draft, the map of changes (the tile of the smaller modules holds at most 15 percent and comes last, bottom right) and the trend (each restructuring a band with a short label and its full title on hover and focus). The Engineer also gets the module map with the module picker, the file chart and, with a module chosen, who depends on it. Search params: `since` (label of the comparison snapshot: `prev`, `d30`, `t0`; default the first one that has a briefing for the role), `trend` (`dependencies`, `file-cycles`, `modules`, `files`), and for the Engineer `module` (cuts the tiles and the strip to the entries that name the module, with every change of the module graph read from the drift items of the pair; text and numbers stay those of the repository) and `view` (`matrix` shows who uses whom in the place of the map). Without a briefing of the day for the chosen comparison: the verdict ledger, then the earlier briefing of the role (what to fix first, then trend, modules or the map), with the comparison switch above it when another comparison has a briefing of the day. Without any briefing: the overview. Test: `node --conditions=react-server --test scripts/today.test.mjs`, `pnpm test:verdict`. |
| `/<repo>/map` | The module graph of one snapshot. Search params: `snapshot`, `highlight` (names, comma separated), `select`, `edge` (`a->b`), `cycles=1`, `min`, `group`, `q`. |
| `/<repo>/map/<module>` | One module: neighbours, file dependencies in path order, metrics, findings. |
| `/<repo>/findings` | The ranked findings of a snapshot: every finding as a dot on the score axis, then the chosen slice as cards, 50 per page, and what changed against the earlier snapshot of the comparison. A dot opens its finding, and a drag across the chart picks a score range. Search params: `snapshot`, `band` (`medium`, `high` or `very-high`: that band and above), `score` (`0.20..0.45`, both ends included; it replaces `band`), `detector`, `category`, `module`, `new` (`1`: only findings new since the earlier snapshot), `page`. |
| `/<repo>/findings/<id>` | One finding from the statement down to the lines of code. `<id>` is the id of the ranked note or of the candidate. |
| `/<repo>/drift` | What differs between two snapshots: a ribbon over all snapshots with two handles to pick the period, the largest differences as before and after, whether they were planned, then the module graph with the changes, all items by type, the API surface and the repo metrics at every snapshot with the changepoints. Search params: `pair` (the label of an exported pair, or `<from>..<to>` with two snapshot labels: without an exported pair for them the steps in between are added up), `graph` (`changes` or `all`), `show` (id of the group that lists all its items: `better`, `worse`, `usages`, `removed`, `weights`, `targets`, `cycles`, `metrics`, `hotspots`, `api` for all modules of the endpoint table), `api` (module whose endpoints are listed). |
| `/<repo>/adrs` | Three figures (rule violations at head, rules kept, drafts to review), the history: a time line and one row per decision that opens to its sources, why and consequences, with a button to its page ("Review" for a draft when the viewer may review); restated and rejected drafts folded below, search and sort above 8 decisions. Then the rules, one row each with a bar per snapshot, and drift against decisions when there is some (`docs/adr/0292`). How the decisions come to be and what a verdict does: `docs/decisions.md`. |
| `/<repo>/adrs/<id>` | One decision: what was decided, what it was written from, why and what follows, and beside it the review form for a draft, then the previous and the next draft. |
| `/<repo>/ask` | No page of its own any more: it redirects into Checky's desk ([ADR 0315](../docs/adr/0315-checky-s-desk-replaces-the-ask-page.md)). With `answer` to `/<repo>?answer=<id>`, without to `/<repo>?desk=history`. The persona stays. On every page of a repository, `?answer=<id>` opens the desk with that answer (no model) and `?desk=history` with the list of questions; closing the desk takes both out of the address. |
| `/<repo>/bonus` | The time before and after the cutoff date, changes with and without a visible AI marker, and the review of merged pull requests per quarter with thinly reviewed changes against the rest (no marker needed), from the `cohort.report` note of the pair that spans the cutoff. Without review data in the export the review section says how to fetch it. |
| `/<repo>/topics` | The topics with their member notes. |
| `/<repo>/runs` | The state of the system: what runs right now with a progress bar, the head that was analysed, what is open and why, and the pipeline of the thinkers as a graph. The graph has one column per level, the first inputs (git clone, GitHub cache, a question of a user) on the left, and in every thinker card one dot per snapshot or step for the last attempt and the kinds it writes with their note counts. Pointing at a thinker shows who feeds it and who reads from it, a click shows its runs. "Replay the last round" plays the last round from the recorded times, not to scale. An admin starts a round with "Run now" (`checky watch <repo> --once`: fetch, then run what has new input). The page names no thinker, level or kind. The pipeline comes from `checky catalog --pipeline`, which the server runs once and keeps until it restarts, so a deploy with a new thinker shows it at once. The state of each thinker comes from the export. When the command cannot run, the page takes `thinkers`, `levels` and `sources` of `manifest.json`. A new thinker needs no change here ([ADR 0294](../docs/adr/0294-the-runs-page-shows-the-state-of-the-system-from-the-catalogue-in-the-export-and-a-status-file.md)). On a narrow screen the graph is a list per level. A repository without a run gets the same graph with every thinker as never ran, the live strip and "Run now", so its first round can be followed. Without the command and without a catalogue in the export, a notice takes the place of the graph. An admin also gets "Rebuild from zero" (`checky rebuild <repo>`: the board is set aside and everything is computed again) and "Switch back" for every board that was set aside (`checky restore <repo> <id>`), each with a question before it starts. Below them the page shows the last command it started, how it ended and what it printed. The same lines are in the log of the server and in `<results>/<repo>.command.log` ([ADR 0293](../docs/adr/0293-a-rebuild-sets-the-board-aside-and-a-restore-switches-back.md)). |
| `/<repo>/runs/cost` | What every round and every run cost: the budget per provider, one row per round (a `checky run`, a round of the watcher, a question, a review) with its runs, every run with its time, model, tokens and cost (sort by a column, filter by thinker, frame, model, status or day), and the sums per thinker and per model. Runs from before rounds were recorded are grouped by day. |
| `/api/<repo>/status` | What a round does right now, as server-sent events (`text/event-stream`): the status file `<results>/<repo>.status.json` that the runner writes while it works, sent on connect and after every change, `null` when there is none. A comment line every 15 seconds keeps the connection, and the header `X-Accel-Buffering: no` makes nginx pass each event on at once. It holds no error text, so every login may read it. |
| `/api/<repo>/stamp` | When the export was written (`generated_at` of the manifest), as JSON. An open page asks every 30 seconds and loads its data again after a change. |
| `/api/<repo>/questions` | The history of Checky's desk, as JSON: the saved questions and the viewer's own, newest first, each with its persona, its time and the id and title of its current answer. It reads the export (`askedQuestions`, cut to what the login may see) and the answers of this server process that are not exported yet. A route, not a server action, so the list does not wait behind a running question. |
| `/api/<repo>/checky?persona=` | What the bubble of the companion offers, as JSON and read-only: whether this login may ask, whether the start page shows a briefing, the finding the briefing names first, up to three saved questions with the ids of their answers, and the stops of the tour. Status 404: unknown repository. |
| `/api/<repo>/edge?src=&dst=&graph=&snapshot=` | One module edge with its sample references, as JSON. `graph` is the id of the graph note the map was drawn from. Status 400: `graph` is not a note id (`n_` and 16 hex characters). Status 409: the snapshot has another graph note now. |

The building blocks are in `src/components/views/`: `ModuleMap`, `GraphFocus`, `FindingList`, and the pieces they share. The joins behind them are in `src/lib/graph.ts` and `src/lib/findings.ts`.

## Checky, the companion

`Companion` in the root layout draws one Checky for all pages ([ADR 0261](../docs/adr/0261-checky-is-one-companion-in-the-root-layout-and-a-page-offers-him-a-place.md)). A page tells him where to stand and where to lead with attributes. Without JavaScript they change nothing.

- `data-checky-perch`: a place for Checky. He stands at the first visible one of the page and takes its size. Without one he is in the dock at the bottom right, or behind the headline (`main h1`) after he led to the page.
- `data-checky-mood`: the mood he shows at that place: `calm`, `attentive`, `alarmed`, `happy`, or a page mood such as `sleepy`, `confused`, `oops`, `waving`. The prop `perch` of `Mascot` sets the place and the mood.
- `data-checky-go` on a link or button: a lead. On a click Checky walks to the control and presses it, then the click goes through.
- `data-checky-go="<name>"`: with a target of that name on the same page he walks to the target, and nothing navigates.
- `data-checky-target="<name>"`: a target. He stands inside its top right corner.
- `data-checky-say` on a target: the line he says there.
- `data-checky-nav="<id>"`: marks a navigation chip, so he finds it. `MainNav` sets it.
- `data-checky-home`: his seat next to the logo in the top bar. There is no Ask field: a click on Checky opens his chat.
- `data-checky-desk-seat`: his seat in the header of his desk (`CheckyDesk.tsx`). While the desk is open he glides there and takes its size, and nothing on the page moves him; when it closes he glides home. Without an answer yet a click on him opens the small chat bubble; with one, the desk.

The companion sets `data-checky="on"` on `<html>` while it runs, `data-checky-extra` on a place that is not his home, and `data-checky-pressed` on a control while he presses it. How he leads and asks: [ADR 0262](../docs/adr/0262-checky-leads-by-pressing-the-real-controls-and-a-question-to-him-runs-the-existing-ask-action.md). A new line is a variant in `src/lib/checkyLines.ts`, and it states no fact about the code ([ADR 0263](../docs/adr/0263-checky-speaks-in-character-lines-and-fact-lines-and-at-most-once-per-page-unasked.md)).

## Ask

Checky's chat starts the Python command on the machine of the server. The command writes the question to the board, runs `answer.agent` for it, writes the export again and prints one JSON object. While another command holds the board (a round of the watcher, a run, a review, or another question that writes the export), the command does not wait and skips the export; a later export holds the answer, and the next round of the watcher writes one. The desk shows the answer from that output, and after a reload from the export once an export holds it.

The command gets the environment of the server. Set these variables where you start the dashboard:

| Variable | Meaning | Default |
|---|---|---|
| `CHECKY_RESULTS_DIR` | Folder of the export. The dashboard reads it, and the command writes the new export into it. The page always passes the folder it reads itself, as an absolute path. | `../results` |
| `CHECKY_DATA` | Data folder of the Python side: boards, clones, caches. | `<repository root>/.checky` |
| `CHECKY_BOARDS` | Folder with `<repo>.sqlite`. The board must be the one the export was written from. | `<CHECKY_DATA>/boards` |
| `CHECKY_REPOS` | Folder with the clones. The command reads the clone to resolve the snapshots. | `<CHECKY_DATA>/repos` |
| `CHECKY_LLM_MODE` | `off`, `fake` or `live`. The page adds no `--llm` option, so this variable decides. Without it the command uses a model when a key is set. | live with a key, else off |
| `CHECKY_ROOT` | Repository root, where `uv run checky` works. | the folder above `dashboard/` |
| `CHECKY_ASK_CMD` | Replaces `uv run checky ask`. | |

A relative path in `CHECKY_RESULTS_DIR`, `CHECKY_DATA`, `CHECKY_BOARDS`, `CHECKY_REPOS` or `CHECKY_CONFIG` is relative to `dashboard/`. The page turns it into an absolute path before it starts the command, because the command runs in the repository root.

A test without a paid model call:

```sh
CHECKY_RESULTS_DIR=/path/to/results CHECKY_BOARDS=/path/to/boards CHECKY_REPOS=/path/to/repos CHECKY_LLM_MODE=fake pnpm start
```

`fake` gives stand-in answers: the blocks are real notes of the board, the choice of the blocks is not a model's.

## Sample data

`sample-results/sample/` is written by `pnpm sample` (`scripts/build-sample.mjs`). The script has a fixed seed, so it writes the same files in every run. Change the script, run it, and check in the files.

## Ask regression tests

After `pnpm build`, run `pnpm exec node --experimental-strip-types --test scripts/test-ask.mjs`. The tests start a local server on a temporary copy of the sample export.
