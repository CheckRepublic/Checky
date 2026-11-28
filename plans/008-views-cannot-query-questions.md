# Plan 008: A model's view cannot query questions, answers or personas

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 7af20e9..HEAD -- src/checky/views.py src/checky/retrieve.py tests/test_views.py`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P2 (before the submission if time allows)
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: security (privacy)
- **Planned at**: commit `7af20e9`, 2026-11-28

## Why this matters

A question typed on the public dashboard is shown only to the login that asked it (ADR 0228). `answer.agent`
asks a model to build a view for a question and checks that view with `validate_view`. When a query filter
names a text value that no note has, the check answers with an error that lists up to 8 real values of that
field, and the agent sends that error back to the model for a second try. Every exported kind is queryable, and
`question` and `answer` are exported. So a question can steer the model to filter on `question.text`; the retry
prompt then holds the texts of other logins' questions, and the second view can repeat them to the asker as
plain words. Retrieval already leaves these kinds out (`src/checky/retrieve.py`: "who asks and what was answered
is not evidence"); the view check does not. No feature of the Ask page needs a view of questions or answers.

## Current state

- `src/checky/views.py:612-618`:
  ```python
  def queryable_kinds_text() -> str:
      """The kinds a query may read, each with the payload fields its schema names."""
      return "\n".join(
          f"- {kind}: {', '.join(spec.payload.model_fields)}. {spec.description}"
          for kind, spec in kinds.all_kinds().items()
          if spec.export
      )
  ```
- `src/checky/views.py:1117-1150` (`_Check.query`):
  ```python
          kind = query["kind"]
          spec = kinds.get(kind)
          if spec is None:
              self.error(path, f"kind {kind} is not registered")
              return None
          if not spec.export:
              self.error(path, f"kind {kind} is not exported, so a view cannot query it")
              return None
  ...
                  if not any(_matches(field_value(n, field), value) for n in notes) and value not in _allowed(kind, field):
                      seen = sorted({str(v) for n in notes for v in _listed(field_value(n, field))})
                      values = ", ".join(seen[:8]) + (", ..." if len(seen) > 8 else "") if seen else "none"
                      self.error(f"{path}.where", f"no {kind} note has {field} = {value!r}; its values are: {values}")
  ```
- `src/checky/retrieve.py:17`: `EXCLUDED_KINDS = frozenset({"question", "answer", "persona"})  # who asks and what was answered is not evidence`.
  `retrieve.py` imports `CurrentNotes` from `checky.views`, so `views.py` must not import `retrieve.py` (cycle).
- `validate_view` (views.py:882) is called only by `src/checky/thinkers/answer_agent.py:471`.
- Tests: `tests/test_views.py`, helper `errors_of(board, *blocks, frames=None)` and the pattern
  `test_a_query_value_that_no_note_has_is_refused` (line ~675) with `run_stubs(shop_config, board)`.
  `tests/test_views.py:373` calls `run_query(board, {"kind": "question"}, frames)` directly (the query runner,
  not the check): it must keep working.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Install | `uv sync --frozen` | exit 0 |
| Lint | `uv run ruff check` | `All checks passed!` |
| Focused tests | `CHECKY_LLM_MODE=fake uv run pytest tests/test_views.py tests/thinkers/test_answer_agent.py tests/test_retrieve.py -q` | all pass |
| All tests | `CHECKY_LLM_MODE=fake uv run pytest -q` | all pass |
| ADR index | `python3 -I scripts/adr_index.py` | exit 0 |

## Scope

**In scope**: `src/checky/views.py`, `src/checky/retrieve.py` (take the set from `views.py`), `tests/test_views.py`,
`docs/views.md` (one sentence where queryable kinds are described), `docs/adr/NNNN-a-view-cannot-query-who-asked-what.md`
(create), `docs/adr/README.md` (script).

**Out of scope**: `run_query` (the dashboard and tests use it for every kind), the export, the dashboard, the
gate (`src/checky/board/gate.py`).

## Git workflow

- Branch `fix/views-cannot-query-questions` from the latest `origin/main`. Commit message, for example:
  `fix: a model's view cannot query questions, answers or personas`.
- Push and open a PR. **Do NOT merge** without the maintainer (a merge deploys and restarts the watcher).

## Steps

### Step 1: One set of private kinds, used by the check and the prompt

In `src/checky/views.py`, near the top-level constants, add:

```python
# Who asked what and what was answered (docs/adr/0228): no view built by a model may read these kinds, so a
# typed question of one login never reaches the prompt of another login's question (docs/adr/NNNN).
PRIVATE_KINDS = frozenset({"question", "answer", "persona"})
```

- In `queryable_kinds_text()`, add `and kind not in PRIVATE_KINDS` to the condition.
- In `_Check.query`, right after the `if not spec.export:` block, add:
  ```python
          if kind in PRIVATE_KINDS:
              self.error(path, f"kind {kind} holds what readers asked, so a view cannot query it")
              return None
  ```

In `src/checky/retrieve.py`, replace the literal set with the one from views:
`from checky.views import PRIVATE_KINDS` (next to the existing `CurrentNotes` import) and
`EXCLUDED_KINDS = PRIVATE_KINDS  # who asks and what was answered is not evidence`.

**Verify**: `uv run ruff check src/checky/views.py src/checky/retrieve.py` → `All checks passed!`

### Step 2: Tests

In `tests/test_views.py`, after `test_a_query_value_that_no_note_has_is_refused`, add:

```python
def test_a_view_cannot_query_who_asked_what(shop_config, board):
    run_stubs(shop_config, board)
    for kind in ("question", "answer", "persona"):
        table = {"component": "Table", "query": {"kind": kind, "where": {"text": "Not a real question"}},
                 "columns": ["summary"]}
        problems = errors_of(board, table)
        assert any(f"kind {kind} holds what readers asked" in p for p in problems), problems
        assert not any("its values are" in p for p in problems), problems
    assert all(f"- {kind}:" not in queryable_kinds_text() for kind in ("question", "answer", "persona"))
```

Add `queryable_kinds_text` to the `from checky.views import (...)` list at the top of the file if it is not there.

**Verify**: `CHECKY_LLM_MODE=fake uv run pytest tests/test_views.py -q -k who_asked` → 1 passed.

### Step 3: Docs and decision

1. `docs/views.md`: in the list of what the check refuses (it has the line
   "- a kind that is not registered or not exported", around line 131), add the line below it:
   "- a kind that holds what readers asked: `question`, `answer`, `persona`. They are not queryable (docs/adr/NNNN)"
2. Create `docs/adr/NNNN-a-view-cannot-query-who-asked-what.md` (next free number on `origin/main`). Status
   "Accepted. Refines 0245." Context: "Why this matters" (the value list of ADR 0245 met the privacy rule of
   ADR 0228). Decision: step 1. Consequences: a model view of earlier questions is refused; retrieval and the
   check now share one list. Alternatives rejected: keeping the kinds and dropping only the value list for them
   (a view could still show the questions as a table).
3. `python3 -I scripts/adr_index.py`.

**Verify**: `grep -n "They are not queryable" docs/views.md` → 1 match.

### Step 4: Full check

**Verify**: `uv run ruff check` → `All checks passed!`; `CHECKY_LLM_MODE=fake uv run pytest -q` → all pass.

## Test plan

- New: `test_a_view_cannot_query_who_asked_what` (three kinds refused, no value list, not in the prompt text).
- Existing and unchanged: `test_run_query_filters_by_where_subject_time_and_frame` (calls `run_query` with
  `question`), the answer-agent tests.

## Done criteria

- [ ] `uv run ruff check` → `All checks passed!`
- [ ] `CHECKY_LLM_MODE=fake uv run pytest -q` exits 0 with the new test
- [ ] `grep -n "PRIVATE_KINDS" src/checky/views.py src/checky/retrieve.py` → at least 4 matches
- [ ] A new ADR exists and the index lists it
- [ ] `git status` shows only in-scope files
- [ ] `plans/README.md` status row updated

## STOP conditions

- An existing test that builds a view over `question`, `answer` or `persona` fails, and it is not a test of
  `run_query` alone. Report its name: a feature may need these kinds after all.
- Importing `PRIVATE_KINDS` into `retrieve.py` creates an import cycle (an `ImportError` at test start). Then keep
  the literal set in `retrieve.py` and add a comment that it must equal `views.PRIVATE_KINDS`.

## Maintenance notes

- A new kind that holds what a reader typed must be added to `PRIVATE_KINDS`.
- Not covered on purpose: `where.subject` values are not listed in errors (they were never listed), so no change
  there.
