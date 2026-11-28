"""Board, write gate and runner, tested with small thinkers defined here."""

from __future__ import annotations

import json

import pytest

from checky import kinds
from checky.board.gate import WriteGate, check_model_text
from checky.board.model import ALWAYS, Note, Relation, subject
from checky.export import export_board
from checky.llm.gateway import FakeGateway
from checky.runner.manifest import Thinker, needs
from checky.runner.runner import CatalogError, Runner, check_catalog
from fixtures.build_fixture import build_fixture


def persona_note(pid: str = "cto") -> Note:
    return Note(kind="persona", summary=f"Persona {pid}", subject=[subject("persona", pid)],
                payload={"persona_id": pid, "title": pid, "implicit_question": "What matters?"}, valid_from=ALWAYS)


def submit(board, notes, relations=(), thinker_type="deterministic", level=0, packs=None):
    return WriteGate(board).submit(run_id="r_test", thinker_id="test", thinker_type=thinker_type, thinker_level=level,
                                   frame_key="repo", recorded_at="2026-11-28T00:00:00Z", notes=list(notes),
                                   relations=list(relations), packs=packs)


def test_note_id_is_a_content_hash(board):
    a, b = persona_note(), persona_note()
    result = submit(board, [a])
    assert [n.id for n in result.accepted] == [a.id]
    WriteGate(board).check_note(b, "deterministic", 0)
    assert a.id == b.id and a.id.startswith("n_")
    assert board.get(a.id).payload["persona_id"] == "cto"
    assert persona_note("dev").compute_id() != a.id


def test_gate_rejects_bad_notes(board):
    unknown = Note(kind="nope", summary="x", subject=[subject("repo", "r")], payload={}, valid_from=ALWAYS)
    bad_payload = Note(kind="persona", summary="x", subject=[subject("repo", "r")], payload={"title": 1}, valid_from=ALWAYS)
    no_locator = Note(kind="code.span", summary="x", subject=[subject("file", "a")], valid_from=ALWAYS,
                      payload={"path": "a", "start": 1, "end": 1, "text": "x", "commit": "abc"})
    no_source = Note(kind="metric.value", summary="x", subject=[subject("repo", "r")], valid_from=ALWAYS,
                     payload={"metric": "repo.modules", "scope": "repo", "value": 1})
    result = submit(board, [unknown, bad_payload, no_locator, no_source], level=2)
    assert not result.accepted
    reasons = " | ".join(r.reason for r in result.rejected)
    assert "unknown kind" in reasons and "schema" in reasons and "locator" in reasons and "derived_from" in reasons


def test_gate_rejects_relation_to_missing_note(board):
    a = persona_note()
    WriteGate(board).check_note(a, "feeder", 0)
    result = submit(board, [a], [Relation(a.id, "n_missing", "relates_to")])
    assert result.relations == 0 and any("not on the board" in r.reason for r in result.rejected)


def test_gate_checks_model_evidence(board):
    span = Note(kind="code.span", summary="Import in Foo.java", subject=[subject("file", "Foo.java")], valid_from=ALWAYS,
                payload={"path": "Foo.java", "start": 3, "end": 3, "text": "import a.b.Bar;", "commit": "abc1234"},
                locator={"commit": "abc1234", "path": "Foo.java", "start": 3, "end": 3})
    submit(board, [span])

    def judgment(quote, claim="Foo imports `Bar`."):
        return Note(kind="judgment", summary="Judgment", subject=[subject("file", "Foo.java")], valid_from=ALWAYS,
                    payload={"finding": span.id, "verdict": "confirmed", "claim": claim, "impact": "i", "action": "a",
                             "confidence": "low", "evidence": [{"note": span.id, "quote": quote}]})

    def try_note(note, pack):
        gate = WriteGate(board)
        gate.check_note(note, "llm", 3)
        return gate.submit(run_id="r_m", thinker_id="judge", thinker_type="llm", thinker_level=3, frame_key="repo",
                           recorded_at="2026-11-28T00:00:00Z", notes=[note],
                           relations=[Relation(note.id, span.id, "derived_from")], packs={note.id: pack})

    assert try_note(judgment("import a.b.Bar;"), [span.id]).accepted
    assert "word for word" in try_note(judgment("import a.b.Baz;"), [span.id]).rejected[0].reason
    assert "not in the evidence pack" in try_note(judgment(None), []).rejected[0].reason
    assert "#77" in try_note(judgment(None, "See #77."), [span.id]).rejected[0].reason
    assert "`Qux`" in try_note(judgment(None, "Uses `Qux`."), [span.id]).rejected[0].reason


def test_check_model_text():
    hay = "number:12\nabc1234def\nOrderService"
    assert check_model_text(["PR #12 at abc1234 touches `OrderService`"], hay) is None
    assert "commit" in check_model_text(["see fffeee1"], hay)


class FeedPersona(Thinker):
    id, type, level, stage, frame, produces = "t.feed", "feeder", 0, 1, "repo", ("persona",)

    def run(self, ctx):
        for pid in ("cto", "developer"):
            ctx.emit(persona_note(pid))


class CountPersonas(Thinker):
    id, level, stage, frame = "t.count", 2, 1, "repo"
    consumes, produces = needs("persona"), ("metric.value",)

    def run(self, ctx):
        personas = ctx.inputs("persona")
        ctx.emit(Note(kind="metric.value", summary=f"{len(personas)} personas", subject=[subject("repo", ctx.repo.name)],
                      payload={"metric": "repo.modules", "scope": "repo", "value": len(personas)}, valid_from=ALWAYS))


class Broken(Thinker):
    id, level, stage, frame = "t.broken", 2, 1, "repo"
    consumes, produces = needs("persona"), ("metric.value",)

    def run(self, ctx):
        raise RuntimeError("boom")


def test_runner_runs_once_per_input_set(shop_config, board, tmp_path):
    thinkers = [CountPersonas(), FeedPersona(), Broken()]
    runner = Runner(shop_config, board, gateway=FakeGateway(), thinkers=thinkers, log=lambda _m: None)
    report = runner.run()
    assert [(r["thinker"], r["status"]) for r in report] == [("t.feed", "done"), ("t.broken", "failed"), ("t.count", "done")]
    metric = board.notes("metric.value")[0]
    assert {r.dst for r in board.outgoing(metric.id, "derived_from")} == {n.id for n in board.notes("persona")}
    again = Runner(shop_config, board, gateway=FakeGateway(), thinkers=[CountPersonas(), FeedPersona()], log=lambda _m: None)
    assert again.run() == []
    out = export_board(shop_config, board, again.frames, tmp_path / "results")
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["kinds"] == {"metric.value": 1, "persona": 2}
    assert [s["label"] for s in manifest["snapshots"]] == ["t0", "head"]
    assert json.loads((out / "notes" / "persona.json").read_text())["notes"][0]["thinker"] == "t.feed"


def test_catalog_refuses_a_cycle_and_a_missing_writer():
    class A(Thinker):
        id, consumes, produces = "t.a", needs("metric.value"), ("finding.candidate",)

    class B(Thinker):
        id, consumes, produces = "t.b", needs("finding.candidate"), ("metric.value",)

    with pytest.raises(CatalogError, match="cycle"):
        check_catalog([A(), B()])
    with pytest.raises(CatalogError, match="no thinker writes"):
        check_catalog([A()])


def test_every_kind_has_a_schema_and_a_time_model():
    specs = kinds.all_kinds()
    assert len(specs) >= 35
    for spec in specs.values():
        assert spec.time_model in ("event", "state", "decision") and spec.levels and spec.description


def test_fixture_history_is_stable(shop, tmp_path):
    from checky.gitrepo import GitRepo

    again = build_fixture(tmp_path)
    assert GitRepo(again).rev_parse("main") == GitRepo(shop["repo"]).rev_parse("main")
    repo = GitRepo(shop["repo"])
    t0 = repo.commit_before("2025-03-01", "main")
    assert repo.commit_date(t0) == "2025-02-10T10:00:00Z"
    log = list(repo.log("main", since="2024-01-01"))
    assert len(log) == 21 and log[0].files and "Co-authored-by: Claude" in "".join(e.body for e in log)


def test_relevance_is_a_read_function():
    from checky.board.relevance import rank_by_relevance, relevance

    def make(kind, valid_from, **kw):
        return Note(kind=kind, summary="s", subject=[subject("repo", "r")], payload={}, valid_from=valid_from, **kw)

    run = make("ci.run", "2026-10-01T00:00:00Z")  # event, half-life 30 days
    assert relevance(run, "2026-10-01T00:00:00Z") == 1.0
    assert abs(relevance(run, "2026-10-31T00:00:00Z") - 0.5) < 1e-9
    assert relevance(run, "2026-09-01T00:00:00Z") == 0.0  # not yet valid
    rule = make("rule", ALWAYS)  # decision: does not fade
    assert relevance(rule, "2026-11-28T00:00:00Z") == 1.0
    assert relevance(make("rule", ALWAYS, status="superseded"), "2026-11-28T00:00:00Z") == 0.0
    old = make("ci.run", "2026-01-01T00:00:00Z")
    assert [n for _, n in rank_by_relevance([old, run, rule], "2026-11-01T00:00:00Z")] == [rule, run, old]


class Tally(Thinker):
    """Emits one metric per persona and keeps the notes it already made for unchanged personas."""

    id, level, stage, frame = "t.tally", 2, 1, "repo"
    consumes, produces = needs("persona"), ("metric.value",)
    calls = 0

    def run(self, ctx):
        for persona in ctx.inputs("persona"):
            old = [n for n in ctx.board.get_many(r.src for r in ctx.board.incoming(persona.id, "derived_from"))
                   if n.thinker == self.id]
            if old:
                ctx.keep(old[0])
                continue
            Tally.calls += 1
            ctx.emit(Note(kind="metric.value", summary=f"Tally for {persona.payload['persona_id']}",
                          subject=persona.subject, valid_from=ALWAYS,
                          payload={"metric": "repo.files", "scope": "repo", "value": 1}), sources=[persona])


def test_keep_carries_notes_over_and_events_stay_current(shop_config, board):
    class Feed(FeedPersona):
        id = "t.feed2"
        extra = False

        def fingerprint(self, ctx):
            return Feed.extra

        def run(self, ctx):
            for pid in ("cto", "developer") + (("architect",) if Feed.extra else ()):
                ctx.emit(persona_note(pid))
            ctx.emit(Note(kind="question", summary="Question: why?", subject=[subject("persona", "cto")],
                          payload={"text": "why?" if not Feed.extra else "why now?"}, valid_from="2026-11-01T00:00:00Z"))

    Tally.calls = 0
    Runner(shop_config, board, gateway=FakeGateway(), thinkers=[Feed(), Tally()], log=lambda _m: None).run()
    assert Tally.calls == 2 and len(board.notes("metric.value")) == 2
    Feed.extra = True
    Runner(shop_config, board, gateway=FakeGateway(), thinkers=[Feed(), Tally()], log=lambda _m: None).run()
    assert Tally.calls == 3 and len(board.notes("metric.value")) == 3  # two kept, one new
    assert len(board.notes("question")) == 2  # the first question is an event and stays current
