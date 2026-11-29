"""``checky ask`` end to end: stub notes on a board file, the fake gateway, the real command line."""

from __future__ import annotations

import fcntl
import json
import select
import subprocess
import sys
import time
from contextlib import ExitStack

import pytest
import yaml
from typer.testing import CliRunner

from checky.board.lock import board_files_lock
from checky.board.store import Board
from checky.cli import app
from checky.commands.ask import write_question
from checky.export import export_board
from checky.llm.gateway import FakeGateway
from checky.runner.runner import Runner
from checky.thinkers.answer_agent import AnswerAgent
from fixtures.build_fixture import fixture_config_dict
from reading_stubs import StubFeed, StubSnapshot, run_stubs


@pytest.fixture()
def cli(shop, shop_config, tmp_path, monkeypatch):
    """A board with the stub notes, a repo file, and a function that runs ``checky ask`` on them."""
    board_file = tmp_path / "board.sqlite"
    store = Board(board_file)
    run_stubs(shop_config, store, AnswerAgent())
    store.close()
    repo_file = tmp_path / "shop.yaml"
    repo_file.write_text(yaml.safe_dump(fixture_config_dict(shop["repo"], shop["cache"])), encoding="utf-8")
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    monkeypatch.setenv("CHECKY_RESULTS_DIR", str(tmp_path / "results"))
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    for key in ("CHECKY_LLM_MODE", "ANTHROPIC_API_KEY", "TYPESAFE_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    # the thinkers that write the inputs are stubs here, so the catalogue the command checks is stubbed too
    monkeypatch.setattr("checky.commands.ask.discover", lambda: [StubFeed(), StubSnapshot(), AnswerAgent()])

    def run(*args):
        return CliRunner().invoke(app, ["ask", str(repo_file), *args, "--board", str(board_file)])

    run.board_file, run.repo_file, run.results = board_file, repo_file, tmp_path / "results"
    return run


def test_prints_one_json_object_with_the_answer(cli):
    result = cli("Which modules depend on each other in a cycle?", "--persona", "engineer", "--json", "--llm", "fake")
    assert result.exit_code == 0, result.output
    out = json.loads(result.stdout)
    assert set(out) == {"question", "answer", "notes", "relations", "error", "usage"}
    assert out["error"] is None and out["usage"] == {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    question, answer = out["question"], out["answer"]
    assert question["kind"] == "question" and question["thinker"] == "ask.cli" and question["level"] == 0
    assert question["subject"] == [{"type": "persona", "ref": "engineer"}, {"type": "repo", "ref": "shop"}]
    assert question["payload"] == {"text": "Which modules depend on each other in a cycle?", "persona": "engineer",
                                   "scope": "", "as_of": None, "intent": "question", "saved": False}
    assert answer["kind"] == "answer" and answer["thinker"] == "answer.agent"
    assert answer["payload"]["question"] == question["id"] and answer["payload"]["persona"] == "engineer"
    assert [b["component"] for b in answer["payload"]["blocks"]] == ["FindingList", "Table", "Text"]
    shown = {r["to"] for r in out["relations"] if r["type"] == "relates_to"}
    assert shown and {n["id"] for n in out["notes"]} == shown
    assert set(answer["payload"]["blocks"][0]["notes"]) <= shown
    assert {"from": answer["id"], "to": question["id"], "type": "answers", "selector": "", "confidence": None} in out["relations"]

    store = Board(cli.board_file)
    assert store.get(question["id"]).valid_from == question["valid_from"] and question["valid_from"].startswith("20")
    runs = {r["thinker"]: r for r in store.runs()}
    assert runs["ask.cli"]["type"] == "feeder" and runs["ask.cli"]["output_ids"] == [question["id"]]
    assert runs["ask.cli"]["status"] == "done" and runs["answer.agent"]["output_ids"] == [answer["id"]]
    store.close()
    exported = json.loads((cli.results / "shop" / "notes" / "answer.json").read_text())
    assert [(n["id"], n["current"]) for n in exported["notes"]] == [(answer["id"], True)]
    assert question["id"] in {n["id"] for n in json.loads((cli.results / "shop" / "notes" / "question.json").read_text())["notes"]}


def test_two_typed_questions_in_a_row_both_stay_current(cli):
    first = json.loads(cli("Which modules depend on each other in a cycle?", "--json", "--llm", "fake").stdout)
    second = json.loads(cli("Where is the hotspot in orders?", "--json", "--llm", "fake").stdout)
    assert first["error"] is None and second["error"] is None
    asked = [first["question"]["id"], second["question"]["id"]]

    store = Board(cli.board_file)
    assert {n.id for n in store.notes("question")} == set(asked)  # the second run did not replace the first question
    runs = [r for r in store.runs() if r["thinker"] == "ask.cli"]
    assert [r["output_ids"] for r in runs] == [asked[:1], sorted(asked)]  # each run keeps the questions before it
    answers = {n.payload["question"]: n for n in store.notes("answer")}
    assert set(answers) == set(asked)
    kept = answers[asked[0]]
    assert kept.id == first["answer"]["id"] and second["answer"]["id"] == answers[asked[1]].id  # kept, not built again
    # the relations of the kept answer belong to the current run of answer.agent, so every read still follows them
    assert [r.to_json() for r in store.outgoing(kept.id)] == first["relations"]
    assert [r.src for r in store.incoming(asked[0], "answers")] == [kept.id]
    store.close()
    exported = json.loads((cli.results / "shop" / "notes" / "question.json").read_text())["notes"]
    assert {n["id"] for n in exported if n["current"]} == set(asked)
    exported = json.loads((cli.results / "shop" / "relations.json").read_text())
    relations = exported["relations"] if isinstance(exported, dict) else exported
    assert {r["to"] for r in relations if r["type"] == "answers"} == set(asked)


def test_saved_questions_of_the_feeder_and_typed_questions_are_both_answered(cli, shop_config):
    saved = ("What should we fix first?", "1970-01-01T00:00:00Z", "cto")
    store = Board(cli.board_file)
    run_stubs(shop_config, store, AnswerAgent(), questions=[saved])  # as feed.config writes the saved questions of the repo file
    store.close()

    out = json.loads(cli("Which modules depend on each other in a cycle?", "--json", "--llm", "fake").stdout)
    assert out["error"] is None
    store = Board(cli.board_file)
    questions = {n.thinker: n for n in store.notes("question")}
    assert set(questions) == {"s.feed", "ask.cli"}
    answered = {n.payload["question"] for n in store.notes("answer")}
    assert answered == {questions["s.feed"].id, questions["ask.cli"].id}  # answer.agent sees both sources

    # a second typed question: the saved one and the first typed one keep their answers
    before = {n.id for n in store.notes("answer")}
    store.close()
    assert json.loads(cli("Where is the hotspot in orders?", "--json", "--llm", "fake").stdout)["error"] is None
    store = Board(cli.board_file)
    assert len(store.notes("question")) == 3 and before < {n.id for n in store.notes("answer")}
    assert len(store.notes("answer")) == 3
    store.close()


def test_saves_scopes_and_prints_text(cli):
    result = cli("How is orders doing?", "--scope", "module:orders", "--as-of", "2025-06-01", "--save", "--llm", "fake",
                 "--no-export")
    assert result.exit_code == 0, result.output
    assert "Question: How is orders doing?" in result.stdout and "Answer: How is orders doing?" in result.stdout
    assert "1. FindingList" in result.stdout and "notes of metric.value" in result.stdout
    assert not cli.results.exists()
    store = Board(cli.board_file)
    [question] = store.notes("question")
    assert question.payload["saved"] is True and question.payload["scope"] == "module:orders"
    assert question.subject == [{"type": "repo", "ref": "shop"}]  # no persona given: the agent decides
    [answer] = store.notes("answer")
    assert answer.payload["persona"] in ("cto", "engineer")
    shown = store.get_many(r.dst for r in store.outgoing(answer.id, "relates_to"))
    assert shown and all(n.valid_from <= "2025-06-01" for n in shown)  # as of that day the later snapshot did not exist
    store.close()


def test_the_export_marks_what_a_stale_answer_still_shows(cli, shop_config):
    assert cli("Which modules depend on each other in a cycle?", "--json", "--llm", "fake").exit_code == 0
    store = Board(cli.board_file)
    # A ranked finding is replaced and the agent does not run. It stays in the catalogue, as with
    # "--only": a thinker that is left out of the catalogue would not be live, and its answer would leave the view.
    runner = Runner(shop_config, store, gateway=FakeGateway(), log=lambda _line: None, only={"s.feed", "s.snapshot"},
                    thinkers=[StubFeed(), StubSnapshot(score=0.43), AnswerAgent()])
    runner.run()
    export_board(shop_config, store, runner.frames, cli.results)
    store.close()
    ranked = json.loads((cli.results / "shop" / "notes" / "finding.ranked.json").read_text())["notes"]
    stale = [n for n in ranked if not n["current"]]
    assert len(ranked) == 5 and len(stale) == 1 and stale[0]["payload"]["score"] == 0.42
    [answer] = json.loads((cli.results / "shop" / "notes" / "answer.json").read_text())["notes"]
    assert answer["current"] and stale[0]["id"] in answer["payload"]["blocks"][0]["notes"]


def test_exit_code_zero_and_an_error_when_no_answer_can_be_built(cli):
    result = cli("What should we fix first?", "--json", "--llm", "off")
    assert result.exit_code == 0, result.output
    out = json.loads(result.stdout)
    assert out["answer"] is None and out["notes"] == [] and out["relations"] == []
    assert out["question"]["payload"]["text"] == "What should we fix first?"
    assert "answer.agent skipped" in out["error"] and "switched off" in out["error"]


def test_a_question_without_a_usable_view_is_reported_as_an_error(cli, monkeypatch):
    from checky.llm.gateway import ModelResult

    class NoView(FakeGateway):
        def claude(self, **kwargs):
            return ModelResult({"view": "not json"}, model="fake-claude", input_tokens=100, output_tokens=20, provider="fake")

    monkeypatch.setattr("checky.commands.ask.build_gateway", lambda _mode: NoView())
    out = json.loads(cli("What should we fix first?", "--json", "--llm", "fake").stdout)
    # the note that remembers the failure is returned, and the caller sees an error, not an empty view
    assert out["error"].startswith("the view spec failed the check twice")
    assert out["answer"]["payload"]["blocks"] == [] and out["usage"]["input_tokens"] == 200
    text = cli("What should we fix first?", "--llm", "fake").output
    assert "No answer: the view spec failed the check twice" in text and "Answer:" not in text


def test_refuses_an_unknown_persona(cli):
    result = cli("What should we fix first?", "--persona", "pirate", "--json", "--llm", "fake")
    assert result.exit_code == 2 and "unknown persona pirate" in result.output
    result = cli("What should we fix first?", "--as-of", "last week", "--llm", "fake")
    assert result.exit_code == 2 and "--as-of must be" in result.output

@pytest.mark.parametrize("date", ["2026-11-31", "2026-11-30T24:00:00Z"])
def test_invalid_calendar_date_writes_nothing(cli, date):
    before = cli.board_file.read_bytes()
    result = cli("What should we fix first?", "--as-of", date, "--llm", "fake")
    assert result.exit_code == 2 and "--as-of must be a valid date" in result.output
    assert cli.board_file.read_bytes() == before and not cli.results.exists()


def test_legacy_invalid_as_of_does_not_stop_later_questions(cli, shop_config):
    store = Board(cli.board_file)
    question, error = write_question(shop_config, store, "What is wrong in billing?", as_of="2026-11-31")
    store.close()
    assert question and error is None
    out = json.loads(cli("Which files are hotspots?", "--json", "--llm", "fake").stdout)
    assert out["error"] is None and out["answer"]


@pytest.mark.parametrize("case", ["missing", "empty", "ask-only", "other-repo"])
def test_ask_requires_analysis_and_preserves_existing_export(cli, case, shop_config, tmp_path):
    assert cli("One question", "--json", "--llm", "fake").exit_code == 0
    manifest = cli.results / "shop" / "manifest.json"
    exported = manifest.read_bytes()
    absent = tmp_path / "missing" / "board.sqlite"
    if case == "missing":
        board_path = absent
    elif case == "other-repo":
        board_path = cli.board_file
        store = Board(board_path)
        store.set_meta("repo", "someone-else")
        store.close()
    else:
        board_path = tmp_path / f"{case}.sqlite"
        store = Board(board_path)
        if case == "ask-only":
            store.set_meta("repo", shop_config.name)
            store.set_meta("frames", [{"key": "repo", "type": "repo", "label": "repo"}])
            write_question(shop_config, store, "An earlier question")
        store.close()
    before = board_path.read_bytes() if board_path.is_file() else None
    result = CliRunner().invoke(app, ["ask", str(cli.repo_file), "What should we fix?", "--json", "--llm", "fake",
                                      "--board", str(board_path)])
    assert result.exit_code == 3 and "No completed analysis for shop" in result.stderr
    assert result.stdout == "" and manifest.read_bytes() == exported
    if before is None:
        assert not absent.parent.exists()
    else:
        assert board_path.read_bytes() == before
        assert not board_path.with_name(f"{board_path.name}-wal").exists()
        assert not board_path.with_name(f"{board_path.name}-shm").exists()
        if case != "other-repo":
            assert not board_path.with_name(f"{board_path.name}.lock").exists()


def test_ask_uses_stored_frames_after_moving_refs(cli, tmp_path):
    store = Board(cli.board_file)
    frames = store.get_meta("frames")
    thinkers = [*store.get_meta("thinkers"), "existing.analysis.thinker"]
    store.set_meta("thinkers", thinkers)
    store.close()

    config = yaml.safe_load(cli.repo_file.read_text())
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", config["path"], str(clone)], check=True)
    head = subprocess.check_output(["git", "-C", str(clone), "rev-parse", "HEAD"], text=True).strip()
    subprocess.run(["git", "-C", str(clone), "update-ref", "refs/heads/main", f"{head}^"], check=True)
    config["path"] = str(clone)
    cli.repo_file.write_text(yaml.safe_dump(config))
    result = cli("What should we fix first?", "--json", "--llm", "fake")
    assert result.exit_code == 0 and json.loads(result.stdout)["answer"]
    store = Board(cli.board_file)
    try:
        assert store.get_meta("frames") == frames
        assert store.get_meta("thinkers") == thinkers
    finally:
        store.close()
    manifest = json.loads((cli.results / "shop" / "manifest.json").read_text())
    assert next(s for s in manifest["snapshots"] if s["label"] == "head")["commit"] == head


CLI = [sys.executable, "-m", "checky.cli"]

# A round of the analysis in a process of its own: it holds the board lock, and a thinker works for as long
# as a model call takes, with its run recorded on the board (docs/adr/0290).
SLOW_ROUND = """
import sys, time
from contextlib import closing
from pathlib import Path
from checky.board.lock import board_lock
from checky.board.store import Board
from checky.config import load_repo
from checky.llm.gateway import FakeGateway
from checky.runner.manifest import Thinker
from checky.runner.runner import Runner

board, repo, stop = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])


class Slow(Thinker):
    id, type, level, stage, frame = "test.slow", "feeder", 0, 1, "repo"
    produces = ("module.map",)

    def run(self, ctx):
        print("thinking", flush=True)
        deadline = time.monotonic() + 60
        while not stop.exists() and time.monotonic() < deadline:
            time.sleep(0.05)


with board_lock(board, lambda: None), closing(Board(board)) as store:
    runner = Runner(load_repo(repo), store, gateway=FakeGateway(), thinkers=[Slow()], log=lambda _m: None,
                    use_recorded_frames=True)
    print(runner.run()[0]["status"], flush=True)
"""


def test_a_question_does_not_wait_for_a_round_whose_thinker_is_working(cli, tmp_path):
    stop = tmp_path / "stop"
    with ExitStack() as cleanup:
        round_ = subprocess.Popen([sys.executable, "-c", SLOW_ROUND, str(cli.board_file), str(cli.repo_file), str(stop)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        cleanup.callback(round_.wait)
        cleanup.callback(round_.kill)
        cleanup.callback(stop.touch)
        assert select.select([round_.stdout], [], [], 30)[0] and round_.stdout.readline() == "thinking\n"
        started = time.monotonic()
        asked = subprocess.run([*CLI, "ask", str(cli.repo_file), "Where are the hotspots?", "--board",
                                str(cli.board_file), "--llm", "fake", "--json"], capture_output=True, text=True,
                               timeout=30)
        seconds = time.monotonic() - started
        print(f"a question beside a working round: {seconds:.2f} s")
        assert asked.returncode == 0, asked.stderr
        out = json.loads(asked.stdout)
        assert out["error"] is None and out["answer"]["payload"]["question"] == out["question"]["id"]
        assert "Waiting for another command" not in asked.stderr and "Export skipped" in asked.stderr
        assert round_.poll() is None  # the round still works: the question did not wait for it
        stop.touch()
        assert round_.communicate(timeout=30)[0] == "done\n" and round_.returncode == 0
    store = Board(cli.board_file)
    try:
        runs = {r["thinker"]: r for r in store.runs()}
        assert runs["test.slow"]["status"] == "done"
        assert [n.id for n in store.notes("answer") if n.payload["question"] == out["question"]["id"]] == [out["answer"]["id"]]
    finally:
        store.close()


def test_the_round_of_a_question_names_its_runs(cli):
    assert cli("Where are the hotspots?", "--json", "--llm", "fake").exit_code == 0
    store = Board(cli.board_file)
    try:
        last = store.get_meta("rounds")[-1]
        thinkers = {r["id"]: r["thinker"] for r in store.runs()}
    finally:
        store.close()
    assert last["source"] == "ask" and "answer.agent" in {thinkers[run_id] for run_id in last["runs"]}


def test_a_question_while_the_board_files_are_moved_exits_3_and_opens_nothing(cli):
    """A rebuild or a restore holds the open lock while it moves the files: the question leaves them alone."""
    before = cli.board_file.read_bytes()
    with board_files_lock(cli.board_file):
        result = cli("What should we fix?", "--json", "--llm", "fake")
    assert result.exit_code == 3 and "No completed analysis for shop" in result.stderr
    assert result.stdout == "" and cli.board_file.read_bytes() == before
    assert not cli.board_file.with_name(f"{cli.board_file.name}-wal").exists()


def test_four_questions_at_once_answer_beside_a_command_that_holds_the_board(cli):
    repo_options = ["--board", str(cli.board_file), "--llm", "fake"]
    subprocess.run([*CLI, "run", str(cli.repo_file), *repo_options, "--only", "feed.config,feed.git"],
                   check=True, capture_output=True, timeout=30)
    manifest = cli.results / "shop" / "manifest.json"
    exported = manifest.read_bytes()
    questions = ["What is wrong in billing?", "Where are the hotspots?", "What changed since March?",
                 "Which modules depend on each other in a cycle?"]
    with ExitStack() as cleanup:
        with cli.board_file.with_name(f"{cli.board_file.name}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # a round of checky watch, for example
            waiting = subprocess.Popen([*CLI, "run", str(cli.repo_file), *repo_options, "--only", "feed.config,feed.git"],
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            cleanup.callback(waiting.wait)
            cleanup.callback(waiting.kill)
            started = time.monotonic()
            asks = [subprocess.Popen([*CLI, "ask", str(cli.repo_file), text, *repo_options, "--json"],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for text in questions]
            for proc in asks:
                cleanup.callback(proc.wait)
                cleanup.callback(proc.kill)
            results = [proc.communicate(timeout=30) for proc in asks]
            print(f"four questions at once beside a held board lock: {time.monotonic() - started:.2f} s")
            assert [proc.returncode for proc in asks] == [0, 0, 0, 0], results
            for _, stderr in results:
                assert "Waiting for another command" not in stderr and "Export skipped: another command works on shop" in stderr
            assert manifest.read_bytes() == exported  # no export in the middle of the round
            # run, export, review and watch still wait for each other
            assert select.select([waiting.stderr], [], [], 15)[0]
            assert waiting.stderr.readline() == "Waiting for another command on shop.\n" and waiting.poll() is None
        assert waiting.wait(timeout=30) == 0
    answers = [json.loads(stdout) for stdout, _ in results]
    expected = {out["question"]["id"]: out["answer"]["id"] for out in answers}
    assert len(expected) == 4 and all(out["error"] is None for out in answers)
    store = Board(cli.board_file)
    try:
        assert {n.id for n in store.notes("question") if n.thinker == "ask.cli"} == set(expected)
        assert {n.payload["question"]: n.id for n in store.notes("answer") if n.payload["question"] in expected} == expected
        assert [r["id"] for r in store.runs() if r["status"] == "running"] == []
    finally:
        store.close()
    out = cli.results / "shop"
    assert not (cli.results / ".shop.new").exists() and not (cli.results / ".shop.old").exists()
    exported = json.loads((out / "notes" / "answer.json").read_text())["notes"]
    assert {n["payload"]["question"]: n["id"] for n in exported
            if n["current"] and n["payload"]["question"] in expected} == expected


def test_the_answer_is_printed_before_the_export_is_written(cli):
    """The dashboard shows the answer from the printed line and does not wait for the export (docs/adr/0299)."""
    cli.results.mkdir(parents=True, exist_ok=True)
    with ExitStack() as cleanup:
        with (cli.results / ".shop.export.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # the export of the question waits here
            asked = subprocess.Popen([*CLI, "ask", str(cli.repo_file), "Where are the hotspots?", "--board",
                                      str(cli.board_file), "--llm", "fake", "--json"],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            cleanup.callback(asked.wait)
            cleanup.callback(asked.kill)
            assert select.select([asked.stdout], [], [], 30)[0], "no answer line while the export waits"
            out = json.loads(asked.stdout.readline())
            assert out["error"] is None and out["answer"]["payload"]["question"] == out["question"]["id"]
            assert asked.poll() is None  # the command still works on its export
            assert not (cli.results / "shop").exists()
        assert asked.wait(timeout=30) == 0, asked.stderr.read()
    exported = json.loads((cli.results / "shop" / "notes" / "answer.json").read_text())["notes"]
    assert out["answer"]["id"] in {n["id"] for n in exported if n["current"]}


def test_a_question_answers_only_itself_and_leaves_the_other_answers_to_the_analysis(cli, shop_config):
    first = json.loads(cli("Which modules depend on each other in a cycle?", "--save", "--json", "--llm", "fake").stdout)
    store = Board(cli.board_file)
    stubs = [StubFeed(), StubSnapshot(score=0.43), AnswerAgent()]
    # a finding the first answer shows is replaced, and a question is on the board whose command was stopped
    Runner(shop_config, store, gateway=FakeGateway(), log=lambda _line: None, only={"s.feed", "s.snapshot"},
           thinkers=stubs).run()
    stopped, _ = write_question(shop_config, store, "Where is the hotspot in orders?")
    store.close()

    second = json.loads(cli("What changed since March?", "--json", "--llm", "fake").stdout)
    assert second["error"] is None
    store = Board(cli.board_file)
    try:
        current = {n.payload["question"]: n.id for n in store.notes("answer")}
        # the stale answer stays as it is and the open question stays open: the question paid for itself only
        assert current == {first["question"]["id"]: first["answer"]["id"], second["question"]["id"]: second["answer"]["id"]}
        Runner(shop_config, store, gateway=FakeGateway(), log=lambda _line: None, only={"answer.agent"},
               thinkers=stubs).run()  # the next round of the analysis
        current = {n.payload["question"]: n.id for n in store.notes("answer")}
        assert set(current) == {first["question"]["id"], stopped.id, second["question"]["id"]}
        assert current[first["question"]["id"]] != first["answer"]["id"]  # saved: built again
        assert current[second["question"]["id"]] == second["answer"]["id"]  # kept
    finally:
        store.close()


def test_ask_registers_the_answer_thinker_on_an_earlier_board(cli):
    with ExitStack() as cleanup:
        store = Board(cli.board_file)
        cleanup.callback(store.close)
        frames = store.get_meta("frames")
        thinkers = [t for t in store.get_meta("thinkers") if t != "answer.agent"]
        store.set_meta("thinkers", thinkers)

        result = cli("What should we fix first?", "--json", "--llm", "fake")
        assert result.exit_code == 0, result.output
        out = json.loads(result.stdout)
        assert out["error"] is None and out["answer"]["payload"]["blocks"]
        assert store.get_meta("frames") == frames
        assert store.get_meta("thinkers") == [*thinkers, "answer.agent"]
        assert [r.src for r in store.incoming(out["question"]["id"], "answers")] == [out["answer"]["id"]]


def test_the_login_of_the_public_dashboard_is_stored_with_the_question(cli):
    # a login id may start with a dash: the dashboard passes it as one word
    result = cli("Which module is largest?", "--json", "--llm", "fake", "--owner=-abc_123")
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["question"]["payload"]["owner"] == "-abc_123"


def test_on_the_public_dashboard_only_saved_questions_are_offered_for_reuse(monkeypatch):
    from checky.board.model import Note
    from checky.thinkers.answer_agent import _reusable

    typed = Note(kind="question", summary="Question: a", subject=[], payload={"text": "a", "saved": False}, valid_from="2026-11-28")
    saved = Note(kind="question", summary="Question: b", subject=[], payload={"text": "b", "saved": True}, valid_from="2026-11-28")
    assert _reusable(typed) and _reusable(saved)
    monkeypatch.setenv("CHECKY_REUSE_SAVED_ONLY", "1")
    assert not _reusable(typed) and _reusable(saved) and not _reusable(None)


class _Recording(FakeGateway):
    """The fake gateway, keeping what each call got: the prompts of claude and the states of jev."""

    def __init__(self):
        super().__init__()
        self.users, self.states = [], []

    def claude(self, **kwargs):
        self.users.append(kwargs["user"])
        return super().claude(**kwargs)

    def jev(self, **kwargs):
        self.states.append(kwargs["state"])
        return super().jev(**kwargs)


@pytest.fixture()
def recording(monkeypatch):
    gateway = _Recording()
    monkeypatch.setattr("checky.commands.ask.build_gateway", lambda _mode: gateway)
    return gateway


PAGE = 'Page "briefing" at /shop\nIn view:\n- Ranked findings: orders cycle | 3 modules'


def test_the_page_context_reaches_the_agent_in_a_section_of_its_own(cli, recording):
    out = json.loads(cli("What does this chart show?", "--context", PAGE, "--json", "--llm", "fake").stdout)
    assert out["error"] is None and out["question"]["payload"]["context"] == PAGE
    assert out["question"]["payload"]["text"] == "What does this chart show?"
    [user] = recording.users
    head, section = user.split("\n\n## What the user sees on the page\n\n")
    assert json.loads(head)["question"] == "What does this chart show?"  # the input before it is the JSON as always
    assert section.endswith(PAGE) and '"this"' in section
    assert recording.states[0]["question"]["page"] == " ".join(PAGE.split())


def test_a_question_without_context_gets_the_prompt_it_always_got(cli, recording):
    out = json.loads(cli("What should we fix first?", "--json", "--llm", "fake").stdout)
    assert "context" not in out["question"]["payload"]
    [user] = recording.users
    assert json.loads(user)["question"] == "What should we fix first?"  # nothing after the JSON
    assert "page" not in recording.states[0]["question"]


def test_a_long_context_is_cut_and_keeps_its_lines(cli):
    long = "line one\n" + "x" * 5000
    out = json.loads(cli("What is on this page?", f"--context={long}", "--json", "--llm", "fake").stdout)
    stored = out["question"]["payload"]["context"]
    assert len(stored) == 4000 and stored.startswith("line one\nx")


def test_a_question_about_a_box_searches_with_the_box_and_not_with_the_page(cli, monkeypatch):
    from checky.thinkers import answer_agent

    searched = []

    def find(board, text, **kwargs):
        searched.append(text)
        return answer_agent_find(board, text, **kwargs)

    answer_agent_find = answer_agent.find
    monkeypatch.setattr(answer_agent, "find", find)
    context = f'The user asks about the box "Hotspots" on this page. It shows:\nHotspots\norders churn\n\n{PAGE}'
    assert cli("Why is this high?", "--context", context, "--json", "--llm", "fake").exit_code == 0
    assert searched[-1].startswith("Why is this high? The user asks about the box \"Hotspots\"")
    assert "orders churn" in searched[-1] and "Ranked findings" not in searched[-1]
    assert cli("Why is this high?", "--context", PAGE, "--json", "--llm", "fake").exit_code == 0
    assert searched[-1] == "Why is this high?"  # no box: the question alone, as before


def test_the_last_turns_of_the_chat_reach_the_agent_after_the_box(cli, recording, monkeypatch):
    from checky.thinkers import answer_agent

    searched = []
    answer_agent_find = answer_agent.find
    monkeypatch.setattr(answer_agent, "find", lambda board, text, **kw: searched.append(text) or answer_agent_find(board, text, **kw))
    chat = "Earlier in this chat, newest last:\nUser: Which modules are riskiest?\nChecky: orders and billing."
    context = f'The user asks about the box "Hotspots" on this page. It shows:\nHotspots\norders churn\n\n{chat}\n\n{PAGE}'
    assert cli("And the second one?", "--context", context, "--json", "--llm", "fake").exit_code == 0
    # the box is still the head the search reads; the chat is not part of it
    assert "orders churn" in searched[-1] and "riskiest" not in searched[-1]
    [user] = recording.users
    section = user.split("\n\n## What the user sees on the page\n\n")[1]
    assert chat in section and '"the second one"' in section and section.endswith(PAGE)


def test_a_question_without_context_is_not_offered_an_answer_built_for_a_page(cli, recording):
    question = "What should we fix first?"
    assert json.loads(cli(question, "--context", PAGE, "--json", "--llm", "fake").stdout)["error"] is None
    assert json.loads(cli(question, "--json", "--llm", "fake").stdout)["error"] is None
    assert recording.states[-1]["existing_answers"] == []
    # two questions without context still reuse each other, as before ("--save" makes it another question note)
    reused = json.loads(cli(question, "--save", "--json", "--llm", "fake").stdout)
    assert [e.get("page") for e in recording.states[-1]["existing_answers"]] == [None]
    assert reused["answer"]["payload"]["model"] == "reused"
    # a question from the same page may reuse the answer of that page
    again = json.loads(cli(question, "--context", PAGE, "--save", "--json", "--llm", "fake").stdout)
    assert again["answer"]["payload"]["model"] == "reused"
    assert sorted(e.get("page") or "" for e in recording.states[-1]["existing_answers"]) == ["", "", " ".join(PAGE.split())]
