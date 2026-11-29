"""What a view needs to show the state of the system: the catalogue, the rounds, the budget and the status file."""

from __future__ import annotations

import json
import threading

import yaml
from typer.testing import CliRunner

from checky import export
from checky.board.lock import board_in_use
from checky.board.store import Board
from checky.cli import app
from checky.commands import watch
from checky.commands.rebuild import set_aside
from checky.config import RepoConfig
from checky.llm.gateway import FakeGateway
from checky.llm.usage import UsageLog, budget_state, now_iso
from checky.runner.runner import discover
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
    assert sources["git clone"] == ["feed.docs", "feed.git"]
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


def test_a_round_that_breaks_does_not_stay_running(shop_config, tmp_path, monkeypatch):
    status = Recorded(tmp_path / "shop.status.json")
    monkeypatch.setattr("checky.runner.runner.Runner._round", lambda self: 1 / 0)
    try:
        run_pipeline(shop_config, tmp_path / "shop.sqlite", status=status)
    except ZeroDivisionError:
        pass
    assert status.states[-1]["state"] == "idle"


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
