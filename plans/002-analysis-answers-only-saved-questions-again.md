# Plan 002: The analysis answers only saved questions again; a typed answer is rebuilt when its login asks again

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 7af20e9..HEAD -- src/checky/thinkers/answer_agent.py tests/thinkers/test_answer_agent.py docs/views.md`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition.

## Status

- **Priority**: P1 (before the submission)
- **Effort**: S
- **Risk**: LOW–MED (changes which questions cost money in the watcher)
- **Depends on**: ADR 0290 is on `main` (it is, since PR #44). Merge after plan 001.
- **Category**: bug (cost)
- **Planned at**: commit `7af20e9`, 2026-11-28

## Why this matters

`answer.agent` runs in every round of `checky watch`. When a new commit replaces notes that an answer shows,
the answer is stale, and today the watcher answers every stale question again with a paid model call: the
saved questions of `config/repos/<repo>.yaml` and every question a visitor typed on the Ask page. Typed
questions are never removed. On the live board on 2026-11-28 there were 10 questions, 3 saved and 7 typed,
and the watcher ran `answer.agent` 14 times, about 0.5 USD each: 3.2 USD of the 9.08 USD it spent that day,
against a day cap of 10 USD. A typed question belongs to one login (ADR 0228), and a login lasts 24 hours.

The maintainer decided (2026-11-28): **refresh on demand**. A run of the analysis answers only saved
questions again. A stale typed answer stays as it is. The Ask page already warns about it ("N of the notes
this answer shows were replaced since it was written."), and the login gets a new answer by asking again.

## Current state

- `src/checky/thinkers/answer_agent.py:212-231` (`AnswerAgent.run`). `own` is set only in a run of
  `checky ask` (ADR 0290: it answers only its own question). A run of the analysis has `own = None`, so every
  question without a fresh answer goes to `open_questions` and is answered:
  ```python
      def run(self, ctx: RunContext) -> None:
          answers = _Answers(ctx, self.id)
          own = ctx.settings.get(OWN_QUESTION)
          open_questions = []
          for question in ctx.inputs("question"):
              # the current answer first, then the ones a later answer replaced
              written = sorted(answers.ever(question.id), key=lambda a: (a.id not in answers.own, a.id))
              fresh = next((a for a in written if _same_input(ctx, a) and answers.fresh(a, question)), None)
              if fresh:
                  ctx.keep(fresh)
              elif own and question.id != own:
                  # checky ask answers only its own question. Another one is answered by the command that asked
                  # it or by the next run of the analysis; until then its current answer stays, also a stale one.
                  current = next((a for a in written if a.id in answers.own), None)
                  if current:
                      ctx.keep(current)
              else:
                  open_questions.append(question)
          # newest first: when the token budget ends, the question just asked has its answer
          for question in sorted(open_questions, key=lambda n: (n.valid_from, n.id), reverse=True):
              self._answer(ctx, answers, question)
  ```
- A question note has `payload.saved` (`src/checky/kinds/stage1.py`, class `Question`:
  `saved: bool = False  # saved questions are answered again on every run`). Questions from the repo config are
  saved; questions typed on the Ask page are not (unless an admin saves them).
- `docs/views.md:184-197` says: "When one of the notes is replaced or a graph label moves, the answer is
  **stale**, and the next run of `answer.agent` checks and rebuilds it." and "After a switch from `fake` to
  `live`, or to another model, every question is answered again."
- Tests: `tests/thinkers/test_answer_agent.py`. Helpers: `ask(cfg, board, questions, gateway=None, score=0.42)`
  runs the agent as a run of the analysis; `Counting` counts `claude_calls`; `answers_by_question(board)`;
  questions are tuples `(text, asked, persona)` or `(text, asked, persona, {payload fields})`, for example
  `(*CYCLE, {"saved": True})`. `score=0.43` replaces the ranked finding that both `CYCLE` and `HOTSPOT` answers show.
  Two existing tests expect typed questions to be answered again and must be changed (step 2):
  `test_answers_again_when_a_shown_note_is_replaced` (line ~204) and
  `test_answers_again_when_a_note_of_a_kind_that_is_no_input_is_replaced` (line ~223).

Conventions: plain English comments; an ADR per decision in `docs/adr/` (format of
`docs/adr/0290-a-question-never-waits-for-the-analysis.md`); the index is generated by
`python3 -I scripts/adr_index.py`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Install | `uv sync --frozen` | exit 0 |
| Lint | `uv run ruff check` | `All checks passed!` |
| Focused tests | `CHECKY_LLM_MODE=fake uv run pytest tests/thinkers/test_answer_agent.py tests/test_ask_command.py -q` | all pass |
| All tests | `CHECKY_LLM_MODE=fake uv run pytest -q` | all pass |
| ADR index | `python3 -I scripts/adr_index.py` | exit 0 |

## Scope

**In scope**:
- `src/checky/thinkers/answer_agent.py` (only `AnswerAgent.run`)
- `tests/thinkers/test_answer_agent.py`
- `docs/views.md` (the two sentences quoted above)
- `docs/adr/NNNN-the-analysis-answers-only-saved-questions-again.md` (create), `docs/adr/README.md` (script)

**Out of scope**:
- `AnswerAgent.version`: do not change it. A new version would make every saved answer be paid again once.
- `fingerprint()` of `AnswerAgent`, `_Answers`, `_answer`, `src/checky/commands/ask.py`: unchanged.
- The dashboard: the warning for a stale answer exists already (`dashboard/src/app/[repo]/ask/page.tsx:196-210`).

## Git workflow

- Branch `fix/answer-only-saved-questions-again` from the latest `origin/main`. Commit message, for example:
  `fix: the analysis answers only saved questions again`.
- Push and open a PR. **Do NOT merge**: every merge to `main` deploys and restarts the watcher. Merge after
  plan 001, at a time the maintainer agrees to.

## Steps

### Step 1: Keep a stale typed answer in a run of the analysis

Replace the `elif own and question.id != own:` branch in `AnswerAgent.run` with one branch that covers both
cases. Target shape:

```python
            if fresh:
                ctx.keep(fresh)
            elif (own and question.id != own) or (not own and not question.payload.get("saved")):
                # checky ask answers only its own question. A run of the analysis answers only saved questions
                # again: a typed question belongs to one login, and its answer is rebuilt when that login asks
                # again (docs/adr/NNNN). Until then its current answer stays, also a stale one.
                current = next((a for a in written if a.id in answers.own), None)
                if current:
                    ctx.keep(current)
                elif not own:
                    # a typed question nobody answered yet, for example because its command was stopped: once
                    open_questions.append(question)
            else:
                open_questions.append(question)
```

**Verify**: `uv run ruff check src/checky/thinkers/answer_agent.py` → `All checks passed!`

### Step 2: Update the two tests that expect typed questions to be answered again

In `tests/thinkers/test_answer_agent.py`:

- `test_answers_again_when_a_shown_note_is_replaced`: its point is that a stale answer is rebuilt. Make its
  two questions saved: use `SAVED_CYCLE = (*CYCLE, {"saved": True})` and `SAVED_HOTSPOT = (*HOTSPOT, {"saved": True})`
  (define them at module level next to `CYCLE` and `HOTSPOT`) in all three `ask(...)` calls of that test, and
  look the answers up by `CYCLE[0]` / `HOTSPOT[0]` as now.
- `test_answers_again_when_a_note_of_a_kind_that_is_no_input_is_replaced`: make `billing` saved
  (`billing = ("How is billing doing?", "2026-11-02T10:00:00Z", "engineer", {"saved": True})`).

**Verify**: `CHECKY_LLM_MODE=fake uv run pytest tests/thinkers/test_answer_agent.py -q` → all pass

### Step 3: Add two tests for the new rule

In `tests/thinkers/test_answer_agent.py`, after the test of step 2:

```python
def test_the_analysis_rebuilds_a_saved_answer_and_keeps_a_stale_typed_one(shop_config, board):
    ask(shop_config, board, [SAVED_CYCLE, HOTSPOT])
    before = answers_by_question(board)

    lines, gateway, _ = ask(shop_config, board, [SAVED_CYCLE, HOTSPOT], score=0.43)
    after = answers_by_question(board)
    assert after[CYCLE[0]].id != before[CYCLE[0]].id  # saved: answered again
    assert after[HOTSPOT[0]].id == before[HOTSPOT[0]].id  # typed: the stale answer stays
    assert gateway.claude_calls == 1


def test_the_analysis_answers_a_typed_question_without_an_answer_once(shop_config, board):
    lines, gateway, _ = ask(shop_config, board, [HOTSPOT])
    assert gateway.claude_calls >= 1 and HOTSPOT[0] in answers_by_question(board)
    lines, gateway, _ = ask(shop_config, board, [HOTSPOT], score=0.43)
    assert gateway.claude_calls == 0
```

If `claude_calls` of the first `ask` in the first test is not what you expect, read
`test_answers_again_when_a_shown_note_is_replaced` (it says both answers show the replaced finding) before you
change any number. Only the assertions written above are required.

**Verify**: `CHECKY_LLM_MODE=fake uv run pytest tests/thinkers/test_answer_agent.py -q` → all pass, 2 more tests

### Step 4: Update the docs and record the decision

1. `docs/views.md`: change "and the next run of `answer.agent` checks and rebuilds it." to "and the next run
   of `answer.agent` rebuilds it for a saved question. A typed question keeps its stale answer until its login
   asks again (docs/adr/NNNN)." Change "every question is answered again." to "every saved question is answered
   again, and every typed question when its login asks again."
2. Create `docs/adr/NNNN-the-analysis-answers-only-saved-questions-again.md` (next free number on
   `origin/main`). Status "Accepted. Refines 0290 and 0260." Context: the live numbers of "Why this matters".
   Decision: the rule of step 1, including the one first answer for a typed question without an answer.
   Consequences: the watcher pays only for saved questions after a new head; a typed answer can be stale and the
   Ask page says so; an answer typed before a model switch keeps the old model's answer until asked again.
   Alternatives rejected: answer typed questions of the last 24 hours (costs more; the maintainer chose refresh
   on demand); remove typed questions after logout (deletes what a login asked).
3. `python3 -I scripts/adr_index.py`.

**Verify**: `grep -n "keeps its stale answer" docs/views.md` → 1 match

### Step 5: Full check

**Verify**: `uv run ruff check` → `All checks passed!`; `CHECKY_LLM_MODE=fake uv run pytest -q` → all pass.

## Test plan

- Changed: the two tests of step 2 now use saved questions, their meaning stays.
- New: the two tests of step 3.
- Pattern: `test_answers_again_when_a_shown_note_is_replaced`.

## Done criteria

- [ ] `uv run ruff check` → `All checks passed!`
- [ ] `CHECKY_LLM_MODE=fake uv run pytest -q` exits 0 with the two new tests
- [ ] `grep -n 'not question.payload.get("saved")' src/checky/thinkers/answer_agent.py` → 1 match
- [ ] `git diff 7af20e9 -- src/checky/thinkers/answer_agent.py | grep -c "version ="` → 0 (version unchanged)
- [ ] A new ADR exists and the index lists it
- [ ] `git status` shows only in-scope files
- [ ] `plans/README.md` status row updated

## STOP conditions

- `AnswerAgent.run` does not match the excerpt (ADR 0290 code changed).
- A test other than the two of step 2 fails, and its question is not a typed question whose test is about a
  stale answer being rebuilt. Report the test name and the assertion; do not change it.
- `question.payload.get("saved")` is not how a saved question is marked (check `src/checky/kinds/stage1.py`).

## Maintenance notes

- Watch the cost after the deploy: the watcher's `answer.agent` runs should cost about the saved questions only
  (3 on Artemis on 2026-11-28).
- If the dashboard ever offers "refresh this answer", it should run `checky ask` with the same text, which
  creates a new question note for that login.
- A reviewer should check the two conditions of the new `elif` with a truth table: `own` set and another
  question → keep; `own` not set and typed → keep, or answer once when there is no answer; saved → answer.
