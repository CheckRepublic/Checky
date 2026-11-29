# Writing a thinker

A thinker gets notes and gives back notes and relations. It never writes to the board
itself, knows no other thinker and keeps no state outside the board. Feeders are thinkers
without input notes: they read an outside source.

## Files

- One module per thinker: `src/checky/thinkers/<id with underscores>.py` (`detector.rules` lives in `detector_rules.py`).
  The runner finds every `Thinker` subclass in that package. There is no list to edit.
- One test module per thinker: `tests/thinkers/test_<same name>.py`.
- Payload schemas: `src/checky/kinds/stage<N>.py`. Fields named there are the contract. Extra fields are allowed.
- Extra CLI commands: a module in `src/checky/commands/` with a function `register(app)`.

## Manifest

```python
from checky.board.model import subject
from checky.runner.manifest import Thinker, needs, optional

class DetectorStructure(Thinker):
    id = "detector.structure"
    version = "1.0.0"          # a new version counts as a new input: the thinker runs again (see below)
    type = "deterministic"     # feeder | deterministic | decision_model | llm
    level = 2                  # E0 observation, E1 model, E2 signal, E3 insight, E4 topic
    stage = 2                  # build stage 1..5
    frame = "snapshot"         # repo | snapshot | pair
    consumes = needs("code.dependency_graph", "metric.value") + optional("drift.item")
    produces = ("finding.candidate",)

    def run(self, ctx):
        graph = ctx.one("code.dependency_graph")
        ...
        note = ctx.emit(ctx.note("finding.candidate", summary, [subject("module", "billing")], payload,
                                 finding_key="cycle.module:billing|orders"))
        ctx.relate(note, graph, "evidence", selector="billing->orders")
```

A consumed kind sees every note of that kind the frame can see, unless its scope narrows it (`docs/adr/0330`).
`own("repo.snapshot")` gives a snapshot run only the note whose `payload.commit` is its commit, and a pair run
the notes of its two commits. `Consumes("git.commit", optional=True, scope="history")` gives a snapshot run
only the commits authored up to its commit date and the ancestors of its commit. The runner leaves the other
notes out of the input set and out of `ctx.inputs` alike, so a new head commit is no new input for an older
snapshot. Narrow a kind only when the code shows that the notes left out cannot change what the thinker
writes, and say why next to the manifest. The runner reads the notes of an input kind when the fingerprint or
the run first asks for them: a run it skips for an input set it has seen reads only ids. A fingerprint that
needs only ids takes them from `ctx.board.note_ids(kind, frames)`.

A run may take `timeout_seconds` (default `CHECKY_THINKER_TIMEOUT_SECONDS`, else 30 minutes). A run past it ends
as failed with the reason "timed out after ..., the time limit of <thinker>", what it emitted is dropped, and the
round goes on with the other thinkers. A model thinker that has output by then ends as partial and keeps it, as
after a stop by a signal: the next round asks only for the rest (`docs/adr/0345`). A thinker that reads the
whole history (`triage.change`, `adr.retro`) sets
three hours. The limit is a signal: it holds where the runner runs in the main thread of a Unix process.

A thinker that reads no note kind names what it reads instead: `sources = ("git clone",)`. The export passes
these on, and the page "Runs and cost" draws them as the first inputs of the pipeline. A test fails for a
thinker without input kinds and without `sources`. A long run may say how far it is with
`ctx.progress(done, total)`: the page shows it while the run is under way, and it changes nothing else.

## Frames

A run has a frame. `repo`: once per repository, sees every note. `snapshot`: once per configured
snapshot (`t0`, `head`), sees the notes of that snapshot, of the repo frame, and of pairs that end
at it. `pair`: once per pair of snapshots (`t0..head`), sees both snapshots, the pair and the repo frame.

`ctx.frame` has `type`, `key`, `label`, `commit`, `date`, and for pairs `commit_from`, `date_from`,
`label_from`, `label_to`. Notes of the earlier snapshot of a pair: `ctx.inputs(kind, frame=f"snap:{ctx.frame.commit_from[:12]}")`.
A pair run starts when one of the two snapshots has the required kind. The thinker writes nothing for a part
that only one snapshot has, and names that snapshot with `ctx.log`.

`news.facts` is a pair thinker without a model (`docs/adr/0252`). It writes one note for every key pair that
ends at the newest snapshot, and nothing for any other pair: its fingerprint is `False` there, as in
`import_scan.py`. The note holds what happened between the two snapshots, measured: five key figures, the
candidates for the briefing with their tier, and the lines of the last 14 days. It uses two clocks. Facts
about the code (rule breaks, structure, findings, endpoints) compare the two commits. Issues, pull requests
and merged changes carry their own time, and the span of these events runs from the date of the earlier commit
to the date of the later commit, never to a clock of the machine. An event after the later commit counts with
the next commit, so a new issue between two commits gives no new note and no new briefing. The window names
its two days with the weekday ("Thursday 26 Nov 2026"). "Usual" is the same count before the span, and the
limits for "unusual" are constants at the top of the module, each with its reason. Single findings are named
as new or gone only for detectors below the cap they ran with at both snapshots (`ctx.finding_caps`), and for
`detector.rules` per rule. The points of the lines come from the daily
snapshots, which a pair does not see: the thinker reads them with `ctx.board.notes(kind, frames=[...])` and
puts their ids into its fingerprint. Its sources are the rule checks and the notes its entries name, fewer
than 50, so the export keeps every link. Two more payload fields are data for two charts of the page:
`landed` has one entry per module at the newer snapshot (lines of code, merged changes of the span, and the
candidate types `rule-break` and `structure` that name the module and did not get better), and `files` has
the 300 files with the highest hotspot value plus every file of a ranked hotspot finding (commits of twelve
months, functions plus decision points under the key `complexity`, hotspot rank, touched by a change of the
span). No sentence is built from them.
`briefing.today` does not send them to its model, and their numbers are not numbers its text may state.

`insights.facts` is a pair thinker without a model beside it (`docs/adr/0326`): one note for every key pair
that ends at the newest snapshot, with the chart data of the page "Insights" that a view cannot count from
the export. The export holds a change only when another note points to it, so merges are counted here, where
`ctx.inputs("change")` gives all of them. Its window is the one of `news.facts`, and a test holds the two
counts of merged changes against each other. The field `by_module` lists for every module its newest 30
merged changes of the window, for the panel of the module a reader chose on the page (`docs/adr/0334`). The field `widest` has the six merged changes of the window that
reach the most modules of the newest snapshot. A merge changed a module when the change names it. A module
imports a changed file when one of its production files imports a file the merge changed, by the file edges
of the dependency graph of the newest snapshot. Each row carries the warning signs the briefing measures
(large change, merged without an approval, changed a hotspot file, AI marker); a kind that is not measured
for the window is not listed. The field `areas` is about the whole history up to the newest snapshot and is the
same in the note of every comparison: per area (a module, with the server and the client part of a module
folded into one) and per month from January 2025, the share of the person with the most merges of that month
among the merges of the area. A month with fewer than three merges states no share. "Recent" is the last four
months everywhere: the top author of an area is the one person with the most merges in them. The author of a
merge is the login of the author of its pull request, else the first author of the change, and bots are left
out. The labels "one person" and "team" come from the CODEOWNERS file of the newest snapshot. Logins and names
are read to count and never written: the note holds shares, counts and booleans, as `team.harmony` does
(`docs/adr/0314`), and with fewer than three people it holds no area chart.

Four more thinkers without a model write facts for views that the export cannot count (`docs/adr/0340`).
`module.facts` (snapshot frame, `docs/adr/0341`) writes per module the share of files with a test, the share
of the top author, bug fixes and thin reviews in the 365 days before the snapshot, and the pairs of modules that
change together. `work.facts` (repo frame, `docs/adr/0337`) writes the kinds of merged work per month, the
changes with an AI marker per tool and the bug backlog per month. `flow.facts` (repo frame, `docs/adr/0338`)
writes each reviewed pull request of the last twelve months as a point without identity and the time from merge
to release per quarter. `drift.cause` (pair frame, `docs/adr/0339`) runs `git blame` on the import lines of
new usages and changed edges and names the change that introduced them. All four hold counts, shares and change
ids only, no name or login.

`verdict.balance` is a pair thinker without a model too (`docs/adr/0272`). It answers "is the project better
than before?" for one pair only: the key pair that spans the cutoff and ends at the newest snapshot. Every
other pair gets a fingerprint of `False`. The note is a ledger of five rows, each "lower is better": rule
violations, hotspots without a test and duplicated lines per 1,000 lines of code, the share of modules inside a
cycle, and the median files per change before and after the cutoff. Dividing by the lines of the same
snapshot keeps growth from reading as decay. Rule violations come from `rule.check`, never from findings,
because findings are capped. A count of findings at the cap is a lower bound (`at_least`), and the row keeps
its status only when that bound sits on the worse side. A row whose source one snapshot lacks is
`not_measured` with a reason, and the log names it. So is the median when a period has fewer than
`verdict.min_changes` merged changes. A worse row carries the `drift.verdict` notes of its drift items. These
verdicts are the only part a model wrote: `classify.drift` asked the decision model, and `intended` means the
model read in a change that the difference was wanted. `worse_with_decision` is the number of worse rows with
at least one verdict `intended`. Every count, status and the headline are deterministic. The headline is a
count of rows, and the band of "unchanged" is `verdict.same_band` in `config/ranking.yaml`. The sources are the
repo metrics and then one note of each row in turn up to 50, so every measured row keeps a trace in the export.

## Run context

| Call | Meaning |
|---|---|
| `ctx.inputs(kind, frame=None)` | current notes of a consumed kind, sorted by id |
| `ctx.one(kind)` | the single note of a kind for this snapshot: from the snapshot's frame, or a repo-frame note whose `payload.commit` is the snapshot commit |
| `ctx.attachment(note)` | the large structure of a note (dependency graph, symbol table) |
| `ctx.note(kind, summary, subject, payload, **fields)` | build a note, `valid_from` defaults to the frame's commit date |
| `ctx.emit(note, sources=None, pack=None)` | hand a note to the write gate, returns it with its id, or `None` when the schema check failed |
| `ctx.relate(src, dst, type, selector="", confidence=None)` | add a relation |
| `ctx.keep(note)` | carry one of the thinker's own earlier notes over unchanged, so it stays current without new work |
| `ctx.reject(what, reason)` | record something the thinker refused itself |
| `ctx.read_file(path, commit=None)` / `ctx.git` | file content and Git access without a checkout |
| `ctx.repo` | the repo configuration (`module_of(path)`, `role_of(path)`, `limit(key, default)`) |
| `ctx.settings["ranking"]` | `config/ranking.yaml` merged with the repo override |
| `ctx.board` | read-only lookups: `get`, `get_many`, `notes`, `note_ids`, `search`, `outgoing`, `incoming`. `outgoing` and `incoming` give the relations of current runs. `current_only=False` adds those of replaced runs, `models=ctx.models.identity` keeps only what runs with these models stated |
| `ctx.models.claude(...)` / `ctx.models.jev(...)` | the only way to call a model, see below |
| `ctx.models.jev_ahead([(state, questions), ...])` | send the requests of the run to the decision model at the same time, before the loop that asks them one by one with `jev`. The loop stays as it is: each `jev` call gets its answer, or raises what its request raised |
| `ctx.log(text)` | a progress line |
| `ctx.progress(done, total)` | how far a long run is, for the page that follows a run under way |

## Rules the gate and the runner enforce

- Every note needs a one-sentence `summary`, a non-empty `subject` and a payload that matches its schema.
- From E1 on a note needs a `derived_from` relation. `emit` adds it from `sources`, or from the inputs
  of the run when `sources` is not given (input kinds with more than 50 notes only when named).
- Only E0 notes carry a `locator` (commit, path, start, end, url).
- A `finding.candidate` needs a `finding_key`: `<detector>:<subject refs sorted and joined with |>`.
- Ids are content hashes. The same input must give the same notes: sort everything, no clocks, no random numbers.
- Large structures are one note with an `attachment`, not one note per element.
- A view shows the current notes: the output of the selected run per thinker and frame. That is the last
  completed or partial run, or an earlier completed one whose input set came back. A thinker that works item by item re-emits or
  keeps (`ctx.keep`) what is still valid, otherwise it drops out. Relations follow the same rule: reads see
  only relations a current run stated, so a thinker states its relations again in every run.
- A kept note takes along the relations the last run of the same thinker that held it stated to or from it. A relation
  between notes of other thinkers is current only while the thinker that stated it states it again
  (`relate.adr` does this for pairs it does not ask about again).
- A thinker reads events like every other kind: the current notes are the output of the current run of their
  feeder. It must not rely on a note of an earlier run still being there.
- The frame is part of the note id: the same statement about two snapshots is two notes.
- The kinds a thinker reads and writes must not form a cycle. `uv run checky catalog` checks this.

## A feeder for a new source

A new source of events needs no change to the runner (`docs/adr/0242`):

1. Whatever knows the events writes JSON lines into a file of its own in `ctx.repo.cache_path()`: the whole
   file into a temp file, then a rename. One file per writer, so no two writers share a file.
2. A feeder (`type = "feeder"`, `frame = "repo"`) reads the file and emits one note per line, of a kind of
   its own with a schema in `src/checky/kinds/`.
3. Its `fingerprint` is `hash_files([...])` over the file, as in `feed_github.py`. A changed file is a new
   input set, so the next `checky run` or the next round of `checky watch` runs the feeder, and then every
   thinker that reads the kind.
4. A missing file is no error: the feeder logs it and emits nothing.
5. It names what it reads in `sources`, for example `("deploy log",)`: the pipeline of the page "Runs and cost"
   starts there.

`feed.pull_review` (`reviews.jsonl`, kind `github.review`) is one such feeder next to `feed.github`. It has a file of
its own because the notes of `feed.github` feed model thinkers: a new field there would run them again
(`docs/adr/0280`).

`feed.discussion` (`discussions.jsonl`) is another (`docs/adr/0313`). It writes `github.discussion`, one per merged
pull request with counts of comments, reactions and emoji, and `github.comment` for a sample of the comments of
people: the cleaned text, without author and without reactions, so a new reaction asks no model again. The sample of
a quarter is the comments with the smallest hash of their id, so a new comment leaves past quarters as they were.
`tone.comment` asks the decision model the tone of each sampled comment, and `team.harmony` counts both with the
review records into one note per repository: signals per quarter at team level, no login, no row per person
(`docs/adr/0314`). On top of the neutral signals it writes four themes (review spread, review depth, flow, tone),
each a reading by fixed rules with a flag `look | good | none`, a sentence with the figures and, for `look`, a
question about the practice, and a `headline` that counts the flags. The comment kinds and `comment.tone` are in `NEVER_EXPORTED` of `export.py` and in
`EXCLUDED_KINDS` of `retrieve.py`: no relation leads the export or `checky ask` to their text. A new kind that holds
text people wrote, or who wrote it, belongs in both lists.

## Subjects

| type | ref |
|---|---|
| `repo` | repo name from the configuration |
| `module` | module name as `ctx.repo.module_of(path)` returns it |
| `file` | path relative to the repo root |
| `symbol` | `<path>#<name>` |
| `commit` | full sha |
| `pr` / `issue` | the number as text |
| `person` | author name for commits, GitHub login for pull requests and issues. `feed.git` writes no `person` subject: the name is in `payload.author_name` |
| `persona` | persona id: `cto` or `engineer` (`docs/roles.md`) |
| `rule` / `adr` | rule id / adr id |

## Models

Model thinkers have `type = "decision_model"` or `"llm"` and call `ctx.models`. Every call takes a
`fake` function that returns a valid, deterministic answer built from the input. Tests and runs without a
key use it (`CHECKY_LLM_MODE=fake`).

A model thinker also sets `model_use`: one or two plain sentences, about 25 words, on what the model does there
and why a rule cannot do that job. It starts with the verb ("Drafts ...", "Answers ..."): the page shows it next
to the thinker chip, which already says LLM or decision model. The export writes it into the thinker catalogue
of the manifest, and the Runs page lists it next to the tokens sent (`docs/adr/0264`). A test fails for a model thinker without it, and for a feeder or a
deterministic thinker with it.

One rule for every model thinker, when a call does not give an answer:

- `ModelRefused` (this answer is not usable) may be caught per item. Record the item with `ctx.reject` and go on.
  What the refused call cost is already counted in the run.
- `ModelUnavailable` (the service cannot be used) and `BudgetExceeded` (a spending limit or the token budget of
  the thinker is reached) must not be caught. They end the run. The runner then submits what the thinker emitted
  and kept up to that point, so paid answers are not lost. For this to be safe, emit a note together with its
  relations before the next model call: at every model call, what was emitted so far must be complete by itself.
- The runner records such a run, and every run of a model thinker with a refused answer, item, note or relation
  (anything in the `rejected` list of the run), with the status `partial`. The output of a partial run is current
  like that of a `done` run, but its input set does not count as processed. The next `checky run` runs the
  thinker again with the same input. So a model thinker that works item by item needs the keep rule below: it then
  keeps what it has and asks only for what is missing. One invocation tries a run once. In `checky watch` such a
  run is tried again when its input changes, after 10 minutes when a stop or an error ended it, and only with new
  input when it misses refused answers only. A skipped or failed run writes no export (docs/adr/0297).
- Keep first, then ask. A run that stops early shows only what it emitted and kept up to that point. So a model
  thinker keeps every earlier output that is still valid before its first model call, for all its items, and
  only then asks for the missing ones. A loop that keeps and asks item by item loses the answer of item three
  when the service fails at item two. The runner cannot do this for the thinker: it does not know which of the
  earlier notes still hold for the inputs of this run.
- A run that was stopped before it emitted or kept anything is `skipped`. What an earlier run wrote stays current.
  It is tried again at the next invocation too.
- A stop by a signal (SIGTERM, Ctrl+C) ends the run like `ModelUnavailable`: what a model thinker emitted and kept
  is submitted and the run is `partial`. A deterministic thinker's run is `skipped`. Then the process stops
  (docs/adr/0308).

A thinker that can write a part of its output without a model writes that part first. In mode `off` the first
model call then ends the run, and the part without a model is on the board (status `partial`, with the reason
in `error`).

A model never changes the set or the order of the findings. Its notes stand next to them.

For a note with model-written text, or with a payload field that cites notes (`citation_fields` of the kind:
`judgment.evidence`, `drift.verdict.basis`, `adr.sources`, `topic.members`), pass the evidence pack:
`ctx.emit(note, sources=[...], pack=[notes sent to the model])`.
The gate then checks that every cited note is in the pack, every quote appears word for word in the cited
note, and every pull request, issue, commit hash and back-ticked name in the text is in the pack, by type:
"PR #12" must be a pull request of the pack, "#12" a pull request or an issue, a hash a known commit, and a
back-ticked name must stand in the text of a pack note other than a pull request, issue or commit body.
A note that cites anything without a pack is refused.
A note that fails is refused and listed in the run record. The finding stays, with its facts.

The gate checks after `run` has returned, so it cannot ask the model again. A thinker that wants a second
answer checks first, with the functions of the gate: `model_support.gate_problem(pack, texts, cited)` returns
the reason the gate would refuse for, and `model_support.ask_checked(ask, check, advice)` asks once more with
that reason. Put the ids a model may name into the answer schema of the call (`model_support.id_enum(pack)`),
so structured output cannot name another note. A thinker whose answers quote from notes sends each note with
`model_support.quote_entry`: `quotable` holds the only texts a quote may be copied from, `payload` the fields
as data, and `pointers` navigation data that is no text of the note (`judge.finding`).

The code of a thinker is part of its input set: the runner hashes the source of its module and of every module of
`checky.thinkers` that module uses (`manifest.source_hash`). A thinker whose code changed runs again without a new
`version`. Two things still need one: a change outside `checky.thinkers` that alters results, and a model thinker
that shall ask again for notes it would keep, because `input_key` holds the version and not the code.
`tests/test_fingerprints.py` checks that every ranking setting and repo limit a thinker reads while it runs is in
its `fingerprint`. A setting that is no input gets a line with its reason in `NO_INPUT` there.

A model thinker that works item by item must not pay twice for the same input. `checky.thinkers.model_support`
has the helpers: `input_key(ctx, notes)` hashes the thinker, its version, `ctx.models.identity` (the mode and the
models this thinker gets) and the ids of the input notes. Pass `sent=` when the request holds more than the notes,
for example data from relations: the key then covers what was sent. `earlier(ctx, anchor, key)` finds a note the thinker already derived
from `anchor` with that key, also in a replaced run. Keep such a note with `ctx.keep` instead of calling the model.
A thinker that writes relations only reads its earlier answers with `models=ctx.models.identity` (`relate.adr`).

An answer that gives no note must be remembered too, or the same input is paid again in the next run. `adr.retro`
writes a marker note per asked occasion (`adr.occasion`) with the `input_key`, after the notes of the answer.

The tokens one run may use are `budget_tokens` of the thinker. A thinker whose budget is a setting overrides
`token_budget(ctx)` (`adr.retro`: the limit `adr_budget_tokens`). When the budget ends the run is partial and the next
run goes on, so a budget is no part of the fingerprint.

`news.facts` also reads `team.harmony`: the themes that carry a flag are one standing candidate of the type `team`,
for the `cto` alone, in the fixed words of that note (`docs/adr/0329`). No entry names the note, because it
changes with every merged pull request and the facts must not. `briefing.today` lets the model choose whether
the team gets a tile and builds that tile itself (`team_tile`): no model words a sentence about how people work
together.

`briefing.today` reads the `news.facts` note of a comparison and writes the briefing of one role (`cto`,
`engineer`), one call per role and comparison (`docs/adr/0253`). The model chooses and orders up to three tiles
from the candidates of the facts and writes the headline and the detail. The findings and their ranking stay as
they are. The program checks more than the gate does, and asks
once more with the reason before it refuses the answer of that role: every number with two or more digits must be
a number of the pack (by value), every date a date of the pack (the day and the hour of a stored time are no
counts, and a clock time such as "10:00" alone is read as two numbers), a text states no cause unless one change
note links the pull request and the issue it names (the list of cause words is in `docs/adr/0253`; "after",
"following", "since" and "once" count only before a pull request, an issue, a change or a merge), no text names
a snapshot label such as `prev`, `d30` or `t0` (the model names the days by `from_day` and `to_day` of the
window, for example "since Thursday 26 Nov"), a candidate type is in one tile at most, and every
candidate of tier 1 with the direction `worse` is in a tile, the first of them in the first tile. Only that last
point is repaired by the program after the second answer: the tile moves to the front, or a tile built from the
candidate alone is added (`measured: true`). The mood and the lists `usual` and `left_out` are set by rule, never
by the model: a type in no tile is usual only when the facts call its candidates usual.

## Tests

`tests/conftest.py` builds the example repository `shop` (see `tests/fixtures/build_fixture.py` for what
is planted in it). `shop_board` gives one full run of all thinkers with the fake model gateway.
`run_pipeline(cfg, board_file, only={...})` runs a part.
