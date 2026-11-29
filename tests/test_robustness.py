"""What keeps a board right without a hand that remembers: what is current read from the tables, the frames of a
round, the code of a thinker in its input set, and the kept answers of paid models (docs/adr/0316, 0317)."""

from __future__ import annotations

import importlib.util
import sys

import pytest

from checky.board.doctor import check_board
from checky.board.model import ALWAYS, Note, subject
from checky.board.store import Board
from checky.llm.answers import Answers
from checky.llm.gateway import FakeGateway, ModelGateway, ModelResult
from checky.runner import runner as runner_module
from checky.runner.manifest import Thinker, needs, source_hash
from checky.runner.runner import Runner
from test_doctor import Count, Feed, small_board


class PerSnapshot(Thinker):
    id, type, level, stage, frame, produces = "t.per", "feeder", 0, 1, "snapshot", ("persona",)

    def run(self, ctx):
        ctx.emit(Note(kind="persona", summary=f"Persona of {ctx.frame.label}", subject=[subject("persona", "cto")],
                      payload={"persona_id": "cto", "title": "cto", "implicit_question": "What matters?"},
                      valid_from=ALWAYS))


def labels(store: Board) -> list[str]:
    return sorted(n.summary for n in store.notes("persona"))


# ---- what is current, read from the tables ----

def test_a_board_sees_what_another_connection_wrote(shop_config, tmp_path):
    reader, writer = Board(tmp_path / "board.sqlite"), Board(tmp_path / "board.sqlite")
    assert reader.current_note_ids() == set()
    small_board(shop_config, writer)
    assert len(reader.current_note_ids()) == 3  # no cache that another connection would have to reset
    assert reader.current_run_ids() == writer.current_run_ids()
    reader.close()
    writer.close()


def test_a_rollback_drops_what_was_computed_inside_it(shop_config, board):
    small_board(shop_config, board)
    before = board.current_note_ids()
    with pytest.raises(RuntimeError), board.transaction():
        board.db.execute("DELETE FROM current")
        assert board.current_note_ids() == set()
        raise RuntimeError("stop")
    assert board.current_note_ids() == before


# ---- the frames of a round ----

class Stops(Thinker):
    id, type, level, stage, frame, produces = "t.stops", "feeder", 0, 1, "repo", ("rule",)

    def run(self, ctx):
        raise KeyboardInterrupt  # someone stops the round


def test_other_readers_keep_the_last_complete_round_until_a_round_ends(shop_config, tmp_path):
    path = tmp_path / "board.sqlite"
    store = Board(path)
    small_board(shop_config, store, [PerSnapshot()])
    store.close()
    both = ["Persona of head", "Persona of t0"]

    # the next round has one snapshot less, and it is stopped before it ends
    head_only = shop_config.model_copy(update={"snapshots": [s for s in shop_config.snapshots if s.label == "head"],
                                               "compare": []})
    store = Board(path)
    with pytest.raises(KeyboardInterrupt):
        small_board(head_only, store, [PerSnapshot(), Stops()])
    assert labels(store) == ["Persona of head"]  # the round itself reads the board with its own frames
    store.close()
    reader = Board(path)
    assert labels(reader) == both  # everyone else still has the last complete round
    assert check_board(reader) == []
    reader.close()

    store = Board(path)
    small_board(head_only, store, [PerSnapshot()])
    store.close()
    reader = Board(path)
    assert labels(reader) == ["Persona of head"]
    reader.close()


# ---- the code of a thinker is part of its input set ----

def test_the_source_hash_covers_a_thinker_module_and_the_thinker_modules_it_uses(tmp_path, monkeypatch):
    def load(name: str, text: str) -> None:
        file = tmp_path / f"{name}.py"
        file.write_text(text, encoding="utf-8")
        spec = importlib.util.spec_from_file_location(f"checky.thinkers.{name}", file)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, spec.name, module)
        spec.loader.exec_module(module)
        source_hash.cache_clear()

    load("probe_helper", "def weight():\n    return 1\n")
    load("probe", "from checky.thinkers.probe_helper import weight\n\ndef score():\n    return weight()\n")
    first = source_hash("checky.thinkers.probe")
    assert first == source_hash("checky.thinkers.probe")
    load("probe_helper", "def weight():\n    return 22\n")  # only the helper changes
    load("probe", "from checky.thinkers.probe_helper import weight\n\ndef score():\n    return weight()\n")
    second = source_hash("checky.thinkers.probe")
    assert second != first
    load("probe", "from checky.thinkers.probe_helper import weight\n\ndef score():\n    return weight() + 100\n")
    assert source_hash("checky.thinkers.probe") not in (first, second)
    source_hash.cache_clear()


def test_changed_code_runs_a_thinker_again_without_a_new_version(shop_config, board, monkeypatch):
    assert len(small_board(shop_config, board).report) == 2
    assert small_board(shop_config, board).report == []
    monkeypatch.setattr(runner_module, "source_hash", lambda _module: "other code")
    again = small_board(shop_config, board)
    assert [(line["thinker"], line["status"]) for line in again.report] == [("t.feed", "done"), ("t.count", "done")]
    assert small_board(shop_config, board).report == []
    assert check_board(board) == []


# ---- the kept answers of paid models ----

class Paid(ModelGateway):
    """A live gateway that counts its calls and answers with their number."""

    mode = "live"

    def __init__(self):
        self.calls = 0

    def identity(self):
        return "live:stub"

    def claude(self, *, purpose, system, user, schema, fake, model=None, max_tokens=2000, effort=None):  # noqa: ARG002
        self.calls += 1
        return ModelResult({"v": self.calls}, model="stub", input_tokens=10, output_tokens=5, cost_usd=0.01,
                           provider="anthropic")


class Ask(Thinker):
    id, type, level, stage, frame = "t.ask", "llm", 3, 1, "repo"
    consumes, produces = needs("persona"), ("metric.value",)
    refuse_first = False

    def run(self, ctx):
        answer = ctx.models.claude(system="s", user="u", schema={"type": "object"}, fake=lambda: {"v": 0})
        if self.refuse_first and answer.data["v"] == 1:
            ctx.reject("answer", "the first answer is no good")
            return
        ctx.emit(Note(kind="metric.value", summary=f"Answer {answer.data['v']}", valid_from=ALWAYS,
                      subject=[subject("repo", ctx.repo.name)],
                      payload={"metric": "repo.files", "scope": "repo", "value": answer.data["v"]}))


def ask(cfg, path, gateway, thinker=None):
    store = Board(path)
    runner = Runner(cfg, store, gateway=gateway, thinkers=[Feed(), thinker or Ask()], log=lambda _m: None)
    line = next(line for line in runner.run() if line["thinker"] == "t.ask")
    values = [n.payload["value"] for n in store.notes("metric.value")]
    store.close()
    return line, values


def test_a_rebuilt_board_gets_the_kept_answer_and_pays_nothing(shop_config, tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKY_LLM_CACHE", str(tmp_path / "answers"))
    gateway = Paid()
    line, values = ask(shop_config, tmp_path / "one.sqlite", gateway)
    assert (gateway.calls, values, line["cost_usd"], line["input_tokens"]) == (1, [1], 0.01, 10)
    line, values = ask(shop_config, tmp_path / "two.sqlite", gateway)  # a new board: the same request
    assert (gateway.calls, values, line["cost_usd"], line["input_tokens"]) == (1, [1], 0.0, 0)
    assert line["status"] == "done"

    other = Paid()
    other.identity = lambda: "live:other-model"  # another model is another request
    assert ask(shop_config, tmp_path / "three.sqlite", other)[1] == [1] and other.calls == 1
    monkeypatch.setenv("CHECKY_LLM_CACHE", "off")
    assert ask(shop_config, tmp_path / "four.sqlite", gateway)[1] == [2] and gateway.calls == 2


def test_a_refused_answer_is_not_kept(shop_config, tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKY_LLM_CACHE", str(tmp_path / "answers"))
    gateway = Paid()
    refusing = type("Refusing", (Ask,), {"refuse_first": True})
    line, values = ask(shop_config, tmp_path / "board.sqlite", gateway, refusing())
    assert (line["status"], values) == ("partial", [])
    line, values = ask(shop_config, tmp_path / "board.sqlite", gateway, refusing())  # asks anew
    assert (gateway.calls, line["status"], values) == (2, "done", [2])


def test_only_live_answers_are_kept_and_the_setting_names_the_folder(shop_config, tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKY_LLM_CACHE", str(tmp_path / "answers"))
    assert Answers.from_env().folder == tmp_path / "answers"
    ask(shop_config, tmp_path / "fake.sqlite", FakeGateway())
    assert not (tmp_path / "answers").exists()
    monkeypatch.setenv("CHECKY_LLM_CACHE", "off")
    assert Answers.from_env() is None


# ---- output that is older than the last attempt ----

def test_the_board_names_a_thinker_whose_last_attempt_failed(shop_config, board):
    small_board(shop_config, board)
    assert board.outdated() == []

    class Breaks(Count):
        def fingerprint(self, ctx):
            return "new input"

        def run(self, ctx):
            raise RuntimeError("boom")

    small_board(shop_config, board, [Feed(), Breaks()])
    assert [n.summary for n in board.notes("metric.value")] == ["2 personas"]  # the earlier output is still shown
    assert [(r["thinker"], r["frame_key"], r["status"], r["error"].splitlines()[0]) for r in board.outdated()] == [
        ("t.count", "repo", "failed", "RuntimeError: boom")]
