# Plan 009: The export and the board do less repeated work, with a byte-identical export

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat 7af20e9..HEAD -- src/checky/export.py src/checky/board/store.py src/checky/runner/runner.py`
> If any in-scope file changed since this plan was written, compare the
> "Current state" excerpts against the live code before proceeding; on a
> mismatch, treat it as a STOP condition. Plans 001 and 005 change other parts of
> `runner.py`; that is no mismatch as long as `_record_cap` is unchanged.

## Status

- **Priority**: P2 (after the submission is fine; safe before it, because the export must stay byte-identical)
- **Effort**: S
- **Risk**: LOW (pure speed; step 1 proves the output does not change)
- **Depends on**: none
- **Category**: perf
- **Planned at**: commit `7af20e9`, 2026-11-28

## Why this matters

The export runs after every watch round that changed something and in every typed question that exports
(ADR 0290), while it holds the board lock. Three places do work again and again:

1. `select_notes` in `src/checky/export.py` calls `board.get()` for every relation target that is not selected
   yet, and does not remember targets it left out. On the Artemis export of 2026-11-28 (10,618 notes, 16,065
   relations), the 6 `history.churn` notes leave out 31,328 `derived_from` links to commits, so about 31,000
   lookups decode commit payloads, the same commit about 6 times.
2. `Board.notes` (`src/checky/board/store.py`) decodes every matching row (payload, subject, locator JSON) and
   only then drops the rows that are not current. The board is append-only, so this grows with every new head,
   in every thinker input, every export and every question.
3. `Runner._record_cap` reads, rewrites and commits the `limits` meta in every idle round for every finding
   writer (6 writers × 6 key snapshots on Artemis = 36 commits per idle round), and each commit clears the
   cache of current ids, which the next read rebuilds.

None of this changes what the export holds. The gain was not measured on the Artemis board; the mechanism was
read in the code.

## Current state

- `src/checky/export.py:180-201` (inside `select_notes`):
  ```python
      seen_rel: set[tuple[str, str, str, str]] = set()
      while queue:
          note_id = queue.pop()
          note = selected[note_id]
          # a replaced note is traced through the relations of the run that wrote it
          outgoing = board.outgoing(note_id) if note_id in current else board.outgoing_of_revision(note)
          derived = [r for r in outgoing if r.type == "derived_from"]
          skip_mass = len(derived) > DERIVED_EXPORT_LIMIT
          for rel in outgoing:
              if rel.dst not in selected:
                  target = board.get(rel.dst)
                  if target is None:
                      continue
                  mass = rel.type == "derived_from" and skip_mass and not specs[target.kind].export
                  if mass or not rules.follows(note, rel.type, target):
                      left_out.setdefault(note_id, []).append((rel.type, target.kind, target.id))
                      continue
                  selected[target.id] = target
  ```
- `src/checky/board/store.py:499-507` (end of `Board.notes`):
  ```python
          sql = f"SELECT {_NOTE_COLUMNS} FROM notes"
          if where:
              sql += " WHERE " + " AND ".join(where)
          sql += " ORDER BY id"
          notes = [_row_to_note(r) for r in self.db.execute(sql, args)]
          if current_only:
              current = self.current_note_ids()
              notes = [n for n in notes if n.id in current]
          return notes
  ```
  `_row_to_note(row)` builds a `Note` from a row; `row["id"]` is available before it.
- `src/checky/runner/runner.py:274-281`:
  ```python
      def _record_cap(self, run_id: str) -> None:
          ...
          runs = dict((self.board.get_meta("limits") or {}).get("runs") or {})
          runs[run_id] = self.repo.limit("max_candidates_per_detector", 40)
          self.board.set_meta("limits", {"runs": runs})
  ```
  `set_meta` (`store.py:399-402`) writes, clears `_current_ids` and `_current_runs`, and commits.
- The export is deterministic apart from `generated_at` in `manifest.json` (`export.py:369`, `now_iso()`):
  JSON with sorted keys, gzip with `mtime=0`.
- Test fixtures: `tests/fixtures/build_fixture.py` has `build_fixture(target) -> Path` (creates `target/shop`
  and `target/github-cache`) and `fixture_config_dict(repo, cache) -> dict`. `tests/conftest.py` puts `tests/`
  on `sys.path`.

## Commands you will need

| Purpose | Command | Expected on success |
|---|---|---|
| Install | `uv sync --frozen` | exit 0 |
| Lint | `uv run ruff check` | `All checks passed!` |
| All tests | `CHECKY_LLM_MODE=fake uv run pytest -q` | all pass |
| Export check | the script of step 1 | see step 1 |

## Scope

**In scope**: `src/checky/export.py` (`select_notes` only), `src/checky/board/store.py` (`Board.notes` only),
`src/checky/runner/runner.py` (`_record_cap` only).

**Out of scope**: what the export writes and its file layout, the export rules (ADR 0137), the dashboard,
any other method of `Board`.

## Git workflow

- Branch `perf/export-and-board` from the latest `origin/main`. One commit per step 2–4, for example
  `perf: the export fetches each left-out target once`.
- Push and open a PR. **Do NOT merge** without the maintainer (a merge deploys and restarts the watcher).

## Steps

### Step 1: A reference export from the unchanged code

Before you change any source file, save this script outside the repository as
`/tmp/checky-export-check.py` (it is not committed):

```python
"""Build the example board once, and export it. Usage:
uv run python /tmp/checky-export-check.py <workdir> build      # board + export into <workdir>/ref
uv run python /tmp/checky-export-check.py <workdir> export new # export the same board into <workdir>/new
"""
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, "tests")
from checky.board.store import Board  # noqa: E402
from checky.config import RepoConfig  # noqa: E402
from checky.export import export_board  # noqa: E402
from checky.llm.gateway import FakeGateway  # noqa: E402
from checky.runner.runner import Runner  # noqa: E402
from fixtures.build_fixture import build_fixture, fixture_config_dict  # noqa: E402

work = Path(sys.argv[1]).resolve()
board_file = work / "board" / "shop.sqlite"
if sys.argv[2] == "build":
    build_fixture(work)
cfg = RepoConfig.model_validate(fixture_config_dict(work / "shop", work / "github-cache"))
with closing(Board(board_file)) as board:
    if sys.argv[2] == "build":
        Runner(cfg, board, gateway=FakeGateway(), log=lambda _m: None).run()
    out = work / (sys.argv[3] if len(sys.argv) > 3 else "ref")
    print(export_board(cfg, board, None, out))
```

And this compare script as `/tmp/checky-export-compare.py`:

```python
import json, sys, filecmp
from pathlib import Path
a, b = Path(sys.argv[1]), Path(sys.argv[2])
ma, mb = (json.loads((p / "manifest.json").read_text()) for p in (a, b))
ma.pop("generated_at"); mb.pop("generated_at")
assert ma == mb, "manifest differs"
cmp = filecmp.dircmp(a, b, ignore=["manifest.json"])
def walk(c):
    assert not c.left_only and not c.right_only and not c.diff_files, (c.left_only, c.right_only, c.diff_files)
    for sub in c.subdirs.values(): walk(sub)
walk(cmp)
print("identical")
```

Run (from the repository root):

```sh
rm -rf /tmp/cx && CHECKY_LLM_MODE=fake uv run python /tmp/checky-export-check.py /tmp/cx build
CHECKY_LLM_MODE=fake uv run python /tmp/checky-export-check.py /tmp/cx export again
uv run python /tmp/checky-export-compare.py /tmp/cx/ref/shop /tmp/cx/again/shop
```

**Verify**: the last command prints `identical` (two exports of the same board with the old code are equal).

### Step 2: Fetch each relation target once in the export

In `select_notes`, before `while queue:`, add `fetched: dict[str, Note | None] = {}` and replace
`target = board.get(rel.dst)` with:

```python
                if rel.dst not in fetched:
                    fetched[rel.dst] = board.get(rel.dst)
                target = fetched[rel.dst]
```

Import `Note` from `checky.board.model` if `export.py` does not have it yet. Nothing else in the loop changes.

**Verify**: `uv run python /tmp/checky-export-check.py /tmp/cx export s2 && uv run python /tmp/checky-export-compare.py /tmp/cx/ref/shop /tmp/cx/s2/shop` → `identical`.

### Step 3: Drop rows that are not current before they are decoded

In `Board.notes`, replace the last five lines (from `notes = [_row_to_note(r) ...` to `return notes`) with:

```python
        rows = self.db.execute(sql, args)
        if current_only:
            current = self.current_note_ids()
            return [_row_to_note(r) for r in rows if r["id"] in current]
        return [_row_to_note(r) for r in rows]
```

**Verify**: `CHECKY_LLM_MODE=fake uv run pytest -q` → all pass; then the export check with name `s3` → `identical`.

### Step 4: Write the cap only when it changes

In `Runner._record_cap`:

```python
        cap = self.repo.limit("max_candidates_per_detector", 40)
        runs = dict((self.board.get_meta("limits") or {}).get("runs") or {})
        if runs.get(run_id) == cap:
            return  # nothing to record: an idle round writes no meta and keeps the cache of current ids
        runs[run_id] = cap
        self.board.set_meta("limits", {"runs": runs})
```

Keep the docstring.

**Verify**: `CHECKY_LLM_MODE=fake uv run pytest tests/test_watch.py tests/test_core.py -q` → all pass
(`test_a_round_without_new_input_writes_nothing` is the guard), then the full suite.

### Step 5: Full check

**Verify**: `uv run ruff check` → `All checks passed!`; `CHECKY_LLM_MODE=fake uv run pytest -q` → all pass;
the export check with name `final` → `identical`.

## Test plan

- No new unit test: the behaviour does not change. The proof is the byte-identical export of steps 2–5 and the
  existing suite (export rules, watch, double run, ask).

## Done criteria

- [ ] The export compare prints `identical` after the last change
- [ ] `uv run ruff check` → `All checks passed!`
- [ ] `CHECKY_LLM_MODE=fake uv run pytest -q` exits 0
- [ ] `git diff --stat origin/main` lists only the three in-scope files
- [ ] The PR text states that the speed gain was not measured on the Artemis board, and how to measure it:
      `time uv run checky export artemis` on a copy of a real board, before and after
- [ ] `plans/README.md` status row updated

## STOP conditions

- Step 1 does not print `identical` with the unchanged code (the export is not deterministic). Report the first
  difference; do not continue.
- Any later export compare does not print `identical`.
- A test fails after step 3 (some caller relied on the decode order or on non-current notes).

## Maintenance notes

- `fetched` lives for one export only, so it cannot serve stale notes.
- A later speed step could batch `board.outgoing` per chunk of notes; not needed now.
