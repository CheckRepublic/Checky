"""What a view needs to show the state of the system: the catalogue, the rounds, the budget and the status file."""

from __future__ import annotations

import json
import logging
import threading
import time

import yaml
from typer.testing import CliRunner

from checky import export
from checky.board.lock import board_in_use
from checky.board.model import ALWAYS, Note, subject
from checky.board.store import Board
from checky.cli import app
from checky.commands import watch
from checky.commands.rebuild import set_aside
from checky.config import RepoConfig
from checky.llm.gateway import FakeGateway
from checky.llm.usage import UsageLog, budget_state, now_iso
from checky.runner.manifest import Thinker, needs
from checky.runner.runner import Runner, discover
from checky.runner.status import StatusFile
from conftest import run_pipeline
from fixtures.build_fixture import fixture_config_dict


class Recorded(StatusFile):
    """A status file that also remembers every state it wrote."""

    def __init__(self, path):
        super().__init__(path)
        self.states: list[dict] = []

    def write(self, *, often: bool = False, **fields):
        super().write(**fields)  # every call is written here, so the test sees each one
        self.states.append(json.loads(self.path.read_text(encoding="utf-8")))


def test_a_thinker_without_input_kinds_names_what_it_reads():
    assert [t.id for t in discover() if not t.consumes and not t.sources] == []


def test_the_manifest_holds_the_catalogue_a_view_draws_the_pipeline_from(shop_board, shop_config, tmp_path):
    board, _runner = shop_board
    manifest = json.loads((export.export_board(shop_config, board, None, tmp_path) / "manifest.json").read_text())
    thinkers = {t["id"]: t for t in manifest["thinkers"]}
    assert set(thinkers) == {t.id for t in discover()}
    assert thinkers["detector.structure"]["consumes"][0] == {"kind": "code.dependency_graph", "optional": False}
    assert thinkers["feed.git"]["produces"] == ["git.commit", "repo.snapshot"]
    assert {"level": 0, "name": "observation"} in manifest["levels"]
    sources = {s["name"]: s["thinkers"] for s in manifest["sources"]}
    assert sources["git clone"] == ["feed.docs", "feed.git", "drift.cause"]
    assert sources["question of a user"] == ["answer.agent"]  # a command writes the question, no thinker
    assert set(manifest["budget"]) == {"anthropic", "typesafe"}


def test_a_round_is_remembered_and_its_runs_name_it(shop_config, tmp_path):
    board, runner = run_pipeline(shop_config, tmp_path / "shop.sqlite", source="watch")
    manifest = export.build_manifest(shop_config, board, runner.frames, {})
    assert [r["source"] for r in manifest["rounds"]] == ["watch"]
    only = manifest["rounds"][0]
    assert {run["round"] for run in manifest["runs"]} == {only["id"]}
    assert all(only["started_at"] <= run["started_at"] <= run["finished_at"] <= only["finished_at"]
               for run in manifest["runs"])
    # a round that runs nothing is not remembered
    run_pipeline(shop_config, tmp_path / "shop.sqlite")
    assert len(board.get_meta("rounds")) == 1
    board.close()


def test_a_question_round_that_overlaps_another_round_keeps_only_its_own_runs(shop_config, tmp_path):
    """A question takes no lock, so its round can enclose a round of the watcher. It names its runs; the time
    window alone gave it every run of the watcher that started meanwhile."""
    board, runner = run_pipeline(shop_config, tmp_path / "shop.sqlite", source="watch")
    (watched,) = board.get_meta("rounds")
    runs = board.runs()
    own = runs[0]["id"]
    asked = {"id": "2000-01-01T00:00:00Z", "source": "ask", "started_at": "2000-01-01T00:00:00Z",
             "finished_at": "2999-01-01T00:00:00Z", "runs": [own]}
    board.set_meta("rounds", [watched, asked])
    manifest = export.build_manifest(shop_config, board, runner.frames, {})
    placed = {run["id"]: shown["round"] for run, shown in zip(runs, manifest["runs"], strict=True)}
    assert placed[own] == asked["id"]
    assert {placed[run["id"]] for run in runs[1:]} == {watched["id"]}
    assert all("runs" not in r for r in manifest["rounds"])  # the list stays on the board
    board.close()


def test_the_status_file_follows_a_round_and_ends_idle(shop_config, tmp_path):
    status = Recorded(tmp_path / "shop.status.json")
    board, runner = run_pipeline(shop_config, tmp_path / "shop.sqlite", status=status)
    board.close()
    first, last = status.states[0], status.states[-1]
    assert first["state"] == "running" and first["source"] == "run" and first["current"] is None
    running = [s for s in status.states if s["current"]]
    assert {s["current"]["thinker"] for s in running} == {r["thinker"] for r in runner.report}
    assert all(0 < s["step"] <= s["steps"] for s in running)
    # judge.finding says how many findings it has asked about
    assert any(s["current"]["thinker"] == "judge.finding" and s["current"]["total"] for s in running)
    assert last["state"] == "idle" and last["current"] is None and last["ran"] == len(runner.report)
    assert last["finished_at"] >= first["round_started_at"]


def test_a_round_that_breaks_does_not_stay_running_and_says_why(shop_config, tmp_path, monkeypatch):
    status = Recorded(tmp_path / "shop.status.json")
    monkeypatch.setattr("checky.runner.runner.Runner._round", lambda self: 1 / 0)
    try:
        run_pipeline(shop_config, tmp_path / "shop.sqlite", status=status)
    except ZeroDivisionError:
        pass
    # a round that broke says so and why, instead of looking like one that ended well
    assert status.states[-1]["state"] == "failed"
    assert status.states[-1]["error"] == "ZeroDivisionError: division by zero"
    assert status.states[-1]["current"] is None


def test_frequent_progress_is_not_written_every_time(tmp_path):
    status = StatusFile(tmp_path / "s.json")
    status.write(step=1)
    status.write(often=True, step=2)  # a moment after the last write: kept, not written
    assert json.loads(status.path.read_text())["step"] == 1
    status.write(state="idle")
    assert json.loads(status.path.read_text())["step"] == 2


def test_the_budget_state_counts_all_and_today(tmp_path):
    log = UsageLog(tmp_path / "usage.jsonl", {"anthropic": 10.0, "typesafe": 2.0}, {"anthropic": 1.0})
    lines = [{"timestamp": "2020-01-01T00:00:00Z", "provider": "anthropic", "cost_usd": 0.5},
             {"timestamp": now_iso(), "provider": "anthropic", "cost_usd": 0.25}]
    log.path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    state = budget_state(log)
    assert state["anthropic"] == {"budget_usd": 10.0, "limit_usd": 9.0, "per_day_usd": 1.0, "spent_usd": 0.75,
                                  "spent_today_usd": 0.25}
    assert state["typesafe"]["per_day_usd"] is None and state["typesafe"]["spent_usd"] == 0.0


def test_watch_once_runs_one_round_and_writes_the_status_beside_the_export(shop, tmp_path, monkeypatch):
    repo_file = tmp_path / "shop.yaml"
    repo_file.write_text(yaml.safe_dump(fixture_config_dict(shop["repo"], shop["cache"])), encoding="utf-8")
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    monkeypatch.setenv("CHECKY_BOARDS", str(tmp_path / "boards"))
    monkeypatch.setattr(watch, "fetch_clone", lambda cfg, say: None)
    monkeypatch.setattr(watch, "fetch_github", lambda cfg, say: None)
    result = CliRunner().invoke(app, ["watch", str(repo_file), "--llm", "fake", "--once", "--results",
                                      str(tmp_path / "results")])
    assert result.exit_code == 0 and result.output.count("exported to") == 1
    status = json.loads((tmp_path / "results" / "shop.status.json").read_text(encoding="utf-8"))
    assert status["state"] == "idle" and status["source"] == "once" and status["ran"] > 0
    manifest = json.loads((tmp_path / "results" / "shop" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["rounds"][0]["source"] == "once"


def test_the_watcher_says_in_the_status_file_that_it_fetches(shop, tmp_path, monkeypatch):
    repo_file = tmp_path / "shop.yaml"
    repo_file.write_text(yaml.safe_dump(fixture_config_dict(shop["repo"], shop["cache"])), encoding="utf-8")
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    monkeypatch.setenv("CHECKY_BOARDS", str(tmp_path / "boards"))
    results = tmp_path / "results"
    seen = []

    def fetch_github(cfg, say):
        say("pulls: 12 rows, 0.1s")
        status = json.loads((results / "shop.status.json").read_text(encoding="utf-8"))
        seen.append((status["state"], status["source"], status["phase"], status["detail"]))

    monkeypatch.setattr(watch, "fetch_clone", lambda cfg, say: None)
    monkeypatch.setattr(watch, "fetch_github", fetch_github)
    monkeypatch.setattr(watch, "fetch_reviews", lambda cfg, say: None)
    fetch_github.__name__ = "fetch_github"
    result = CliRunner().invoke(app, ["watch", str(repo_file), "--llm", "fake", "--once", "--results", str(results)])
    assert result.exit_code == 0, result.output
    # the line of the fetch goes out with the next write: at most half a second later, or with the heartbeat
    assert seen == [("running", "once", "fetching pull requests, issues and CI runs from GitHub", None)]
    assert json.loads((results / "shop.status.json").read_text(encoding="utf-8"))["state"] == "idle"


def test_a_rebuild_sets_the_board_aside_and_a_restore_switches_back(shop, tmp_path, monkeypatch):
    repo_file = tmp_path / "shop.yaml"
    repo_file.write_text(yaml.safe_dump(fixture_config_dict(shop["repo"], shop["cache"])), encoding="utf-8")
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    results = tmp_path / "results"
    board_file = tmp_path / "data" / "boards" / "shop.sqlite"
    run = ["--llm", "fake", "--results", str(results)]

    def manifest():
        return json.loads((results / "shop" / "manifest.json").read_text(encoding="utf-8"))

    assert CliRunner().invoke(app, ["run", str(repo_file), *run]).exit_code == 0
    first_round = manifest()["rounds"][0]["id"]
    assert manifest()["backups"] == []

    # everything is computed again on a new board, and the old one waits in a backup
    result = CliRunner().invoke(app, ["rebuild", str(repo_file), "--no-fetch", *run])
    assert result.exit_code == 0, result.output
    rebuilt = manifest()
    assert [r["source"] for r in rebuilt["rounds"]] == ["rebuild"]
    assert len(rebuilt["runs"]) == len([r for r in rebuilt["runs"] if r["round"]])  # no run of the old board is left
    (backup,) = rebuilt["backups"]
    kept = tmp_path / "data" / "backup" / "shop" / backup["id"]
    assert (kept / "board.sqlite").is_file() and (kept / "board.att").is_dir() and board_file.is_file()

    # the switch back puts the first board in place and sets the rebuilt one aside
    result = CliRunner().invoke(app, ["restore", str(repo_file), backup["id"], "--results", str(results)])
    assert result.exit_code == 0, result.output
    restored = manifest()
    assert restored["rounds"][0]["id"] == first_round and len(restored["backups"]) == 1
    assert restored["backups"][0]["id"] != backup["id"] and not kept.exists()

    assert CliRunner().invoke(app, ["restore", str(repo_file), "20200101T000000Z"]).exit_code == 1
    assert CliRunner().invoke(app, ["restore", str(repo_file), "../../boards"]).exit_code == 1


def test_a_set_aside_waits_for_a_question_that_has_the_board_open(tmp_path, monkeypatch):
    """A question holds the open lock shared until its board is closed: moving the files under it would let
    its close delete the -wal and -shm of the board that takes their place."""
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    board_file = tmp_path / "data" / "boards" / "shop.sqlite"
    board_file.parent.mkdir(parents=True)
    Board(board_file).close()
    moved: list[str | None] = []
    with board_in_use(board_file) as usable:
        assert usable
        mover = threading.Thread(target=lambda: moved.append(set_aside("shop", board_file)))
        mover.start()
        mover.join(0.5)
        assert mover.is_alive() and board_file.is_file()  # it waits while the question has the board open
    mover.join(10)
    assert not mover.is_alive() and moved[0] and not board_file.exists()
    assert (tmp_path / "data" / "backup" / "shop" / moved[0] / "board.sqlite").is_file()


def test_a_round_without_change_writes_the_export_again_after_new_export_code(shop, tmp_path, monkeypatch):
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    board_file, results = tmp_path / "shop.sqlite", tmp_path / "results"
    manifest = results / "shop" / "manifest.json"
    assert watch.cycle(cfg, board_file, FakeGateway(), results=results, say=lambda _line: None)
    assert json.loads(manifest.read_text())["export_code"] == export.export_code()
    # nothing new: the export stays
    assert not watch.cycle(cfg, board_file, FakeGateway(), results=results, say=lambda _line: None)
    # a deploy changed what the export holds: the same board is exported again, without a run
    monkeypatch.setattr(export, "export_code", lambda: "other")
    assert watch.cycle(cfg, board_file, FakeGateway(), results=results, say=lambda _line: None)
    assert json.loads(manifest.read_text())["export_code"] == "other"


def test_checky_catalog_pipeline_prints_what_the_manifest_states(shop_board, shop_config, tmp_path):
    # the dashboard draws the pipeline from this command, so it must say the same as an export of this code
    result = CliRunner().invoke(app, ["catalog", "--pipeline"])
    assert result.exit_code == 0
    printed = json.loads(result.output)
    board, _runner = shop_board
    manifest = json.loads((export.export_board(shop_config, board, None, tmp_path) / "manifest.json").read_text())
    assert printed == {key: manifest[key] for key in ("thinkers", "levels", "sources")}


def test_a_rebuild_says_what_it_does_before_the_first_thinker_runs(shop, tmp_path, monkeypatch):
    repo_file = tmp_path / "shop.yaml"
    repo_file.write_text(yaml.safe_dump(fixture_config_dict(shop["repo"], shop["cache"])), encoding="utf-8")
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    results = tmp_path / "results"
    seen = []

    def fetch(what):
        # what a reader of the status file sees while the sources are fetched, before any thinker runs
        def run(cfg, say):
            status = json.loads((results / "shop.status.json").read_text(encoding="utf-8"))
            seen.append((what, status["state"], status["source"], status["phase"]))
        return run

    monkeypatch.setattr("checky.commands.rebuild.fetch_clone", fetch("clone"))
    monkeypatch.setattr("checky.commands.rebuild.fetch_github", fetch("github"))
    monkeypatch.setattr("checky.commands.rebuild.fetch_reviews", fetch("reviews"))
    result = CliRunner().invoke(app, ["rebuild", str(repo_file), "--llm", "fake", "--results", str(results)])
    assert result.exit_code == 0, result.output
    assert seen == [("clone", "running", "rebuild", "fetching the repository"),
                    ("github", "running", "rebuild", "fetching pull requests, issues and CI runs from GitHub"),
                    ("reviews", "running", "rebuild", "fetching reviews and discussions from GitHub")]
    status = json.loads((results / "shop.status.json").read_text(encoding="utf-8"))
    assert status["state"] == "idle" and status["phase"] is None and status["source"] == "rebuild"


def test_a_round_writes_its_runs_and_a_broken_run_with_its_traceback_to_the_log(shop_config, tmp_path, monkeypatch):
    from checky import logs

    monkeypatch.setenv("CHECKY_LOG_FILE", str(tmp_path / "checky.log"))
    root = logging.getLogger("checky")
    handlers = list(root.handlers)
    root.handlers = []
    try:
        logs.setup(["run", "shop"])
        monkeypatch.setattr("checky.thinkers.metric_change.MetricChange.run",
                            lambda self, ctx: (_ for _ in ()).throw(RuntimeError("the metric broke")))
        board, _runner = run_pipeline(shop_config, tmp_path / "shop.sqlite")
        board.close()
        for handler in root.handlers:
            handler.flush()
    finally:
        for handler in root.handlers:
            handler.close()
        root.handlers = handlers
    text = (tmp_path / "checky.log").read_text(encoding="utf-8")
    assert "checky run shop checky.runner: shop: round started by run" in text
    assert "shop parse.treesitter: run head done" in text
    # the full error, not only its first line, so a failure can be followed to its place in the code
    assert "ERROR   " in text and "shop metric.change: run head failed" in text
    assert "Traceback (most recent call last)" in text and "RuntimeError: the metric broke" in text
    assert "round by run ended" in text


def test_the_heartbeat_writes_while_a_long_step_says_nothing(tmp_path):
    status = StatusFile(tmp_path / "s.json")
    status.write(state="running", step=1)
    first = json.loads(status.path.read_text())["updated_at"]
    with status.alive(every=0.05):
        time.sleep(1.2)  # updated_at has whole seconds
    assert json.loads(status.path.read_text())["updated_at"] > first


def test_a_run_past_its_time_limit_ends_as_failed_and_the_others_go_on(shop_config, tmp_path, monkeypatch):
    from checky.thinkers.metric_change import MetricChange

    def slow(self, ctx):
        try:
            time.sleep(5)
        except Exception:  # a thinker that catches every error must not swallow the time limit
            pass

    monkeypatch.setattr(MetricChange, "run", slow)
    monkeypatch.setattr(MetricChange, "timeout_seconds", 1)
    board, runner = run_pipeline(shop_config, tmp_path / "shop.sqlite")
    board.close()
    lines = [line for line in runner.report if line["thinker"] == "metric.change"]
    assert lines and all(line["status"] == "failed" for line in lines)
    assert lines[0]["error"] == "stopped: timed out after 1 s, the time limit of metric.change"
    assert all(line["seconds"] < 3 for line in lines)
    # the thinkers that do not need it still ran
    assert any(line["thinker"] == "metric.structure" and line["status"] == "done" for line in runner.report)


def test_a_model_thinker_past_its_time_limit_keeps_what_it_has_and_the_next_run_asks_the_rest(shop_config, tmp_path):
    """Dropped, a run that needs longer than its limit starts from nothing in every round and never ends."""
    asked: list[str] = []

    class Feed(Thinker):
        id, type, level, stage, frame, produces = "t.feed", "feeder", 0, 1, "repo", ("persona",)

        def run(self, ctx):
            for pid in ("cto", "engineer", "operator"):
                ctx.emit(Note(kind="persona", summary=f"Persona {pid}", subject=[subject("persona", pid)],
                              payload={"persona_id": pid, "title": pid, "implicit_question": "What matters?"},
                              valid_from=ALWAYS))

    class Slow(Thinker):
        """One model call per persona. The second call of a run hangs."""

        id, type, level, stage, frame = "t.slow", "llm", 3, 1, "repo"
        consumes, produces = needs("persona"), ("metric.value",)
        timeout_seconds = 1

        def run(self, ctx):
            done = {n.payload["about"]: n for n in ctx.board.notes("metric.value", current_only=False)}
            calls = 0
            for persona in ctx.inputs("persona"):
                pid = persona.payload["persona_id"]
                if pid in done:
                    ctx.keep(done[pid])
                    continue
                if calls:
                    time.sleep(5)
                calls += 1
                asked.append(pid)
                answer = ctx.models.claude(system="s", user=pid, schema={"type": "object"}, fake=lambda: {"v": 1})
                ctx.emit(Note(kind="metric.value", summary=f"Answer about {pid}", valid_from=ALWAYS,
                              subject=[subject("repo", ctx.repo.name)],
                              payload={"metric": "repo.files", "scope": "repo", "value": answer.data["v"],
                                       "about": pid}), sources=[persona])

    def round_():
        store = Board(tmp_path / "board.sqlite")
        runner = Runner(shop_config, store, gateway=FakeGateway(), thinkers=[Feed(), Slow()], log=lambda _m: None)
        line = next(line for line in runner.run() if line["thinker"] == "t.slow")
        about = sorted(n.payload["about"] for n in store.notes("metric.value"))
        store.close()
        return line["status"], line["error"], about

    limit = "stopped: timed out after 1 s, the time limit of t.slow"
    assert round_() == ("partial", limit, ["cto"])
    assert round_() == ("partial", limit, ["cto", "engineer"])
    assert round_() == ("done", None, ["cto", "engineer", "operator"])
    assert asked == ["cto", "engineer", "operator"]  # every answer was asked once


def test_every_answer_of_a_decision_model_shows_in_the_status(shop_config, tmp_path):
    status = Recorded(tmp_path / "shop.status.json")
    board, _runner = run_pipeline(shop_config, tmp_path / "shop.sqlite", status=status)
    board.close()
    # triage.finding asks the decision model once per finding: the page sees each answer come in
    seen = [s["current"] for s in status.states if s["current"] and s["current"]["thinker"] == "triage.finding"]
    answered = [c for c in seen if c.get("calls")]
    assert answered, "no answer of the decision model reached the status"
    last = answered[-1]["last_call"]
    assert last["kind"] == "decision_model" and last["model"]
    assert last["answer"] and " = " in last["answer"]
    assert answered[-1]["calls"] == max(c["calls"] for c in answered)
