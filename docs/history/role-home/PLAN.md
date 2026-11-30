# Plan: the briefing of the day, built by a model on top of measured facts

Status: draft for Pat, 2026-11-28. Nothing is built. Branch `t3/role-based-project-overview` on `origin/main` 0534bf9.
History, panel rounds and every checked number are in `MASTER_NOTES.md` next to this file. Mockups are in `mockups/`.

## 1. Goal

The start page of a repository answers the question of a role for today: what is important, why, and what to do. It is composed from what landed on the board, not from a fixed set of tiles. Checky is the main figure and says the first sentence.

Done when, for Artemis, Kafka and Hadoop:
- the CTO page and the Engineer page each show a briefing written from the notes of the newest snapshot and the chosen comparison point;
- every number and every pull request, issue, file or module on the page is found in a note (the write gate refuses the rest);
- a new rule break always leads, whatever the model says;
- the page works on a phone and on a laptop, in the look of main;
- a second `checky run` on the same board asks no model and shows the same page;
- with models off the page falls back to today's briefing instead of being empty.

## 2. Decisions of Pat that this plan follows

- Two roles: CTO and Engineer. The CTO first.
- Comparison point: since the last check, 30 days, Feb 2025, with lines of the last 14 days.
- YAGNI limits extra machinery and rare cases, not features.
- The briefing is dynamic: it depends on what is important for the role now.
- A model reads, weighs, connects and writes. Rules deliver the facts and catch errors. ("Wo AI?", 2026-11-28)
- Operations and an "Operator" role are visible as "coming soon".
- One very large change makes Checky attentive.
- The CTO does not save anything. An open decision is "to raise with your team".
- Fixed skeleton, flat CHECK24 look of main, Checky rendered by the companion (other thread).
- No module network on the briefing.

## 3. Design

Three pieces. The pattern is the one the findings already use: measure, then a model judges, then the gate checks.

### 3.1 `news.facts`: the facts of the day (no model)

One deterministic thinker on the newest snapshot. It writes one note of the new kind `news.facts`. The payload holds:

- `window`: the two commits compared for structure, and the time span for events.
- `figures`: the four fixed key figures (new rule breaks, merged changes, new bug reports, pull requests opened with an AI marker), each with its usual value.
- `candidates`: one entry per thing that happened. Each has a type, its numbers, the usual value it is compared with, a tier, and its `entries`: note id, number, title, labels, link, and a cut text (issue body, pull request body, judgment).

Candidate types in the first version, each read from kinds that exist:

| Type | Reads | Tier |
|---|---|---|
| New break of a written rule | `rule.check` of both snapshots | 1 |
| Structure moved: new dependency between modules, module joined a cycle | `drift.item` of the pair | 1 |
| Very large change | `change`, `finding.ranked` (hotspots it touched), `drift.item` | 2 |
| Pull requests opened with an AI marker | `github.pull_request`, `change.ai_signal` | 3 |
| New bug reports | `github.issue` with the label bug | 3 |
| Open decision draft | `adr` with status proposed | 4 |

The tier is a hint for the model and the guard for tier 1. "Usual" is computed from the 30 days of events before the window; with fewer than 14 days the entry carries no usual value. Everything the page shows must be in this payload, because issues, pull requests, changes and AI markers are not exported on their own.

### 3.2 `briefing.today`: the model reads and writes (one call per role and new input)

One model thinker. Input: the `news.facts` note and the role (its questions from `config/personas.yaml`). One call returns:

- `headline` and `detail`: what Checky says.
- `tiles`: at most three, in the order the model judges right for the role. Each names one or more candidates, a title, up to four evidence rows (text, note id, tag better, same or watch), and one sentence why it is here.
- `usual`: the candidates it leaves in the strip "within the usual range".

What the program does around the call:
- **Gate.** Every number in the text must be in the facts. Every pull request, issue, file and module must be in the pack. Note ids are restricted to the pack by the answer schema. This is the existing check (`check_references`, `check_code_mentions`, `ask_checked` in `model_support.py`): one more ask with the reasons, then refuse.
- **No invented causes.** A sentence that links two candidates may only say that both happened. Cause words ("because", "caused", "due to") are refused unless the change note itself names the issue.
- **Tier 1 leads.** If a tier 1 candidate exists and is not the first tile, the model is asked once more; after that the program puts it first.
- **Mood by rule,** from the lead tile: tier 1 alarmed, tier 2 or 3 attentive, only standing items calm.
- **Same input, no new call.** The input key holds the facts note, the role, the thinker version and the model, as every model thinker does.

The model is the one named in `config/models.yaml` for this thinker; I start with Sonnet, as for the judgments.

### 3.3 The page

`/[repo]` for the CTO draws the `briefing.today` note when it exists, else today's briefing.

- Hero in the header's blue: date and comparison point, headline, detail, one button, the line "Compared / Not covered". Checky's place carries the companion attributes (`data-checky-perch`, `data-checky-mood`).
- Four key figures with fixed labels, hanging over the hero edge.
- Up to three news tiles in one anatomy: type, title, big number with the usual next to it, evidence rows, one link, the reason. Each tile carries `data-checky-target` with its candidate type.
- The card "To raise with your team" in a fixed place; it links to the Decisions page.
- The strip "Within the usual range" with Operations as "coming soon".
- A mark on the page says what a model wrote and what was measured.

### 3.4 Roles and time window

- `config/personas.yaml` and `dashboard/src/lib/persona.ts` get two roles: `cto` and `engineer`. The role menu shows "Operator" as not available yet. The Engineer gets its own briefing (section 4).
- The comparison snapshots are relative to the head commit: `prev` is the last commit before the day of the head commit, plus one of 30 days ago and 13 daily light ones for the lines. This needs a relative date for snapshots in the repo config (today only fixed dates). Feb 2025 is the existing snapshot `t0`. Events use their own timestamps and need no snapshot.

## 4. Features in this plan (all of them, in the order of section 5)

- **CTO briefing** as in section 3.
- **Engineer briefing.** The same two thinkers with the role `engineer`. Its candidates: a new or gone finding, a new use of a module by another module, a changed endpoint, a change in a hotspot, a new rule break. The Engineer chooses a module (the picker exists); the facts and the briefing are then cut to that module. The module map stays near the top, because the jury checks that someone new sees the main modules within minutes.
- **Comparison point** as Pat chose it: since the last check, 30 days, and Feb 2025. The switch changes the key figures, the strip and the briefing. So `news.facts` and `briefing.today` exist once per comparison point (three model calls per role and new head).
- **Lines of the last 14 days** in the key figures and the strip, from daily light snapshots relative to the head, plus a full snapshot of 30 days ago.
- **Trend tile over two years** with a selectable measure and marks for the two restructurings. It has a fixed place under the news.
- **Operations as "coming soon"** as a grey row with the sleeping Checky, and "Operator" in the role menu.
- **Review figure:** the share of pull requests merged without an approval. It needs reviews from GitHub in the fetch and one more figure and candidate type. It answers "do we still see the code we ship" and comes after the pages.
- **Motion with meaning:** a figure that changed counts up, lines draw once, a tile type that is new today slides in, and on a live update the changed tile is marked once.
- **Companion attributes** on the hero and the tiles.

## 4a. Not built, and why (extra machinery and missing data only)

| Not built | Why |
|---|---|
| Rules that link issues to changes by label | Labels match by chance. The model connects what it reads; the gate limits the wording. |
| A decision model before the main call | One call handles the few candidates of a day. |
| A template briefing for runs without a model | The existing briefing is the fallback. |
| The exact previous head in live operation | Old heads are not snapshots. "The day before" is correct and small. |
| A free date as comparison point | Three fixed points cover the questions of the pitch. |
| CI and Operations tiles, Team | No usable data today: CI notes have no branch, there are no logs or alerts. |

## 5. Order of work

| # | Piece | Hours (estimate) |
|---|---|---|
| 0 | PR #16 merged (no edge for comment-only imports), one full run, numbers frozen | by its author, in parallel |
| 1 | Relative snapshots in the config and runner: `prev`, 30 days ago, 13 daily light ones; tests | 1.5 |
| 2 | Kind `news.facts` and its thinker: figures, candidates for both roles, three comparison points; tests on the fixture repo | 4 |
| 3 | Kind `briefing.today` and its thinker: prompt per role, schema, gate, tier guard, model stub, tests | 3 |
| 4 | CTO page: hero, figures with lines, tiles, trend tile, strip with Operations, comparison switch, fallback, phone layout, motion, companion attributes | 4 |
| 5 | Roles: two roles, "Operator" as coming soon | 0.5 |
| 6 | Engineer page: module picker, map, tiles from the Engineer briefing | 2.5 |
| 7 | Review figure: reviews in the GitHub fetch, figure, candidate type | 2 |
| 8 | Run on the three repos with a live model, check each briefing against the notes, screenshots phone and laptop | 2 |

About 20 hours of work by this estimate. The order is the priority: if the time until Sunday 10:00 does not hold everything, the later rows are the ones that are not finished, and I say so when it shows.

Expected size: about 800 lines of Python, 450 lines of tests, 900 lines in the dashboard, 200 lines of config and documentation. One decision record per decision: two roles, facts of the day, briefing by a model with its guards, comparison points and relative snapshots, the pages, the review figure.

## 6. Risks

- **The wording changes between two runs from an empty board.** Facts, figures and the tier 1 guard stay the same; the text can differ. We say so in the demo and do not promise more.
- **PR #16 changes almost every number.** The briefing must be generated after it is merged.
- **PR #13 changes the decision drafts** (new ids, more drafts). The decision candidate picks the draft with the highest confidence, never by id.
- **Live demo:** issues and pull requests are fetched hourly, so only the Git-based candidates move within minutes.
- **A model sentence that reads as blame.** Covered by the cause-word rule; to be checked by hand on the three real briefings.

## 7. Before building

- Pat's go on this plan.
- A review of the plan by the cross-vendor reviewer (Sol), as the project rules ask for a larger change.
- One message to the companion thread: tile targets are candidate types now, and a target can be missing.
