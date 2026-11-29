"""The board check, and the places where the runner refuses to guess (docs/adr/0311)."""

from __future__ import annotations

from datetime import UTC, datetime

import yaml
from typer.testing import CliRunner

from checky.board.doctor import check_board
from checky.board.model import ALWAYS, Note, subject
from checky.board.store import Board
from checky.cli import app
from checky.llm.gateway import FakeGateway
from checky.runner.manifest import Thinker, needs
from checky.runner.runner import MAX_ROUNDS, Runner
from fixtures.build_fixture import fixture_config_dict


class Feed(Thinker):
    id, type, level, stage, frame, produces = "t.feed", "feeder", 0, 1, "repo", ("persona",)

    def run(self, ctx):
        for pid in ("cto", "engineer"):
            ctx.emit(Note(kind="persona", summary=f"Persona {pid}", subject=[subject("persona", pid)],
                          payload={"persona_id": pid, "title": pid, "implicit_question": "What matters?"},
                          valid_from=ALWAYS))


class Count(Thinker):
    id, level, stage, frame = "t.count", 2, 1, "repo"
    consumes, produces = needs("persona"), ("metric.value",)

    def run(self, ctx):
        ctx.emit(Note(kind="metric.value", summary=f"{len(ctx.inputs('persona'))} personas",
                      subject=[subject("repo", ctx.repo.name)], valid_from=ALWAYS,
                      payload={"metric": "repo.modules", "scope": "repo", "value": len(ctx.inputs("persona"))}))


def small_board(cfg, board, thinkers=None, log=lambda _m: None):
    runner = Runner(cfg, board, gateway=FakeGateway(), thinkers=thinkers or [Feed(), Count()], log=log)
    runner.run()
    return runner


def test_a_board_after_a_full_run_is_sound(shop_board):
    assert check_board(shop_board[0]) == []


def test_the_check_names_a_note_that_is_gone(shop_config, board):
    small_board(shop_config, board)
    persona = board.notes("persona")[0]
    board.db.execute("DELETE FROM notes WHERE id=?", (persona.id,))
    problems = check_board(board)
    assert any(f"1 notes are the output of a current run but not on the board, for example {persona.id}" in p
               for p in problems)
    assert any("point to a note that is not on the board" in p for p in problems)
    assert "the search index holds 3 notes, the board 2" in problems


def test_the_check_names_a_derived_note_without_a_source(shop_config, board):
    small_board(shop_config, board)
    metric = board.notes("metric.value")[0]
    board.db.execute("DELETE FROM run_relations WHERE src=?", (metric.id,))
    assert check_board(board) == [f"1 current notes from E1 on have no derived_from relation, for example {metric.id}"]


def test_the_check_names_a_run_that_never_ended(shop_config, board):
    small_board(shop_config, board)
    board.db.execute("UPDATE runs SET status='running', started_at='2026-11-28T10:00:00Z' WHERE thinker='t.count'")
    board.db.commit()
    at = datetime(2026, 11, 28, 10, 30, tzinfo=UTC)
    assert not any("still marked as running" in p for p in check_board(board, now=at))  # it may still be at work
    late = check_board(board, now=datetime(2026, 11, 28, 12, 0, tzinfo=UTC))
    assert "1 runs are still marked as running after more than an hour, for example t.count repo since " \
           "2026-11-28T10:00:00Z" in late


def test_the_check_names_slots_and_outputs_that_point_nowhere(shop_config, board):
    small_board(shop_config, board)
    count = board.current_run("t.count", "repo")["id"]
    persona = board.notes("persona")[0]
    board.db.execute("UPDATE runs SET status='failed' WHERE id=?", (count,))
    board.db.execute("INSERT INTO current (thinker, frame_key, run_id, ord) VALUES ('t.ghost', 'repo', 'r_ghost', 99)")
    # a thinker that is not live: its output is not current
    board.db.execute("INSERT INTO run_outputs (run_id, note_id, origin_run) VALUES ('r_ghost', 'n_nowhere', 'r_ghost')")
    board.db.execute("INSERT INTO run_outputs (run_id, note_id, origin_run) VALUES (?, ?, 'r_nowhere')",
                     (count, persona.id))
    problems = check_board(board)
    assert "2 current runs have no record or are neither done nor partial, for example t.count repo, t.ghost repo" \
        in problems
    assert "1 notes are the output of an earlier run but not on the board, for example n_nowhere" in problems
    assert "2 outputs name an origin run that has no record, for example " \
        f"{persona.id} from r_nowhere, n_nowhere from r_ghost" in problems


def test_the_check_names_a_slot_that_disagrees_with_its_run_or_with_meta(shop_config, board):
    small_board(shop_config, board)
    board.db.execute("UPDATE current SET live=0 WHERE thinker='t.feed'")
    board.db.execute("UPDATE current SET frame_key='snap:000000000000' WHERE thinker='t.count'")
    board.db.execute("INSERT INTO run_relations (run_id, src, dst, type) VALUES ('r_ghost', 'n_a', 'n_b', 'evidence')")
    board.db.execute("INSERT INTO run_inputs (run_id, note_id) VALUES ('r_ghost', 'n_a')")
    problems = check_board(board)
    assert "1 current runs belong to another thinker or frame, for example t.count snap:000000000000" in problems
    # the slot of t.count now names a frame the analysis does not have, and still counts as live
    assert "2 slots do not agree with the frames and thinkers of the last analysis, for example " \
        "t.count snap:000000000000, t.feed repo" in problems
    assert "1 runs have relations but no record" in problems and "1 runs have inputs but no record" in problems


def test_the_doctor_command_ends_with_1_on_a_broken_board(shop, shop_config, tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    repo_file = tmp_path / "shop.yaml"
    repo_file.write_text(yaml.safe_dump(fixture_config_dict(shop["repo"], shop["cache"])), encoding="utf-8")
    board_file = tmp_path / "board.sqlite"
    store = Board(board_file)
    small_board(shop_config, store)
    store.close()
    sound = CliRunner().invoke(app, ["doctor", str(repo_file), "--board", str(board_file)])
    assert (sound.exit_code, sound.output.strip()) == (0, "the board is sound")
    store = Board(board_file)
    store.db.execute("DELETE FROM notes_fts")
    store.close()
    broken = CliRunner().invoke(app, ["doctor", str(repo_file), "--board", str(board_file)])
    assert broken.exit_code == 1
    assert broken.output.splitlines() == ["the search index holds 0 notes, the board 3", "1 broken rules"]
    missing = CliRunner().invoke(app, ["doctor", str(repo_file), "--board", str(tmp_path / "none.sqlite")])
    assert missing.exit_code == 2


def test_the_runner_says_when_its_rounds_run_out(shop_config, board):
    class Restless(Count):
        calls = 0

        def fingerprint(self, ctx):  # an input that is new on every look
            Restless.calls += 1
            return Restless.calls

    lines: list[str] = []
    runner = small_board(shop_config, board, [Feed(), Restless()], lines.append)
    assert runner.settled is False
    assert f"not settled after {MAX_ROUNDS} rounds, the last one still ran: t.count. Run again." in lines
    assert small_board(shop_config, board).settled is True


def test_one_refuses_to_pick_between_two_notes(shop_config, board):
    class Snaps(Thinker):
        id, type, level, stage, frame, produces = "t.snaps", "feeder", 0, 1, "repo", ("repo.snapshot",)

        def run(self, ctx):
            head = ctx.snapshot_frames()[-1]
            for files in (1, 2):  # two notes about the same commit
                ctx.emit(Note(kind="repo.snapshot", summary=f"Snapshot with {files} files",
                              subject=[subject("repo", "shop")], valid_from=head.date, locator={"commit": head.commit},
                              payload={"label": head.label, "commit": head.commit, "date": head.date, "files": files}))

    class Reader(Thinker):
        id, level, stage, frame = "t.reader", 1, 1, "snapshot"
        consumes, produces = needs("repo.snapshot"), ("code.symbols",)

        def run(self, ctx):
            ctx.one("repo.snapshot")

    runner = small_board(shop_config, board, [Snaps(), Reader()])
    by_frame = {line["frame"]: line for line in runner.report if line["thinker"] == "t.reader"}
    assert by_frame["t0"]["status"] == "done"  # no note for that commit: nothing to pick
    assert by_frame["head"]["status"] == "failed"
    assert "LookupError: t.reader asked for one repo.snapshot note" in by_frame["head"]["error"]
