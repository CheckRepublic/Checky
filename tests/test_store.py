"""What is current, kept in tables: the slot per thinker and frame, the output of each run, and retries."""

from __future__ import annotations

import yaml
from typer.testing import CliRunner

from checky.board.gate import WriteGate
from checky.board.model import ALWAYS, Note, Relation, subject
from checky.board.store import Board
from checky.cli import app
from checky.commands.why import why_ran
from checky.llm.gateway import FakeGateway
from checky.runner.manifest import Thinker, needs
from checky.runner.runner import Runner
from fixtures.build_fixture import fixture_config_dict


def persona(pid: str, frame_key: str = "repo") -> Note:
    """A checked note of a frame, so it has its id before a relation names it."""
    note = Note(kind="persona", summary=f"Persona {pid}", subject=[subject("persona", pid)], valid_from=ALWAYS,
                payload={"persona_id": pid, "title": pid, "implicit_question": "What matters?"}, frame=frame_key)
    assert WriteGate(None).check_note(note, "feeder", 0) is None
    return note


def start(board, run_id: str, thinker: str = "t.feed", frame_key: str = "repo", inputs=()) -> str:
    return board.start_run({"id": run_id, "thinker": thinker, "version": "1.0.0", "type": "feeder",
                            "frame": {"key": frame_key}, "frame_key": frame_key, "input_hash": run_id,
                            "input_count": len(inputs), "inputs": sorted(inputs), "started_at": "2026-11-29T00:00:00Z"})


def run(board, run_id: str, notes=(), *, status: str = "done", kept=(), relations=(), thinker: str = "t.feed",
        frame_key: str = "repo") -> str:
    """One run of a feeder: start, the gate, the end. Returns the id the run got."""
    run_id = start(board, run_id, thinker, frame_key)
    result = WriteGate(board).submit(run_id=run_id, thinker_id=thinker, thinker_type="feeder", thinker_level=0,
                                     frame_key=frame_key, recorded_at="2026-11-29T00:00:00Z", notes=list(notes),
                                     relations=list(relations))
    board.finish_run(run_id, status=status, outputs=[n.id for n in result.accepted], kept=list(kept))
    return run_id


def slot(board, thinker: str = "t.feed", frame_key: str = "repo") -> str | None:
    current = board.current_run(thinker, frame_key)
    return current["id"] if current else None


def test_the_slot_switches_on_finish_and_on_select_and_not_on_failure(board):
    cto, engineer = persona("cto"), persona("engineer")
    first = run(board, "r_first", [cto])
    assert slot(board) == first and board.current_note_ids() == {cto.id}
    second = run(board, "r_second", [engineer])
    assert slot(board) == second and board.current_note_ids() == {engineer.id}
    # a failed or skipped run leaves the slot as it is
    for status in ("failed", "skipped"):
        run(board, f"r_{status}", status=status)
        assert slot(board) == second and board.current_note_ids() == {engineer.id}
    board.select_run(first)
    assert slot(board) == first and board.current_note_ids() == {cto.id}
    assert board.current_run_ids() == {first}
    # a partial run is shown like a done one
    third = run(board, "r_third", [engineer], status="partial")
    assert slot(board) == third and board.is_current(engineer.id) and not board.is_current(cto.id)


def test_a_run_that_started_before_the_slot_was_set_does_not_take_it(board):
    """Two processes may run the same thinker at once: the run that started later saw the newer input."""
    cto, engineer = persona("cto"), persona("engineer")
    early = start(board, "r_early")
    late = run(board, "r_late", [engineer])
    gate = WriteGate(board).submit(run_id=early, thinker_id="t.feed", thinker_type="feeder", thinker_level=0,
                                   frame_key="repo", recorded_at="2026-11-29T00:00:00Z", notes=[cto], relations=[])
    board.finish_run(early, status="done", outputs=[n.id for n in gate.accepted])
    assert slot(board) == late and board.current_note_ids() == {engineer.id}


def test_an_analysis_is_completed_when_no_run_started_after_its_slot_was_set(board):
    first = run(board, "r_first", [persona("cto")])
    assert board.analysis_completed("t.feed", "repo")
    run(board, "r_failed", status="failed")
    assert not board.analysis_completed("t.feed", "repo")  # the newest attempt did not succeed
    board.select_run(first)  # an earlier input set came back: its run is the newest event again
    assert board.analysis_completed("t.feed", "repo")
    board.set_meta("thinkers", ["t.other"])
    assert not board.analysis_completed("t.feed", "repo")  # a thinker that is gone completed nothing


def test_an_analysis_is_not_completed_while_a_later_run_works(board):
    run(board, "r_first", [persona("cto")])
    start(board, "r_second")
    assert not board.analysis_completed("t.feed", "repo")


def test_why_compares_with_the_run_that_left_the_slot(board):
    """After two selections the order of the runs no longer says which run was replaced."""
    cto, engineer, reader = persona("cto"), persona("engineer"), persona("reader")
    a = run(board, "r_a", [cto])
    assert why_ran(board, "t.feed", "repo")["before"] is None
    b = run(board, "r_b", [engineer])
    run(board, "r_c", [reader])
    board.select_run(a)
    board.select_run(b)
    why = why_ran(board, "t.feed", "repo")
    assert (why["run"]["id"], why["before"]["id"], why["selected_again"]) == (b, a, True)
    board.select_run(b)  # selecting the current run again replaces nothing
    assert why_ran(board, "t.feed", "repo")["before"]["id"] == a


def test_a_retry_leaves_the_rows_of_the_earlier_attempt_untouched(board):
    cto, engineer = persona("cto"), persona("engineer")
    rel = Relation(engineer.id, cto.id, "relates_to")
    tables = ("runs", "notes", "run_relations", "run_outputs")

    def rows():
        return {table: {tuple(r) for r in board.db.execute(f"SELECT * FROM {table}")} for table in tables}

    earlier = run(board, "r_same", [cto, engineer], status="partial", relations=[rel])
    before = rows()
    retry = start(board, "r_same")  # the same input set, so the same id from the hash
    assert (earlier, retry) == ("r_same", "r_same~2")
    # while the retry runs, the partial output stays current and keeps its relations
    assert slot(board) == "r_same" and board.current_note_ids() == {cto.id, engineer.id}
    assert board.outgoing(engineer.id) == [rel]
    board.finish_run(retry, status="done", outputs=[engineer.id], kept=[cto.id])
    after = rows()
    assert all(before[table] <= after[table] for table in tables)  # nothing of the earlier attempt changed
    assert board.find_done_run("t.feed", "1.0.0", "repo", "r_same") == retry
    assert [(r["id"], r["status"]) for r in board.runs()] == [("r_same", "partial"), ("r_same~2", "done")]


def test_a_live_frame_decides_for_every_read(board):
    cto, engineer = persona("cto"), persona("engineer", "snap:1")
    run(board, "r_repo", [cto])
    run(board, "r_snap", [engineer], frame_key="snap:1")
    board.set_meta("frames", [{"key": "repo"}, {"key": "snap:2"}])
    assert board.current_note_ids() == {cto.id} and [n.id for n in board.notes("persona")] == [cto.id]
    assert board.is_current(cto.id) and not board.is_current(engineer.id)
    assert board.counts_by_kind() == {"persona": 1} and board.note_ids("persona") == [cto.id]
    assert [n.id for n in board.search("Persona")] == [cto.id]
    # the slot of the frame stays: the frame returns, and so does its output
    board.set_meta("frames", [{"key": "repo"}, {"key": "snap:1"}])
    assert board.current_note_ids() == {cto.id, engineer.id} and board.is_current(engineer.id)
    board.set_meta("frames", [])
    assert board.current_note_ids() == {cto.id, engineer.id}


def test_a_note_kept_over_many_runs_keeps_its_relations_without_copies(board):
    question, answer = persona("cto"), persona("engineer")
    run(board, "r_ask", [question], thinker="t.ask")
    rel = Relation(answer.id, question.id, "answers")
    first = run(board, "r_0", [answer], relations=[rel])
    keepers = [run(board, f"r_{i}", kept=[answer.id]) for i in range(1, 21)]
    assert board.db.execute("SELECT COUNT(*) FROM run_relations").fetchone()[0] == 1
    assert {tuple(r) for r in board.db.execute("SELECT note_id, origin_run FROM run_outputs WHERE run_id=?",
                                               (keepers[-1],))} == {(answer.id, first)}
    assert board.outgoing(answer.id) == [rel] and board.incoming(question.id, "answers") == [rel]
    assert board.run_has_relations(keepers[-1]) and board.outgoing(answer.id, run_id=keepers[-1]) == [rel]
    # the note leaves the output: its relations leave with it
    run(board, "r_gone", [persona("reader")])
    assert not board.is_current(answer.id) and board.outgoing(answer.id) == [] and board.relations() == []
    assert board.outgoing(answer.id, current_only=False) == [rel]
    # the thinker finds it in the history and keeps it again: the relations come back (docs/adr/0135)
    run(board, "r_back", kept=[answer.id])
    assert board.outgoing(answer.id) == [rel] and board.relations() == [rel]


def test_a_relation_stated_on_a_kept_note_by_the_keeping_run_stays_with_the_next_keep(board):
    question, answer = persona("cto"), persona("engineer")
    run(board, "r_ask", [question], thinker="t.ask")
    run(board, "r_0", [answer])
    first = Relation(answer.id, question.id, "answers", confidence=0.5)
    run(board, "r_1", kept=[answer.id], relations=[first])
    for i in range(2, 5):
        run(board, f"r_{i}", kept=[answer.id])
        assert board.outgoing(answer.id) == [first]
    # the same relation with another confidence: the later run wins
    again = Relation(answer.id, question.id, "answers", confidence=0.9)
    run(board, "r_5", kept=[answer.id], relations=[again])
    run(board, "r_6", kept=[answer.id])
    assert board.outgoing(answer.id) == [again]
    assert board.db.execute("SELECT COUNT(*) FROM run_relations").fetchone()[0] == 2


def test_input_diff_names_the_notes_by_which_two_input_sets_differ(board):
    cto, engineer, reader = persona("cto"), persona("engineer"), persona("reader")
    run(board, "r_feed", [cto, engineer, reader])
    first = start(board, "r_a", "t.count", inputs=[cto.id, engineer.id])
    second = start(board, "r_b", "t.count", inputs=[engineer.id, reader.id])
    assert board.input_diff(first, second) == ([reader.id], [cto.id])
    assert board.input_diff(second, first) == ([cto.id], [reader.id])
    assert board.input_diff(first, first) == ([], [])


class Feed(Thinker):
    id, type, level, stage, frame, produces = "t.feed", "feeder", 0, 1, "repo", ("persona",)
    personas = ("cto", "engineer")

    def fingerprint(self, ctx):
        return self.personas

    def run(self, ctx):
        for pid in self.personas:
            ctx.emit(Note(kind="persona", summary=f"Persona {pid}", subject=[subject("persona", pid)],
                          payload={"persona_id": pid, "title": pid, "implicit_question": "What matters?"},
                          valid_from=ALWAYS))


class Count(Thinker):
    id, level, stage, frame = "t.count", 2, 1, "repo"
    consumes, produces = needs("persona"), ("metric.value",)
    setting = 1

    def fingerprint(self, ctx):
        return self.setting

    def run(self, ctx):
        ctx.emit(Note(kind="metric.value", summary=f"{len(ctx.inputs('persona'))} personas",
                      subject=[subject("repo", ctx.repo.name)], valid_from=ALWAYS,
                      payload={"metric": "repo.modules", "scope": "repo", "value": len(ctx.inputs("persona"))}))


def test_why_names_the_input_by_which_a_thinker_ran_again(shop, shop_config, tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    repo_file = tmp_path / "shop.yaml"
    repo_file.write_text(yaml.safe_dump(fixture_config_dict(shop["repo"], shop["cache"])), encoding="utf-8")
    board_file = tmp_path / "board.sqlite"
    feed, count = Feed(), Count()

    def go():
        store = Board(board_file)
        Runner(shop_config, store, gateway=FakeGateway(), thinkers=[feed, count], log=lambda _m: None).run()
        store.close()
        return CliRunner().invoke(app, ["why", str(repo_file), "t.count", "--board", str(board_file)])

    first = go()
    assert first.exit_code == 0 and "no shown run before it" in first.output
    feed.personas = ("cto", "engineer", "reader")
    again = go().output.splitlines()
    assert again[2:] == ["new persona: 1", f"  {persona('reader').id} Persona reader"]
    count.setting = 2  # the same notes, another setting
    assert go().output.splitlines()[2:] == [
        "the fingerprint of the thinker changed: its settings or, for a feeder, the state of its source. The board "
        "does not store it, only the hash"]
    missing = CliRunner().invoke(app, ["why", str(repo_file), "t.none", "--board", str(board_file)])
    assert (missing.exit_code, missing.output.strip()) == (2, "t.none has no current run on this board")
