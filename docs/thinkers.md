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
    version = "1.0.0"          # a new version counts as a new input: the thinker runs again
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

## Frames

A run has a frame. `repo`: once per repository, sees every note. `snapshot`: once per configured
snapshot (`t0`, `head`), sees the notes of that snapshot, of the repo frame, and of pairs that end
at it. `pair`: once per pair of snapshots (`t0..head`), sees both snapshots, the pair and the repo frame.

`ctx.frame` has `type`, `key`, `label`, `commit`, `date`, and for pairs `commit_from`, `date_from`,
`label_from`, `label_to`. Notes of the earlier snapshot of a pair: `ctx.inputs(kind, frame=f"snap:{ctx.frame.commit_from[:12]}")`.
A pair run starts when one of the two snapshots has the required kind. The thinker writes nothing for a part
that only one snapshot has, and names that snapshot with `ctx.log`.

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
| `ctx.board` | read-only lookups: `get`, `get_many`, `notes`, `search`, `outgoing`, `incoming`. `outgoing` and `incoming` give the relations of current runs. `current_only=False` adds those of replaced runs, `models=ctx.models.identity` keeps only what runs with these models stated |
| `ctx.models.claude(...)` / `ctx.models.jev(...)` | the only way to call a model, see below |
| `ctx.log(text)` | a progress line |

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
| `persona` | persona id |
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
  keeps what it has and asks only for what is missing. One invocation tries a run once.
- Keep first, then ask. A run that stops early shows only what it emitted and kept up to that point. So a model
  thinker keeps every earlier output that is still valid before its first model call, for all its items, and
  only then asks for the missing ones. A loop that keeps and asks item by item loses the answer of item three
  when the service fails at item two. The runner cannot do this for the thinker: it does not know which of the
  earlier notes still hold for the inputs of this run.
- A run that was stopped before it emitted or kept anything is `skipped`. What an earlier run wrote stays current.
  It is tried again at the next invocation too.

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

A model thinker that works item by item must not pay twice for the same input. `checky.thinkers.model_support`
has the helpers: `input_key(ctx, notes)` hashes the thinker, its version, `ctx.models.identity` (the mode and the
models this thinker gets) and the ids of the input notes. Pass `sent=` when the request holds more than the notes,
for example data from relations: the key then covers what was sent. `earlier(ctx, anchor, key)` finds a note the thinker already derived
from `anchor` with that key, also in a replaced run. Keep such a note with `ctx.keep` instead of calling the model.
A thinker that writes relations only reads its earlier answers with `models=ctx.models.identity` (`relate.adr`).

## Tests

`tests/conftest.py` builds the example repository `shop` (see `tests/fixtures/build_fixture.py` for what
is planted in it). `shop_board` gives one full run of all thinkers with the fake model gateway.
`run_pipeline(cfg, board_file, only={...})` runs a part.
