# Plan 005: `checky watch` does not run an unfinished run again, and export again, in every round

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 7af20e9..HEAD -- src/checky/runner/runner.py src/checky/commands/watch.py tests/test_watch.py tests/test_core.py docs/thinkers.md`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition. Plan 001 changes `_maybe_run` too: if it
> landed first, keep its `except (SystemExit, KeyboardInterrupt)` branch and its
> `raise stop` as they are, and add this plan's lines around them.

## Status

- **Priority**: P1 (before the submission, after plan 001)
- **Effort**: S–M
- **Risk**: LOW–MED (when the watcher retries; `checky run` keeps its behaviour)
- **Depends on**: plans/001-keep-paid-work-when-a-run-is-stopped.md (same method; merge 001 first)
- **Category**: bug
- **Planned at**: commit `7af20e9`, 2026-11-28

## Why this matters

`checky watch` runs a round every 60 s. A run that did not finish (status `partial`, `skipped` or `failed`)
never counts as done, so the next round runs it again with the same input, and the round counts as a change and
writes the export again. Three costs follow:

- Every open dashboard page reloads its data within 30 s of a new export (ADR 0241), so once a minute, all day.
- Each retry adds a row to the `runs` table, and the export lists the rows: about 1,440 rows per day per
  unfinished thinker and frame.
- A model answer that was refused is asked again, and paid again, every minute. For `briefing.today` that is
  two Opus calls per round.

On the live server on 2026-11-28 the watcher had spent 9.08 of its 10 USD day budget. When the budget is used,
every model thinker stops with `BudgetExceeded` in every round, and the rounds above repeat every minute until
00:00 UTC. ADR 0151 accepts that "a refused item may be asked again at every invocation"; ADR 0238 made an
invocation happen every 60 s without revisiting that.

## Current state

- `src/checky/board/store.py:294-301`: `find_done_run` matches only `status='done'`, so the same input runs again.
- `src/checky/runner/runner.py:231-262` (`Runner.run`): any executed run sets `changed`:
  ```python
          for _ in range(10):
              executed = 0
              for thinker in self.active:
                  for frame in self.frames:
                      if frame.type != thinker.frame:
                          continue
                      if not frame.key_frame and thinker.detail != "all":
                          continue
                      executed += self._maybe_run(thinker, frame, attempted)
              if executed == 0:
                  break
              self.changed = True
  ```
  `self.changed = False` is set in `Runner.__init__` with the comment "a run was executed, selected again or
  retired: the export is out of date". Only `src/checky/commands/watch.py` reads `runner.changed`.
- `src/checky/runner/runner.py:315-389` (`_maybe_run`, excerpt in plan 001): after `find_done_run` misses, the
  run starts; `status` ends as `done`, `partial`, `skipped` or `failed`; `error` is `None` unless the models
  stopped the run (`"stopped early: ..."` or the error text) or the thinker failed. A `partial` run whose
  `error` is `None` is partial only because answers or notes were refused (lines 369-372). Only `done` and
  `partial` runs are shown (`_SHOWN` in `store.py:102`); after a `skipped` or `failed` run the earlier output
  stays current. `_maybe_run` also returns 1 after `select_run` (an earlier run is current again) and
  `_retire` returns 1 after it retires output: both change what is shown.
- `src/checky/commands/watch.py:77-98` (`cycle`) builds one or two `Runner`s and exports when
  `runner.changed` or no manifest exists; `watch()` (line ~126) loops forever and calls
  `cycle(cfg, board_path(cfg.name), gateway, results=results, say=typer.echo)`.
- Tests: `tests/test_watch.py` (`own_shop` fixture, `round_of(shop, lines=None)` calls `watch.cycle` with
  `FakeGateway()`; `test_a_round_without_new_input_writes_nothing`). `ModelGateway()` from
  `checky.llm.gateway` is the `off` gateway: every model call raises `ModelUnavailable`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Install | `uv sync --frozen` | exit 0 |
| Lint | `uv run ruff check` | `All checks passed!` |
| Focused tests | `CHECKY_LLM_MODE=fake uv run pytest tests/test_watch.py tests/test_core.py -q` | all pass |
| All tests | `CHECKY_LLM_MODE=fake uv run pytest -q` | all pass |
| ADR index | `python3 -I scripts/adr_index.py` | exit 0 |

## Scope

**In scope**: `src/checky/runner/runner.py` (`Runner.__init__`, `Runner.run`, `_maybe_run`, `_retire`),
`src/checky/commands/watch.py` (`cycle` and `watch`), `tests/test_watch.py`, `docs/thinkers.md` (one sentence),
`docs/adr/NNNN-the-watcher-retries-an-unfinished-run-when-its-input-changes-or-later.md` (create),
`docs/adr/README.md` (script).

**Out of scope**: `store.py` (`find_done_run` stays as it is: `checky run` still retries at every invocation),
the thinkers, `src/checky/commands/ask.py`, `export.py`.

## Git workflow

- Branch `fix/watch-retry-and-export` from the latest `origin/main` (after plan 001 is merged). Commit message,
  for example: `fix: the watcher retries an unfinished run when its input changes or after ten minutes`.
- Push and open a PR. **Do NOT merge** without the maintainer: a merge deploys and restarts the watcher.

## Steps

### Step 1: Only a shown change sets `changed`

In `Runner.run`, remove the line `self.changed = True` after `if executed == 0: break` (keep the loop and the
`executed` counter: they decide whether another pass is needed). Set `self.changed = True` instead where
something shown changes:

- in `_maybe_run`, in the `find_done_run` branch, right before `return 1` after `select_run` (an earlier run is
  current again);
- in `_maybe_run`, after `finish_run`, when `status in ("done", "partial")`;
- in `_retire`, right before its final `return 1`.

A `skipped` or `failed` run changes nothing that a view shows, so it no longer writes the export.

**Verify**: `CHECKY_LLM_MODE=fake uv run pytest tests/test_watch.py -q` → all pass (the existing tests must not change).

### Step 2: A back-off for unfinished runs, only when the caller asks for it

1. `Runner.__init__` gets a keyword parameter `retry_after: dict[str, float] | None = None`, stored as
   `self.retry_after`. It maps a run id to the `time.monotonic()` value before which that run is not tried again.
   `None` (the default, used by `checky run`, `ask`, `review` and the tests) keeps today's behaviour.
2. Add a constant at module level with its reason:
   ```python
   # checky watch tries a run that a stop or an error ended again after this time, not in every round of 60 s.
   # A run that only misses refused answers waits for new input (docs/adr/NNNN).
   RETRY_SECONDS = 600
   ```
3. In `_maybe_run`, after `attempted.add(run_id)` and after the `find_done_run(...)` branch (so a done run is
   still selected), before `start_run`:
   ```python
           if self.retry_after is not None and time.monotonic() < self.retry_after.get(run_id, 0.0):
               return 0
   ```
4. After `finish_run(...)` (and before the report line), record the back-off:
   ```python
           if self.retry_after is not None:
               if status == "done":
                   self.retry_after.pop(run_id, None)
               elif status == "partial" and error is None:
                   self.retry_after[run_id] = math.inf  # only refused answers: ask again when the input changes
               else:
                   self.retry_after[run_id] = time.monotonic() + RETRY_SECONDS
   ```
   Add `import math`. The run id contains the input hash, so new input gives a new run id and runs at once.
   If plan 001 is merged: its `raise stop` stays the last statement before `return 1`; put this block before it.

**Verify**: `uv run ruff check src/checky/runner/runner.py` → `All checks passed!`

### Step 3: The watcher keeps one back-off map

In `src/checky/commands/watch.py`:

- `cycle(...)` gets a keyword parameter `retry_after: dict[str, float] | None = None` and passes it to both
  `Runner(...)` calls in it (`retry_after=retry_after`).
- In `watch()`, create `retry_after: dict[str, float] = {}` once before `while True:` and pass it:
  `cycle(cfg, board_path(cfg.name), gateway, results=results, say=typer.echo, retry_after=retry_after)`.

A restart of the process starts with an empty map, so every unfinished run is tried once after a deploy.

**Verify**: `CHECKY_LLM_MODE=fake uv run pytest tests/test_watch.py -q` → all pass.

### Step 4: Tests

In `tests/test_watch.py`, add:

```python
def test_an_unfinished_run_is_not_tried_again_in_every_round(own_shop):
    from checky.llm.gateway import ModelGateway

    assert round_of(own_shop) is True  # filled with the fake models
    retry: dict[str, float] = {}

    def off_round():
        return watch.cycle(own_shop["cfg"], own_shop["board"], ModelGateway(), results=own_shop["results"],
                           say=lambda _line: None, retry_after=retry)

    off_round()  # the model thinkers run once with the models off and do not finish
    manifest = own_shop["results"] / "shop" / "manifest.json"
    before = manifest.read_text(encoding="utf-8")
    assert retry  # the unfinished runs are remembered
    assert off_round() is False  # the next round tries none of them and writes nothing
    assert manifest.read_text(encoding="utf-8") == before
```

And in `tests/test_core.py` (pattern: `test_a_model_run_that_got_nowhere_is_skipped_and_tried_again`), a unit
test that a skipped run does not set `runner.changed`: run a model thinker with a gateway whose `claude` raises
`BudgetExceeded` before it emits anything, then assert the run status is `skipped` and `runner.changed is False`.

**Verify**: `CHECKY_LLM_MODE=fake uv run pytest tests/test_watch.py tests/test_core.py -q` → all pass, 2 new tests.

### Step 5: Docs and the decision

1. `docs/thinkers.md`, section "Models", after the bullet about `partial` runs being run again: add "In
   `checky watch` such a run is tried again when its input changes, after 10 minutes when a stop or an error
   ended it, and only with new input when it misses refused answers only. A skipped or failed run writes no
   export (docs/adr/NNNN)."
2. Create the ADR (next free number on `origin/main`). Status "Accepted. Refines 0151 and 0238." Context:
   "Why this matters". Decision: steps 1–3. Consequences: a refused answer is asked again after a restart or new
   input, not every minute; a budget stop is retried within 10 minutes after the budget day changes; the Runs page
   shows a skipped attempt only with the next export. Alternatives rejected: storing the back-off on the board
   (a restart should retry once anyway), changing `find_done_run` (it would stop `checky run` from finishing work).
3. `python3 -I scripts/adr_index.py`.

**Verify**: `grep -n "RETRY_SECONDS = 600" src/checky/runner/runner.py` → 1 match.

### Step 6: Full check

**Verify**: `uv run ruff check` → `All checks passed!`; `CHECKY_LLM_MODE=fake uv run pytest -q` → all pass.

## Test plan

- New: `test_an_unfinished_run_is_not_tried_again_in_every_round` (watch, models off).
- New: a unit test in `tests/test_core.py` that a skipped run leaves `runner.changed` False.
- Unchanged and must pass: all of `tests/test_watch.py`, `tests/test_double_run.py`, the partial-run tests in
  `tests/test_core.py` (they use `Runner` without `retry_after`, so they keep retrying at every invocation).

## Done criteria

- [ ] `uv run ruff check` → `All checks passed!`
- [ ] `CHECKY_LLM_MODE=fake uv run pytest -q` exits 0 with the two new tests
- [ ] `grep -c "retry_after=retry_after" src/checky/commands/watch.py` → 3 (two Runners, one cycle call)
- [ ] A new ADR exists and the index lists it
- [ ] `git status` shows only in-scope files
- [ ] `plans/README.md` status row updated

## STOP conditions

- In the new watch test, `off_round()` the first time does not leave any entry in `retry` (the models-off
  gateway does not make the model thinkers unfinished). Report what the runs table holds; do not weaken the test.
- An existing test in `tests/test_watch.py` fails after step 1.
- `_maybe_run` no longer matches the excerpts of plan 001 / this plan.

## Maintenance notes

- `RETRY_SECONDS` is a trade-off: shorter means faster recovery after a budget day changes, longer means fewer
  run rows. Keep it a constant unless a real need for a setting appears.
- A new kind of "unfinished" status in the runner must be placed in one of the three branches of step 2.
