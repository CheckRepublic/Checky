# Plan 001: A stop by a signal keeps what a model thinker already paid for

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 7af20e9..HEAD -- src/checky/runner/runner.py src/checky/cli.py tests/test_core.py deploy/compose.yaml docs/thinkers.md`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1 (before the submission on 2026-11-29 10:00 CET)
- **Effort**: S
- **Risk**: MED (the run loop of every command)
- **Depends on**: none. Lands before every other plan, see "Git workflow".
- **Category**: bug
- **Planned at**: commit `7af20e9`, 2026-11-28

## Why this matters

Every green CI run on `main` deploys checky.rocks. A deploy runs `docker compose up -d`, which stops the
`watch` container with SIGTERM. The process turns SIGTERM into `SystemExit`. The runner catches only
`Exception`, so `SystemExit` passes through it. The run then never reaches the write gate, and everything
the thinker emitted is lost, although its model calls were paid. The run row stays in status `running`.

On the live server on 2026-11-28, `triage.change` was stopped this way 6 times between 19:03 and 20:23 UTC.
It sorts 6,302 changes with the decision model, and one pass takes about 31 minutes. The board kept 0 of its
answers, so nothing after `triage.change` ran, and the live export stayed at 18:56 UTC. `triage.change` emits
one note per change, so with this plan a stopped pass keeps the changes it sorted, and the next start asks only
for the rest. The same holds for `adr.retro`, `judge.finding`, `briefing.today` and `answer.agent`.

## Current state

- `src/checky/cli.py:29-38`: SIGTERM becomes `sys.exit`:
  ```python
  def _stop(signum: int, _frame: object) -> None:
      """A stop by a signal ends like an interrupt: open requests write their line in the usage log."""
      sys.exit(128 + signum)
  ...
      signal.signal(signal.SIGTERM, _stop)
  ```
- `src/checky/runner/runner.py:344-389` (`Runner._maybe_run`): the run is started, the thinker runs, and
  only `ModelUnavailable`, `BudgetExceeded` and `Exception` are caught:
  ```python
  348        status, error = "done", None
  349        try:
  350            thinker.run(ctx)
  351        except (ModelUnavailable, BudgetExceeded) as err:
  352            # The models stopped the run. What the thinker emitted and kept before that still counts:
  353            # the run is partial. A run that got nowhere is skipped, and the earlier output stays.
  354            produced = bool(ctx.notes or ctx.kept or ctx.relations)
  355            status = "partial" if produced else "skipped"
  356            error = f"stopped early: {err}" if produced or isinstance(err, BudgetExceeded) else str(err)
  357        except Exception as err:  # a failing thinker must not stop the others
  358            status, error = "failed", f"{type(err).__name__}: {err}\n{traceback.format_exc(limit=6)}"
  359        accepted: list[Note] = []
  360        rejected = list(ctx.rejected)
  361        shown = status in ("done", "partial")
  362        if shown:
  363            result = self.gate.submit(run_id=run_id, ...
  ...
  373        self.board.finish_run(
  ...
  389        return 1
  ```
  `MODEL_TYPES` is imported at the top of `runner.py` (`from checky.board.gate import MODEL_TYPES, WriteGate`).
  It holds the thinker types that call models (`decision_model`, `llm`).
- `src/checky/board/store.py:303-306`: since ADR 0290, `start_run` commits the row of a run before the thinker
  works. So a stopped run always leaves a committed row in status `running` today.
- `deploy/compose.yaml:39-56`: the `watch` service has no `stop_grace_period`, so Docker sends SIGKILL 10 s
  after SIGTERM. Measured on the live board: `link.change` emitted and submitted 6,302 notes in 10 s for its
  whole run. Submitting the ~6,000 notes of a stopped `triage.change` pass is about as large, so 10 s is too tight.
- The thinker contract (`docs/thinkers.md`, section "Models"): "at every model call, what was emitted so far
  must be complete by itself". So the output of a model thinker that is stopped during a model call is safe to
  submit. A deterministic thinker gives no such promise between two `ctx.emit` / `ctx.relate` calls, and its
  work costs nothing to redo.
- The existing tests for a stop by the models are the pattern to copy: `tests/test_core.py`, class `Answers`
  (a gateway that refuses or is "down" for named personas), `ThreePersonas`, `AskPerPersona`, `answers_on`,
  `item_runs`, and `test_a_service_error_in_the_middle_does_not_lose_the_paid_answers` (around line 885).

Conventions: code comments and docs are plain English sentences, short. Every decision gets an ADR in
`docs/adr/` with the sections Status, Date, Context, Decision, Consequences, Alternatives rejected (see
`docs/adr/0290-a-question-never-waits-for-the-analysis.md` as the exemplar), and the index
`docs/adr/README.md` is generated, never edited by hand.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Install | `uv sync --frozen` | exit 0 |
| Lint | `uv run ruff check` | `All checks passed!` |
| Focused tests | `CHECKY_LLM_MODE=fake uv run pytest tests/test_core.py -q` | all pass |
| All tests | `CHECKY_LLM_MODE=fake uv run pytest -q` | all pass (709+ at planning time, about 2 min) |
| ADR index | `python3 -I scripts/adr_index.py` | exit 0, `docs/adr/README.md` lists the new ADR |
| Compose file valid | `touch deploy/app.env && CHECKY_IMAGE=checky docker compose -f deploy/compose.yaml config --quiet; rm -f deploy/app.env` | exit 0 (skip if Docker is not installed, and say so) |

## Scope

**In scope** (the only files you should modify):
- `src/checky/runner/runner.py` (only `Runner._maybe_run`)
- `tests/test_core.py` (add tests next to the existing stop tests)
- `deploy/compose.yaml` (one line for the `watch` service)
- `docs/thinkers.md` (one bullet in "Models")
- `docs/adr/NNNN-a-stop-by-a-signal-keeps-what-a-model-thinker-paid-for.md` (create)
- `docs/adr/README.md` (regenerated by the script only)

**Out of scope** (do NOT touch):
- `src/checky/cli.py`: keep the signal handler as it is. ADR 0244 depends on it: it lets an open model request
  write its line in the usage log.
- `src/checky/board/store.py`: the commit at `start_run` is ADR 0290 and stays.
- `src/checky/llm/*`: no change to the gateway or the usage log.
- `deploy/compose.local.yaml`, `deploy/checky-deploy.sh`: not needed for this fix.

## Git workflow

- Branch: `fix/keep-paid-work-on-stop` from the latest `origin/main`.
- Commit message style of this repo: one plain sentence about the result, optionally with a prefix, for
  example `fix: a stop by a signal keeps what a model thinker paid for`.
- Push the branch and open a PR. **Do NOT merge.** Every merge to `main` deploys and restarts the watcher on
  the server. The maintainer decides when to merge. Merge this plan before any other plan of `plans/`, because
  until it is live every merge throws the running pass of the watcher away again.

## Steps

### Step 1: Catch a stop by a signal in `Runner._maybe_run`

In `src/checky/runner/runner.py`, in `_maybe_run`, add a third `except` branch after `except Exception` and
re-raise the stop after the run is finished. Target shape (keep the existing lines as they are):

```python
        status, error = "done", None
        stop: BaseException | None = None
        try:
            thinker.run(ctx)
        except (ModelUnavailable, BudgetExceeded) as err:
            ...  # unchanged
        except Exception as err:  # a failing thinker must not stop the others
            ...  # unchanged
        except (SystemExit, KeyboardInterrupt) as err:
            # A stop by a signal (docker stop, the dashboard stopping a question) or Ctrl+C. A model thinker's
            # output is complete at every model call (docs/thinkers.md) and was paid for: it is submitted like a
            # stop by the models, and the next run asks only for the rest. A deterministic thinker gives no such
            # promise and costs nothing to run again, so its run is skipped and its earlier output stays.
            stop = err
            produced = thinker.type in MODEL_TYPES and bool(ctx.notes or ctx.kept or ctx.relations)
            status = "partial" if produced else "skipped"
            error = f"stopped by a signal ({type(err).__name__})"
        ...  # the rest of the method is unchanged: gate.submit, carry_relations, finish_run, report line, log
```

Then, as the last lines before `return 1`, add:

```python
        if stop is not None:
            raise stop
        return 1
```

Do not change the `status == "done" and rejected` rule below it: a stopped run is never "done".

**Verify**: `uv run ruff check src/checky/runner/runner.py` → `All checks passed!`

### Step 2: Test a model thinker that is stopped in the middle

In `tests/test_core.py`, next to `test_a_service_error_in_the_middle_does_not_lose_the_paid_answers`, add a
gateway and a test. Use the existing `ThreePersonas`, `AskPerPersona`, `answers_on` and `item_runs`.

```python
class StopAt(Answers):
    """Raises SystemExit at the persona in ``stop``, as the handler of SIGTERM does in checky.cli."""

    def __init__(self, stop):
        super().__init__()
        self.stop = stop

    def claude(self, *, user, **kw):
        if user == self.stop:
            self.calls.append(user)
            raise SystemExit(143)
        return super().claude(user=user, **kw)


def test_a_stop_by_a_signal_keeps_the_paid_answers_and_ends_the_process(shop_config, board):
    def go(gateway):
        runner = Runner(shop_config, board, gateway=gateway, thinkers=[ThreePersonas(), AskPerPersona()],
                        log=lambda _m: None)
        return runner.run()

    with pytest.raises(SystemExit):
        go(StopAt("reader"))
    # the two answers before the stop were paid for and are on the board
    assert answers_on(board) == ["Answer for cto", "Answer for engineer"]
    run = next(r for r in board.runs() if r["thinker"] == "t.items")
    assert run["status"] == "partial" and run["error"] == "stopped by a signal (SystemExit)"
    # the next start asks only for the missing answer
    back = Answers()
    go(back)
    assert back.calls == ["reader"] and len(answers_on(board)) == 3
```

Check the order in which `AskPerPersona` asks before you rely on "reader" being last: the comment in
`ThreePersonas.run` says they are asked in the order of their note ids. If the order differs, pick the persona
that is asked last and adjust the two expected lists so that the answers before the stop are the ones kept.

**Verify**: `CHECKY_LLM_MODE=fake uv run pytest tests/test_core.py -q -k "stop_by_a_signal"` → 1 passed

### Step 3: Test a deterministic thinker that is stopped

Add a second test in `tests/test_core.py`: a deterministic thinker that emits one note and then raises
`SystemExit`. After `pytest.raises(SystemExit)`, its run has status `skipped`, its error is
`stopped by a signal (SystemExit)`, and none of its notes are on the board. Model it on `ThreePersonas`
(it is a feeder of `persona` notes, `type` is inherited from `FeedPersona`). Example:

```python
class StopAfterOne(FeedPersona):
    id = "t.stops"

    def run(self, ctx):
        ctx.emit(persona_note("cto"))
        raise SystemExit(143)


def test_a_stop_by_a_signal_skips_a_deterministic_run(shop_config, board):
    with pytest.raises(SystemExit):
        Runner(shop_config, board, gateway=FakeGateway(), thinkers=[StopAfterOne()], log=lambda _m: None).run()
    run = next(r for r in board.runs() if r["thinker"] == "t.stops")
    assert run["status"] == "skipped" and run["output_ids"] == []
    assert board.notes("persona") == []
```

If `FeedPersona` is not a deterministic or feeder type (read its class attributes near line 104), STOP and report.

**Verify**: `CHECKY_LLM_MODE=fake uv run pytest tests/test_core.py -q -k "stop_by_a_signal"` → 2 passed

### Step 4: Give the watcher time to submit

In `deploy/compose.yaml`, in the `watch` service, add `stop_grace_period: 60s` (for example after
`working_dir: /app`), with a one-line comment: "A stopped round submits what its model thinker already paid
for (docs/adr/NNNN); Docker kills the process after this time." Use the ADR number of step 5.

**Verify**: the compose check from the table → exit 0 (or say that Docker is not installed).

### Step 5: Record the decision

1. Find the next free ADR number: the highest number in `ls docs/adr` on `origin/main`, plus one.
2. Create `docs/adr/NNNN-a-stop-by-a-signal-keeps-what-a-model-thinker-paid-for.md` in the format of
   `docs/adr/0290-...md`. Status: "Accepted. Refines 0244." Context: the live facts of "Why this matters"
   (6 stops of `triage.change`, 0 notes kept, export at 18:56 UTC). Decision: the rule of step 1, and the grace
   period of step 4. Consequences: a stopped `triage.change` pass keeps what it sorted; a deterministic run is
   skipped; a SIGKILL (after 60 s, or `kill -9`) still loses the run and leaves a `running` row; the cost of a
   model request that the signal interrupted is in the usage log but not in the run's cost. Alternatives
   rejected: a flag that the gateway checks before the next request (a long Opus request would run into the
   SIGKILL), submitting deterministic output too (a stop between two `ctx.emit` calls could submit a note
   without its relations).
3. In `docs/thinkers.md`, section "Models", in the list after "One rule for every model thinker, when a call
   does not give an answer:", add one bullet: "A stop by a signal (SIGTERM, Ctrl+C) ends the run like
   `ModelUnavailable`: what a model thinker emitted and kept is submitted and the run is `partial`. A
   deterministic thinker's run is `skipped`. Then the process stops (docs/adr/NNNN)."
4. Run `python3 -I scripts/adr_index.py`.

**Verify**: `git diff --stat docs/adr/README.md` shows a change, and `grep -c "NNNN" docs/adr/README.md` (with
your number) → 1

### Step 6: Full check

**Verify**: `uv run ruff check` → `All checks passed!`, and `CHECKY_LLM_MODE=fake uv run pytest -q` → all pass.

## Test plan

- New: `test_a_stop_by_a_signal_keeps_the_paid_answers_and_ends_the_process` (model thinker: answers before
  the stop kept, run `partial`, next run asks only the rest, `SystemExit` propagates).
- New: `test_a_stop_by_a_signal_skips_a_deterministic_run` (deterministic: `skipped`, no notes).
- Pattern: `tests/test_core.py::test_a_service_error_in_the_middle_does_not_lose_the_paid_answers`.
- The whole suite must stay green: `tests/test_watch.py` and `tests/test_ask_command.py` start real processes
  and stop them; they must not change.

## Done criteria

- [ ] `uv run ruff check` → `All checks passed!`
- [ ] `CHECKY_LLM_MODE=fake uv run pytest -q` exits 0, and the two new tests exist and pass
- [ ] `grep -n "except (SystemExit, KeyboardInterrupt)" src/checky/runner/runner.py` → 1 match
- [ ] `grep -n "stop_grace_period: 60s" deploy/compose.yaml` → 1 match
- [ ] A new ADR file exists and `docs/adr/README.md` lists it
- [ ] `git status` shows only the in-scope files
- [ ] The PR text says: "After merge, copy `deploy/compose.yaml` to `/opt/checky/compose.yaml` on the server by
      hand. The deploy script does not copy it, so the 60 s grace period is not live until then."
- [ ] `plans/README.md` status row updated

## STOP conditions

Stop and report back (do not improvise) if:

- `_maybe_run` no longer matches the excerpt (for example the `try` block moved or a `finally` was added).
- `FeedPersona` or `AskPerPersona` in `tests/test_core.py` do not exist or have other types than described.
- Any existing test fails after step 1 and the failure is not one of the two new tests.
- The fix seems to need a change in `src/checky/cli.py`, `store.py` or the gateway.

## Maintenance notes

- After this lands, a deploy loses only the model request that was in flight. Pat still has to copy
  `deploy/compose.yaml` to the server once, or Docker kills the watcher after 10 s and a large submit may not
  finish.
- A reviewer should check that `raise stop` comes after `finish_run`, so the run row never stays `running`
  after a SIGTERM, and that a stopped run can never get status `done`.
- Not covered on purpose: SIGKILL. It cannot be caught. A run killed that way still leaves a `running` row
  (ADR 0290 says so).
