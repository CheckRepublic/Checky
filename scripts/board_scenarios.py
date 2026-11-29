"""The scenarios of PLAN.md step 5: the same situations on an old and a new board, as normalized JSON.

Run from the repository root with the venv, against the tree whose code is compared:

    uv run python scripts/board_scenarios.py --tree <tree> --out <dir> [--only first_run,retry]
    uv run python scripts/board_scenarios.py --compare <dirA> <dirB>
    uv run python scripts/board_scenarios.py --tree <tree> --stop --out <file.json>
    uv run python scripts/board_scenarios.py --tree <tree> --scale --board-out <file.sqlite> [--moves 30]

``--tree`` puts ``<tree>/src`` and ``<tree>/tests`` first on the path, so each side runs with its own code, its
own fixture builder (tests/fixtures/build_fixture.py) and its own test helpers (conftest.py, reading_stubs.py).
The script drives a board only through what both sides keep: ``Runner.run``, the functions of
``checky/commands/ask.py``, ``export_board``, ``check_board`` and the read methods of ``Board``. It never calls
``start_run``, ``finish_run`` or ``select_run`` itself, and it counts tables from ``sqlite_master``.

What is made equal between two executions:
- Time. ``now_iso`` is replaced in every loaded checky module by a clock that the script sets: step k of a
  scenario happens at 2026-01-01T00:00:00Z plus k minutes, a question inside an analysis at plus 30 seconds.
  The clock does not move with the number of calls, so old and new code see the same times even when one of
  them asks for the time more often. Question ids hold the time, so they are equal too.
- Run ids. Each run is named ``thinker|frame_key|input_hash[:12]|attempt``, with the attempts of one input set
  counted in the order of their start time. The old code renames an earlier attempt to ``id~seq``; the new one
  may name the newer attempt instead. Both give the same names.
- The order of runs. ``runs`` is sorted by name, ``runs_order`` keeps the order ``Board.runs()`` gave, so a
  change of that order shows as its own difference.
- Paths. The work folder of a scenario is written as ``<work>``.
- ``export_code`` in the manifest is a hash of export.py and differs between two trees by design: it is
  replaced by ``<export_code>``.
- Durations (``seconds`` of the runner report) are left out.

Scenario 6 asks the question "while an analysis is under way" in one process: a stub thinker of the analysis
opens a second ``Board`` on the same file and runs the ask command from inside its own run, between the other
thinkers of the round. Two real processes would make the order of their writes a matter of chance.

Not made deterministic: nothing that the double run on b882b0e showed. The times printed on stderr, the
``seconds`` of each ``--stop`` case and the times of ``--scale`` depend on the machine. Attachments are compared
by the sha256 of their unpacked content, not by their bytes.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

STOP_CODE = 17
BASE_TIME = datetime(2026, 1, 1, tzinfo=UTC)
SEARCH_TERMS = ("cycle", "OrderService", "billing orders", "question")
QUESTIONS = 150


# ---- the tree under test ----

def load_tree(tree: str | Path, scratch: Path | None = None) -> Path:
    """Import checky from ``tree``. Must run before anything imports checky: the venv has the worktree installed
    as well, and the first checky on the path wins."""
    tree = Path(tree).resolve()
    if "checky" in sys.modules:
        raise RuntimeError("checky was imported before --tree was applied")
    sys.path[:0] = [str(tree / "src"), str(tree / "tests")]
    # never a real key, budget log or results folder of this machine
    data = Path(scratch or os.environ.get("TMPDIR", "/tmp")) / f"checky-env-{os.getpid()}"
    os.environ.update({"CHECKY_DATA": str(data / "data"), "CHECKY_RESULTS_DIR": str(data / "results"),
                       "CHECKY_ENV_FILE": str(data / "no.env"), "CHECKY_BOARDS": str(data / "boards"),
                       "NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "200"})
    for key in ("CHECKY_LLM_MODE", "ANTHROPIC_API_KEY", "TYPESAFE_API_KEY", "CHECKY_REUSE_SAVED_ONLY"):
        os.environ.pop(key, None)
    import checky

    source = Path(checky.__file__).resolve()
    assert source.is_relative_to(tree / "src"), f"checky came from {source}, not from {tree}"
    return tree


class Clock:
    at = BASE_TIME

    @classmethod
    def step(cls, k: int, seconds: int = 0) -> None:
        cls.at = BASE_TIME + timedelta(minutes=k, seconds=seconds)

    @classmethod
    def iso(cls) -> str:
        return cls.at.strftime("%Y-%m-%dT%H:%M:%SZ")


def freeze_clock() -> None:
    """Replace ``now_iso`` wherever checky defined or imported it. The thinkers are imported first, so a module
    that is loaded later cannot bring its own copy."""
    import checky.board.doctor
    import checky.commands.ask
    import checky.export
    import checky.runner.runner
    import checky.runner.status  # noqa: F401
    from checky.runner.runner import discover

    discover()
    for name, module in list(sys.modules.items()):
        if (name == "checky" or name.startswith("checky.")) and callable(getattr(module, "now_iso", None)):
            module.now_iso = Clock.iso


# ---- stub thinkers for the situations the real catalogue does not make on the fixture ----

def stub_classes() -> dict[str, Any]:
    from checky.board.model import ALWAYS, Note, subject
    from checky.llm.gateway import BudgetExceeded, FakeGateway, ModelRefused, ModelResult, ModelUnavailable
    from checky.runner.manifest import Thinker, needs

    def persona(pid: str) -> Note:
        return Note(kind="persona", summary=f"Persona {pid}", subject=[subject("persona", pid)],
                    payload={"persona_id": pid, "title": pid, "implicit_question": "What matters?"}, valid_from=ALWAYS)

    def metric(summary: str, about, value: int = 1) -> Note:
        return Note(kind="metric.value", summary=summary, subject=about, valid_from=ALWAYS,
                    payload={"metric": "repo.files", "scope": "repo", "value": value})

    class Rules(Thinker):
        id, type, level, stage, frame, produces = "h.rules", "feeder", 0, 1, "repo", ("rule",)
        rules: tuple[str, ...] = ("a",)

        def fingerprint(self, ctx):
            return list(Rules.rules)

        def run(self, ctx):
            for rule in Rules.rules:
                ctx.emit(Note(kind="rule", summary=f"Rule {rule}", subject=[subject("rule", rule)], valid_from=ALWAYS,
                              payload={"rule_id": rule, "title": rule, "type": "forbidden_dependency"}))

    class RuleCount(Thinker):
        id, level, stage, frame = "h.rulecount", 2, 1, "repo"
        consumes, produces = needs("rule"), ("metric.value",)

        def run(self, ctx):
            ctx.emit(metric(f"{len(ctx.inputs('rule'))} rules", [subject("repo", ctx.repo.name)],
                            len(ctx.inputs("rule"))))

    class Personas(Thinker):
        """cto (unless left out), engineer, and one visitor that changes with every run, so the keeper runs."""

        id, type, level, stage, frame, produces = "h.personas", "feeder", 0, 1, "repo", ("persona",)
        visitor, with_cto = 0, True

        def fingerprint(self, ctx):
            return [Personas.visitor, Personas.with_cto]

        def run(self, ctx):
            for pid in (["cto"] if Personas.with_cto else []) + ["engineer", f"visitor{Personas.visitor}"]:
                ctx.emit(persona(pid))

    class Keeper(Thinker):
        """Keeps its note for a persona it has seen before, also from the history, as the model thinkers do."""

        id, level, stage, frame = "h.keeper", 2, 1, "repo"
        consumes, produces = needs("persona"), ("metric.value",)

        def run(self, ctx):
            for p in ctx.inputs("persona"):
                history = ctx.board.incoming(p.id, "derived_from", current_only=False)
                old = [n for n in ctx.board.get_many(r.src for r in history) if n.thinker == self.id]
                if old:
                    ctx.keep(old[0])
                else:
                    ctx.emit(metric(f"Tally for {p.payload['persona_id']}", p.subject), sources=[p])

    class Three(Thinker):
        id, type, level, stage, frame, produces = "h.three", "feeder", 0, 1, "repo", ("persona",)

        def run(self, ctx):
            for pid in ("cto", "engineer", "reader"):
                ctx.emit(persona(pid))

    class Items(Thinker):
        """One paid answer per persona; keeps what it has before it asks (tests/test_core.py: AskPerPersona)."""

        id, type, level, stage, frame = "h.items", "llm", 2, 1, "repo"
        consumes, produces = needs("persona"), ("metric.value",)

        def run(self, ctx):
            missing = []
            for p in ctx.inputs("persona"):
                history = ctx.board.incoming(p.id, "derived_from", current_only=False)
                old = [n for n in ctx.board.get_many(r.src for r in history) if n.thinker == self.id]
                if old:
                    ctx.keep(old[0])
                else:
                    missing.append(p)
            for p in missing:
                pid = p.payload["persona_id"]
                try:
                    ctx.models.claude(system="s", user=pid, schema={"type": "object"}, fake=dict)
                except ModelRefused as err:
                    ctx.reject("answer", str(err), "metric.value", pid)
                    continue
                ctx.emit(metric(f"Answer for {pid}", p.subject), sources=[p])

    class Flaky(Thinker):
        id, type, level, stage, frame = "h.flaky", "llm", 2, 1, "repo"
        consumes, produces = needs("persona"), ("metric.value",)
        fail = True

        def run(self, ctx):
            ctx.models.claude(system="s", user="flaky", schema={"type": "object"}, fake=lambda: {"v": 1})
            if Flaky.fail:
                raise RuntimeError("boom")
            ctx.emit(metric("Flaky is done", [subject("repo", ctx.repo.name)]))

    class Answers(FakeGateway):
        """Refuses the personas in ``refuse``, is out of service for those in ``down``, or has no budget."""

        def __init__(self, refuse=(), down=(), broke=False):
            self.refuse, self.down, self.broke = set(refuse), set(down), broke

        def claude(self, *, user, **kw):
            if self.broke:
                raise BudgetExceeded("the limit is reached")
            if user in self.down:
                raise ModelUnavailable("the service is down")
            if user in self.refuse:
                raise ModelRefused("refused", ModelResult({}, model="m", input_tokens=40, cost_usd=0.01))
            return ModelResult({"v": 1}, model="m", input_tokens=40, cost_usd=0.01)

    class Asker(Thinker):
        """Asks a question through a second connection while the analysis it belongs to is in its round."""

        id, type, level, stage, frame = "h.asker", "deterministic", 2, 1, "repo"
        consumes = needs("finding.ranked")
        env: Any = None
        asked: list[dict[str, Any]] = []

        def run(self, ctx):
            env = Asker.env
            at = Clock.at
            Clock.at = at + timedelta(seconds=30)
            try:
                Asker.asked.append(env.ask("Which modules depend on each other in a cycle, during the analysis?"))
            finally:
                Clock.at = at

    return {c.__name__: c for c in (Rules, RuleCount, Personas, Keeper, Three, Items, Flaky, Answers, Asker)}


# ---- one scenario on one board ----

class Env:
    """The fixture clone, its configuration and the board of one scenario, in a folder of its own."""

    def __init__(self, work: Path, fixture: Path | None = None):
        from checky.config import RepoConfig
        from fixtures.build_fixture import fixture_config_dict

        self.work = work
        if fixture is not None:
            if work.exists():
                shutil.rmtree(work)
            shutil.copytree(fixture, work / "fixture", symlinks=True)
        self.repo, self.cache = work / "fixture" / "shop", work / "fixture" / "github-cache"
        self.config = fixture_config_dict(self.repo, self.cache)
        self.cfg = RepoConfig.model_validate(self.config)
        self.board_path = work / "board.sqlite"

    def git(self, *args: str, date: str | None = None) -> str:
        env = dict(os.environ)
        if date:
            env.update({"GIT_AUTHOR_NAME": "Ada Arslan", "GIT_AUTHOR_EMAIL": "ada@example.org",
                        "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_NAME": "Ada Arslan",
                        "GIT_COMMITTER_EMAIL": "ada@example.org", "GIT_COMMITTER_DATE": date})
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True,
                              env=env).stdout.strip()

    def move_head(self, i: int) -> str:
        """A new commit on main with a fixed date, so its hash is the same on every machine."""
        notes = self.repo / "docs" / "moves.md"
        notes.parent.mkdir(parents=True, exist_ok=True)
        notes.write_text("".join(f"move {k}\n" for k in range(1, i + 1)), encoding="utf-8")
        self.git("add", "--", "docs/moves.md")
        day = datetime(2026, 10, 6, 10, tzinfo=UTC) + timedelta(days=i)
        self.git("commit", "-q", "-m", f"Note move {i}", date=day.strftime("%Y-%m-%dT%H:%M:%S+0000"))
        return self.git("rev-parse", "HEAD")

    def analysis(self, *extra, gateway=None) -> list[dict[str, Any]]:
        """The whole catalogue, plus ``extra`` thinkers, with the fake gateway."""
        from checky.runner.runner import discover
        from conftest import run_pipeline

        kw = {"gateway": gateway} if gateway is not None else {}
        store, runner = run_pipeline(self.cfg, self.board_path, thinkers=[*discover(), *extra], **kw)
        store.close()
        return report_of(runner.report)

    def stubs(self, *thinkers, gateway=None) -> list[dict[str, Any]]:
        from checky.board.store import Board
        from checky.llm.gateway import FakeGateway
        from checky.runner.runner import Runner

        store = Board(self.board_path)
        try:
            runner = Runner(self.cfg, store, gateway=gateway or FakeGateway(), thinkers=list(thinkers),
                            log=lambda _m: None)
            runner.run()
        finally:
            store.close()
        return report_of(runner.report)

    def ask(self, text: str) -> dict[str, Any]:
        from checky.board.store import Board
        from checky.commands.ask import ask

        store = Board(self.board_path)
        try:
            out, _frames = ask(self.cfg, store, text, llm="fake")
        finally:
            store.close()
        return {"question": (out["question"] or {}).get("id"), "answer": (out["answer"] or {}).get("id"),
                "error": out["error"]}


def report_of(report: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"thinker": r["thinker"], "frame": r["frame"], "status": r["status"], "notes": r["notes"],
             "rejected": r["rejected"], "error": first_line(r["error"])} for r in report]


def first_line(text: str | None) -> str | None:
    return text.splitlines()[0] if text else None


# ---- the scenarios: a list of named steps, each a function of the Env ----

def scenarios() -> dict[str, list[tuple[str, Any]]]:
    s = stub_classes()

    def first_run():
        return [("first run", lambda e: e.analysis()), ("second run, nothing changed", lambda e: e.analysis())]

    def head_moves():
        return [("first run", lambda e: e.analysis()),
                ("head moves", lambda e: (e.move_head(1), e.analysis())[1]),
                ("unchanged", lambda e: e.analysis())]

    def input_returns():
        def back(e):
            e.git("reset", "-q", "--hard", "HEAD~1")
            return e.analysis()
        return [("first run", lambda e: e.analysis()),
                ("head moves", lambda e: (e.move_head(1), e.analysis())[1]),
                ("head moves back: the earlier runs are selected again", back)]

    def retire():
        def rules(*names):
            def step(e):
                s["Rules"].rules = names
                return e.stubs(s["Rules"](), s["RuleCount"]())
            return step
        return [("rule a", rules("a")), ("rule b", rules("b")), ("rule a again: selected again", rules("a")),
                ("no rule: the counter is retired", rules()), ("rule a comes back", rules("a"))]

    def keep():
        def run(visitor, with_cto):
            def step(e):
                s["Personas"].visitor, s["Personas"].with_cto = visitor, with_cto
                return e.stubs(s["Personas"](), s["Keeper"]())
            return step
        steps = [(f"run {i}: cto kept", run(i, True)) for i in range(1, 22)]
        return [*steps, ("cto leaves the output", run(22, False)), ("cto comes back", run(23, True))]

    def questions():
        def analysis(e):
            s["Asker"].env, s["Asker"].asked = e, []
            lines = e.analysis(s["Asker"]())
            return {"report": lines, "asked during the analysis": s["Asker"].asked}

        templates = ("Which modules depend on each other in a cycle? ({})", "Where is the hotspot in orders? ({})",
                     "What should we fix first? ({})", "How is billing doing? ({})")
        steps = [("analysis with a question in its round", analysis)]
        steps += [(f"question {i}", (lambda t: lambda e: e.ask(t))(templates[i % 4].format(i)))
                  for i in range(1, QUESTIONS + 1)]
        steps.append(("analysis again", lambda e: e.analysis(s["Asker"]())))
        return steps

    def retry():
        def go(gateway, fail):
            def step(e):
                s["Flaky"].fail = fail
                return e.stubs(s["Three"](), s["Items"](), s["Flaky"](), gateway=gateway())
            return step
        answers = s["Answers"]
        return [("no budget: both skipped", go(lambda: answers(broke=True), True)),
                ("one item refused: partial; flaky fails", go(lambda: answers(refuse={"engineer"}), True)),
                ("retry stops early: partial again; flaky done", go(lambda: answers(down={"engineer"}), False)),
                ("retry completes", go(answers, False)),
                ("nothing to do", go(answers, False))]

    return {"first_run": first_run(), "head_moves": head_moves(), "input_returns": input_returns(),
            "retire": retire(), "keep": keep(), "questions": questions(), "retry": retry()}


def run_steps(env: Env, steps: list[tuple[str, Any]], start: int = 0, stop: int | None = None) -> list[dict]:
    log = []
    for k in range(start, len(steps) if stop is None else stop):
        label, fn = steps[k]
        Clock.step(k)
        log.append({"step": label, "result": fn(env)})
    return log


# ---- the normalized result ----

def read_export(folder: Path) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        rel = path.relative_to(folder).as_posix()
        if rel.endswith(".json.gz"):
            out[rel] = "sha256:" + hashlib.sha256(gzip.decompress(path.read_bytes())).hexdigest()
        elif rel.endswith(".json"):
            out[rel] = json.loads(path.read_text(encoding="utf-8"))
        else:
            out[rel] = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def run_names(runs: list[dict[str, Any]]) -> dict[str, str]:
    groups: dict[tuple[str, str, str], list[tuple[str, int, str]]] = {}
    for position, run in enumerate(runs):
        key = (run["thinker"], run["frame_key"], run["input_hash"])
        groups.setdefault(key, []).append((run["started_at"] or "", position, run["id"]))
    names = {}
    for (thinker, frame_key, input_hash), attempts in groups.items():
        for attempt, (_at, _pos, run_id) in enumerate(sorted(attempts), 1):
            names[run_id] = f"{thinker}|{frame_key}|{input_hash[:12]}|{attempt}"
    return names


def rel_json(rels) -> list[dict[str, Any]]:
    return sorted((r.to_json() for r in rels), key=lambda r: (r["from"], r["to"], r["type"], r["selector"]))


def normalize(env: Env, steps_log: list[dict]) -> dict[str, Any]:
    from checky.board.doctor import check_board
    from checky.board.store import Board
    from checky.export import export_board

    store = Board(env.board_path)
    try:
        out_root = env.work / "export"
        if out_root.exists():
            shutil.rmtree(out_root)
        export_board(env.cfg, store, None, out_root)
        export = read_export(out_root)
        manifest = export.get("shop/manifest.json")
        if isinstance(manifest, dict) and "export_code" in manifest:
            manifest["export_code"] = "<export_code>"
        runs = store.runs()
        names = run_names(runs)
        counts = store.counts_by_kind()
        current_ids = sorted(store.current_note_ids())
        sample = {}
        note_ids_differ = []
        for kind in counts:
            notes = store.notes(kind)
            if [n.id for n in notes] != store.note_ids(kind):
                note_ids_differ.append(kind)
            if notes:
                sample[notes[0].id] = {"kind": kind, "outgoing": rel_json(store.outgoing(notes[0].id)),
                                       "incoming": rel_json(store.incoming(notes[0].id))}
        current_runs = store.current_run_ids()
        by_id = {r["id"]: r for r in runs}
        reduced = [{"name": names[r["id"]], "thinker": r["thinker"], "frame_key": r["frame_key"],
                    "status": r["status"],
                    "output_ids": sorted(r["output_ids"]) if r.get("output_ids") is not None else None,
                    "error": first_line(r.get("error")), "rejected": len(r.get("rejected") or []),
                    "input_count": r.get("input_count"), "input_tokens": r.get("input_tokens"),
                    "cost_usd": r.get("cost_usd"), "started_at": r.get("started_at"),
                    "finished_at": r.get("finished_at")} for r in runs]
        result = {
            "steps": steps_log,
            "export": export,
            "counts_by_kind": counts,
            "counts_by_kind_all": store.counts_by_kind(current_only=False),
            "current_note_ids": current_ids,
            "relations_current": rel_json(store.relations()),
            "relations_all": rel_json(store.relations(current_only=False)),
            "sample": sample,
            "note_ids_differ_from_notes": note_ids_differ,
            "search": {term: [n.id for n in store.search(term)] for term in SEARCH_TERMS},
            "runs": sorted(reduced, key=lambda r: r["name"]),
            "runs_order": [names[r["id"]] for r in runs],
            "current_runs": sorted([[by_id[i]["thinker"], by_id[i]["frame_key"], by_id[i]["input_hash"]]
                                    for i in current_runs if i in by_id]),
            "current_runs_unknown": len([i for i in current_runs if i not in by_id]),
            "doctor": check_board(store, now=Clock.at),
            "doctor_two_hours_later": check_board(store, now=Clock.at + timedelta(hours=2)),
        }
    finally:
        store.close()
    return rename(result, names, str(env.work.resolve()), str(env.work))


def rename(obj: Any, names: dict[str, str], *paths: str) -> Any:
    """Run ids to stable names, everywhere, also inside strings and keys; the work folder to <work>."""
    ids = sorted(names, key=len, reverse=True)
    pattern = re.compile(r"(?<![\w~])(" + "|".join(map(re.escape, ids)) + r")(?![\w~])") if ids else None

    def text(value: str) -> str:
        for path in paths:
            value = value.replace(path, "<work>")
        if pattern is not None and "r_" in value:
            value = pattern.sub(lambda m: names[m.group(1)], value)
        return value

    def walk(value: Any) -> Any:
        if isinstance(value, str):
            return text(value)
        if isinstance(value, dict):
            return {text(k): walk(v) for k, v in value.items()}
        if isinstance(value, list | tuple):
            return [walk(v) for v in value]
        return value

    return walk(obj)


def dump(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


def build_fixture_once(work: Path) -> Path:
    from fixtures.build_fixture import build_fixture

    target = work / "_fixture"
    if target.exists():
        shutil.rmtree(target)
    build_fixture(target)
    return target


def run_scenario(name: str, work: Path, fixture: Path) -> dict[str, Any]:
    env = Env(work / name, fixture)
    steps = scenarios()[name]
    log = run_steps(env, steps)
    # board_measure.py needs the configuration to time the export of this board
    Path(f"{env.board_path}.repo.json").write_text(dump(env.config), encoding="utf-8")
    return normalize(env, log)


# ---- comparing two folders of results ----

def short(value: Any, width: int = 70) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return text if len(text) <= width else text[: width - 3] + "..."


def _key_of(items: list[Any]) -> str | None:
    if not items or not all(isinstance(i, dict) for i in items):
        return None
    if all("id" in i for i in items):
        return "id"
    if all({"from", "to", "type"} <= i.keys() for i in items):
        return "relation"
    if all("name" in i for i in items):
        return "name"
    return None


def _key(how: str, item: dict[str, Any]) -> str:
    if how == "relation":
        return f"{item['from']}->{item['to']}:{item['type']}:{item.get('selector', '')}"
    return str(item[how])


def diff(a: Any, b: Any, path: str = "") -> list[str]:
    """The JSON paths where a and b differ. Lists of notes, relations or runs are matched by their key, so one
    extra item is one difference and not a shift of all after it."""
    if type(a) is not type(b):
        return [f"{path or '/'}: {short(a)} != {short(b)}"]
    if isinstance(a, dict):
        out = []
        for key in sorted(a.keys() | b.keys()):
            if key not in b:
                out.append(f"{path}/{key}: only in A: {short(a[key])}")
            elif key not in a:
                out.append(f"{path}/{key}: only in B: {short(b[key])}")
            else:
                out += diff(a[key], b[key], f"{path}/{key}")
        return out
    if isinstance(a, list):
        how = _key_of(a)
        if how and how == _key_of(b):
            map_a, map_b = {_key(how, i): i for i in a}, {_key(how, i): i for i in b}
            if len(map_a) == len(a) and len(map_b) == len(b):
                out = diff(map_a, map_b, path)
                if not out and list(map_a) != list(map_b):
                    out.append(f"{path}: same items, other order")
                return out
        if len(a) != len(b):
            only_a = [i for i in a if i not in b][:3]
            only_b = [i for i in b if i not in a][:3]
            return [f"{path}: {len(a)} items != {len(b)} items; only in A {short(only_a)}; only in B {short(only_b)}"]
        out = []
        for index, (x, y) in enumerate(zip(a, b, strict=True)):
            out += diff(x, y, f"{path}[{index}]")
        if out and sorted(map(dump, a)) == sorted(map(dump, b)):
            return [f"{path}: same items, other order"]
        return out
    return [] if a == b else [f"{path or '/'}: {short(a)} != {short(b)}"]


def compare(dir_a: Path, dir_b: Path, limit: int = 40) -> int:
    differ = False
    for name in sorted({p.name for p in dir_a.glob("*.json")} | {p.name for p in dir_b.glob("*.json")}):
        fa, fb = dir_a / name, dir_b / name
        if not fa.exists() or not fb.exists():
            print(f"{name}: only in {'B' if not fa.exists() else 'A'}")
            differ = True
            continue
        found = diff(json.loads(fa.read_text(encoding="utf-8")), json.loads(fb.read_text(encoding="utf-8")))
        if not found:
            print(f"{name}: equal")
            continue
        differ = True
        print(f"{name}: {len(found)} differences")
        for line in found[:limit]:
            print(f"  {line}")
        if len(found) > limit:
            print(f"  ... and {len(found) - limit} more")
    return 1 if differ else 0


# ---- a process that stops (PLAN step 5c) ----

STOPS = [
    # (scenario, step at which the stop is armed, stop point, thinker or None for any, nth matching call)
    ("first_run", 0, "after_start_run", None, 1),
    ("first_run", 0, "in_gate", None, 1),
    ("first_run", 0, "before_finish_run", None, 1),
    ("first_run", 0, "after_start_run", "rank.score", 1),
    ("first_run", 0, "in_gate", "rank.score", 1),
    ("first_run", 0, "before_finish_run", "rank.score", 1),
    ("retry", 2, "after_start_run", "h.items", 1),
    ("retry", 2, "in_gate", "h.items", 1),
    ("retry", 2, "before_finish_run", "h.items", 1),
]


def arm(point: str, thinker: str | None, nth: int, mark: Path) -> None:
    """Make the process die at one write of a run. The hooks sit on method names both sides keep."""
    from checky.board.gate import WriteGate
    from checky.board.store import Board

    state = {"n": 0, "thinker_of": {}, "submit": None}

    def die(where: str) -> None:
        mark.write_text(json.dumps({"fired": where}), encoding="utf-8")
        os._exit(STOP_CODE)

    def counts(who: str | None) -> bool:
        if thinker not in (None, who):
            return False
        state["n"] += 1
        return state["n"] == nth

    start_run = Board.start_run

    def start_run_hook(self, run, *a, **kw):
        result = start_run(self, run, *a, **kw)
        who = run.get("thinker") if isinstance(run, dict) else kw.get("thinker")
        if isinstance(run, dict):
            state["thinker_of"][run.get("id")] = who
            if isinstance(result, str):  # a retry may get another id than the one that was asked for
                state["thinker_of"][result] = who
        if point == "after_start_run" and counts(who):
            die(f"after start_run of {who}")
        return result

    Board.start_run = start_run_hook
    if point == "before_finish_run":
        finish_run = Board.finish_run

        def finish_run_hook(self, run_id, *a, **kw):
            who = state["thinker_of"].get(run_id)
            if counts(who):
                die(f"before finish_run of {who}")
            return finish_run(self, run_id, *a, **kw)

        Board.finish_run = finish_run_hook
    if point == "in_gate":
        submit, insert_note = WriteGate.submit, Board.insert_note

        def submit_hook(self, *a, **kw):
            who = kw.get("thinker_id")
            state["submit"] = {"thinker": who, "armed": counts(who)}
            try:
                return submit(self, *a, **kw)
            finally:
                if state["submit"]["armed"]:
                    die(f"at the end of WriteGate.submit of {who}, which inserted no note")
                state["submit"] = None

        def insert_note_hook(self, note, *a, **kw):
            result = insert_note(self, note, *a, **kw)
            if state["submit"] is not None and state["submit"]["armed"]:
                die(f"in WriteGate.submit of {state['submit']['thinker']}, after its first note was inserted")
            return result

        WriteGate.submit, Board.insert_note = submit_hook, insert_note_hook


def child(spec: dict[str, Any]) -> None:
    """The process that is stopped: the steps before the armed one, then the armed one until the hook fires."""
    env = Env(Path(spec["work"]), Path(spec["fixture"]))
    steps = scenarios()[spec["scenario"]]
    run_steps(env, steps, 0, spec["step"])
    arm(spec["point"], spec["thinker"], spec["nth"], Path(spec["work"]) / "stop.json")
    run_steps(env, steps, spec["step"], spec["step"] + 1)
    sys.exit(0)  # the hook never fired


def doctor_now(env: Env) -> dict[str, list[str]]:
    from checky.board.doctor import check_board
    from checky.board.store import Board

    store = Board(env.board_path)
    try:
        return {"now": rename(check_board(store, now=Clock.at), {}, str(env.work)),
                "two_hours_later": rename(check_board(store, now=Clock.at + timedelta(hours=2)), {}, str(env.work))}
    finally:
        store.close()


def content_of(result: dict[str, Any]) -> dict[str, Any]:
    """What a reader sees, without the record of the runs: a stopped attempt stays in that record on purpose."""
    out = {k: v for k, v in result.items() if k not in ("steps", "runs", "runs_order", "doctor",
                                                          "doctor_two_hours_later")}
    export = dict(out.get("export") or {})
    manifest = export.get("shop/manifest.json")
    if isinstance(manifest, dict):
        export["shop/manifest.json"] = {k: v for k, v in manifest.items() if k not in ("runs", "usage")}
    out["export"] = export
    return out


def stop_mode(tree: Path, work: Path, fixture: Path) -> dict[str, Any]:
    references = {}
    cases = []
    for scenario, step, point, thinker, nth in STOPS:
        if scenario not in references:
            references[scenario] = run_scenario(scenario, work / "reference", fixture)
        case_work = work / f"stop-{scenario}-{point}-{thinker or 'first'}"
        spec = {"work": str(case_work), "fixture": str(fixture), "scenario": scenario, "step": step,
                "point": point, "thinker": thinker, "nth": nth}
        started = time.monotonic()
        proc = subprocess.run([sys.executable, __file__, "--tree", str(tree), "--_child", json.dumps(spec)],
                              capture_output=True, text=True)
        case: dict[str, Any] = {"scenario": scenario, "step": scenarios()[scenario][step][0], "point": point,
                                "thinker": thinker, "nth": nth, "exit_code": proc.returncode}
        if proc.returncode != STOP_CODE:
            case["error"] = "the hook did not fire" if proc.returncode == 0 else proc.stderr.strip().splitlines()[-5:]
            cases.append(case)
            continue
        case["fired"] = json.loads((case_work / "stop.json").read_text(encoding="utf-8"))["fired"]
        env = Env(case_work)
        steps = scenarios()[scenario]
        Clock.step(step)
        case["doctor_after_stop"] = doctor_now(env)
        log = run_steps(env, steps, step, step + 1)
        case["next_run"] = log[0]["result"]
        case["doctor_after_next_run"] = doctor_now(env)
        log += run_steps(env, steps, step + 1)
        final = normalize(env, [])
        reference = dict(references[scenario], steps=[])
        found = diff(reference, final)
        case["equals_uninterrupted"] = not found
        case["differences"] = found[:25] + ([f"... and {len(found) - 25} more"] if len(found) > 25 else [])
        content = diff(content_of(reference), content_of(final))
        case["content_equals_uninterrupted"] = not content
        case["content_differences"] = content[:25]
        case["seconds"] = round(time.monotonic() - started, 1)
        cases.append(case)
        print(f"stop {scenario} {point} {thinker or 'first'}: equal={case['equals_uninterrupted']}", file=sys.stderr)
    return {"cases": cases,
            "note": "doctor 'now' is checked at the time of the stopped step, 'two_hours_later' two hours after it, "
                    "when a run still marked as running is reported. The next run is the stopped step again, at "
                    "the same clock. The final result is compared without the step log with the uninterrupted "
                    "scenario on a board of its own: in full (equals_uninterrupted) and without the record of "
                    "the runs, the doctor and the run list and usage of the manifest "
                    "(content_equals_uninterrupted)."}


# ---- a large board for timing ----

def scale(board_out: Path, moves: int, questions: int, work: Path) -> dict[str, Any]:
    fixture = build_fixture_once(work)
    env = Env(work / "scale", fixture)
    for suffix in ("", "-wal", "-shm"):
        Path(f"{board_out}{suffix}").unlink(missing_ok=True)
    shutil.rmtree(board_out.with_suffix(".att"), ignore_errors=True)
    env.board_path = board_out
    times: dict[str, Any] = {}
    k = 0

    def timed(fn):
        nonlocal k
        Clock.step(k)
        k += 1
        t0 = time.perf_counter()
        fn()
        return time.perf_counter() - t0

    times["first_full_run_s"] = round(timed(env.analysis), 3)
    times["unchanged_run_s"] = round(timed(env.analysis), 3)
    per_move = [timed(lambda i=i: (env.move_head(i), env.analysis())) for i in range(1, moves + 1)]
    times["head_moves"] = {"count": moves, "total_s": round(sum(per_move), 3),
                           "median_s": round(sorted(per_move)[len(per_move) // 2], 3) if per_move else None}
    per_question = [timed(lambda i=i: env.ask(f"Which modules depend on each other in a cycle? ({i})"))
                    for i in range(1, questions + 1)]
    times["questions"] = {"count": questions, "total_s": round(sum(per_question), 3),
                          "median_s": round(sorted(per_question)[len(per_question) // 2], 3) if per_question else None}
    sidecar = Path(f"{board_out}.repo.json")
    sidecar.write_text(dump(env.config), encoding="utf-8")
    return {"board": str(board_out), "config": str(sidecar), "times_machine_dependent": times}


# ---- command line ----

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tree", help="the checkout whose src/ and tests/ are used")
    parser.add_argument("--out", help="folder for the scenario files, or the file of --stop and --scale")
    parser.add_argument("--only", help="comma separated scenario names")
    parser.add_argument("--work", help="folder for boards and clones (default: <out>.work)")
    parser.add_argument("--compare", nargs=2, metavar=("DIR_A", "DIR_B"))
    parser.add_argument("--stop", action="store_true", help="PLAN step 5c: stop the process at each write of a run")
    parser.add_argument("--scale", action="store_true", help="build a large board for board_measure.py")
    parser.add_argument("--board-out", help="--scale: where the board goes")
    parser.add_argument("--moves", type=int, default=30)
    parser.add_argument("--questions", type=int, default=QUESTIONS)
    parser.add_argument("--_child", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.compare:
        return compare(Path(args.compare[0]), Path(args.compare[1]))
    if not args.tree:
        parser.error("--tree is required")
    if args._child:
        spec = json.loads(args._child)
        load_tree(args.tree, Path(spec["work"]).parent)
        freeze_clock()
        child(spec)
        return 0
    if not args.out and not args.board_out:
        parser.error("--out is required")
    out = Path(args.out or args.board_out).resolve()
    work = Path(args.work).resolve() if args.work else out.with_name(out.name + ".work")
    work.mkdir(parents=True, exist_ok=True)
    tree = load_tree(args.tree, work)
    freeze_clock()
    started = time.monotonic()

    if args.scale:
        if not args.board_out:
            parser.error("--scale needs --board-out")
        result = scale(Path(args.board_out).resolve(), args.moves, args.questions, work)
        result["tree"] = str(tree)
        text = dump(result)
        if args.out:
            Path(args.out).write_text(text, encoding="utf-8")
        print(text, end="")
        return 0
    fixture = build_fixture_once(work)
    if args.stop:
        result = stop_mode(tree, work, fixture)
        result["seconds"] = round(time.monotonic() - started, 1)
        out.write_text(dump(result), encoding="utf-8")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    names = args.only.split(",") if args.only else list(scenarios())
    for name in names:
        t0 = time.monotonic()
        (out / f"{name}.json").write_text(dump(run_scenario(name, work, fixture)), encoding="utf-8")
        print(f"{name}: {time.monotonic() - t0:.1f}s", file=sys.stderr)
    print(f"all: {time.monotonic() - started:.1f}s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
