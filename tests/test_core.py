"""Board, write gate and runner, tested with small thinkers defined here."""

from __future__ import annotations

import fcntl
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event

import pytest

from checky import kinds
from checky.board.gate import WriteGate, check_model_text
from checky.board.lock import board_lock
from checky.board.model import ALWAYS, Note, Relation, subject
from checky.board.store import Board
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
    b.frame = "repo"
    WriteGate(board).check_note(b, "deterministic", 0)
    assert a.id == b.id and a.id.startswith("n_")
    c = persona_note()
    c.frame = "snap:abc"
    WriteGate(board).check_note(c, "deterministic", 0)
    assert c.id != a.id  # the same statement in another frame is another note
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
    a.frame = "repo"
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
        note.frame = "repo"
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
        for pid in ("cto", "engineer"):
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
    assert manifest["limits"] == {}  # no run wrote a finding, so no cap is stated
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


def test_keep_carries_notes_and_their_relations_over(shop_config, board):
    class Feed(FeedPersona):
        id = "t.feed2"
        extra = False

        def fingerprint(self, ctx):
            return Feed.extra

        def run(self, ctx):
            for pid in ("cto", "engineer") + (("reader",) if Feed.extra else ()):
                ctx.emit(persona_note(pid))
            ctx.emit(Note(kind="question", summary="Question: why?", subject=[subject("persona", "cto")],
                          payload={"text": "why?" if not Feed.extra else "why now?"}, valid_from="2026-11-01T00:00:00Z"))

    Tally.calls = 0
    Runner(shop_config, board, gateway=FakeGateway(), thinkers=[Feed(), Tally()], log=lambda _m: None).run()
    assert Tally.calls == 2 and len(board.notes("metric.value")) == 2
    Feed.extra = True
    Runner(shop_config, board, gateway=FakeGateway(), thinkers=[Feed(), Tally()], log=lambda _m: None).run()
    assert Tally.calls == 3 and len(board.notes("metric.value")) == 3  # two kept, one new
    for metric in board.notes("metric.value"):  # kept notes still show what they were derived from
        assert len(board.outgoing(metric.id, "derived_from")) == 1
    # the first question was replaced: one current question, the old one stays on the board as history
    assert [n.payload["text"] for n in board.notes("question")] == ["why now?"]
    assert len(board.notes("question", current_only=False)) == 2


class RuleFeed(Thinker):
    """A feeder whose output follows a class attribute, to play configuration changes."""

    id, type, level, stage, frame, produces = "t.rules", "feeder", 0, 1, "repo", ("rule",)
    rules: tuple[str, ...] = ("a",)

    def fingerprint(self, ctx):
        return list(RuleFeed.rules)

    def run(self, ctx):
        for rule in RuleFeed.rules:
            ctx.emit(Note(kind="rule", summary=f"Rule {rule}", subject=[subject("rule", rule)], valid_from=ALWAYS,
                          payload={"rule_id": rule, "title": rule, "type": "forbidden_dependency"}))


class RuleCount(Thinker):
    id, level, stage, frame = "t.rulecount", 2, 1, "repo"
    consumes, produces = needs("rule"), ("metric.value",)

    def run(self, ctx):
        ctx.emit(Note(kind="metric.value", summary=f"{len(ctx.inputs('rule'))} rules", valid_from=ALWAYS,
                      subject=[subject("repo", ctx.repo.name)],
                      payload={"metric": "repo.files", "scope": "repo", "value": len(ctx.inputs("rule"))}))


def play(shop_config, board, rules):
    RuleFeed.rules = rules
    runner = Runner(shop_config, board, gateway=FakeGateway(), thinkers=[RuleFeed(), RuleCount()], log=lambda _m: None)
    runner.run()
    return runner


def test_restoring_an_input_set_makes_its_run_current_again(shop_config, board):
    play(shop_config, board, ("a",))
    play(shop_config, board, ("b",))
    again = play(shop_config, board, ("a",))
    assert again.report == []  # nothing ran, the earlier runs were selected again
    assert [n.payload["rule_id"] for n in board.notes("rule")] == ["a"]
    metric = board.notes("metric.value")
    assert len(metric) == 1
    # the unchanged metric cites only the rule of the current run, not the replaced one
    sources = {board.get(r.dst).payload["rule_id"] for r in board.outgoing(metric[0].id, "derived_from")}
    assert sources == {"a"}


def test_a_vanished_input_retires_what_was_derived_from_it(shop_config, board):
    play(shop_config, board, ("a",))
    assert len(board.notes("metric.value")) == 1
    play(shop_config, board, ())
    assert board.notes("rule") == [] and board.notes("metric.value") == []
    play(shop_config, board, ("a",))
    assert len(board.notes("metric.value")) == 1


def test_gate_refuses_a_note_whose_only_source_was_refused(board):
    orphan = Note(kind="metric.value", summary="No source", subject=[subject("repo", "r")], valid_from=ALWAYS,
                  payload={"metric": "repo.files", "scope": "repo", "value": 1})
    child = Note(kind="finding.candidate", summary="Child", subject=[subject("repo", "r")], valid_from=ALWAYS,
                 finding_key="hub:r", payload={"detector": "hub", "category": "architecture", "title": "Child"})
    gate = WriteGate(board)
    for note in (orphan, child):
        note.frame = "repo"
        gate.check_note(note, "deterministic", 2)
    result = submit(board, [orphan, child], [Relation(child.id, orphan.id, "derived_from")], level=2)
    assert result.accepted == [] and len([r for r in result.rejected if r.what == "note"]) == 2


def test_a_pr_number_must_match_completely():
    assert check_model_text(["See #12."], "number:123") is not None
    assert check_model_text(["See #12."], "number:12\nother") is None


def test_the_model_mode_is_part_of_the_input_set(shop_config, board):
    class Ask(Thinker):
        id, type, level, stage, frame = "t.ask", "llm", 3, 1, "repo"
        consumes, produces = needs("persona"), ("metric.value",)

        def run(self, ctx):
            answer = ctx.models.claude(system="s", user="u", schema={"type": "object"}, fake=lambda: {"v": 1})
            ctx.emit(Note(kind="metric.value", summary=f"Answer from {answer.model}", valid_from=ALWAYS,
                          subject=[subject("repo", ctx.repo.name)],
                          payload={"metric": "repo.files", "scope": "repo", "value": 1, "model": answer.model}))

    class OtherGateway(FakeGateway):
        def identity(self):
            return "live:some-model"

        def claude(self, **kw):
            result = super().claude(**kw)
            result.model = "some-model"
            return result

    Runner(shop_config, board, gateway=FakeGateway(), thinkers=[FeedPersona(), Ask()], log=lambda _m: None).run()
    assert [n.payload["model"] for n in board.notes("metric.value")] == ["fake-claude"]
    Runner(shop_config, board, gateway=OtherGateway(), thinkers=[FeedPersona(), Ask()], log=lambda _m: None).run()
    assert [n.payload["model"] for n in board.notes("metric.value")] == ["some-model"]


def test_search_applies_its_filters_before_the_limit(shop_config, board):
    class Many(Thinker):
        id, type, level, stage, frame, produces = "t.many", "feeder", 0, 1, "repo", ("rule", "persona")

        def run(self, ctx):
            for i in range(40):
                ctx.emit(Note(kind="rule", summary=f"Needle needle needle rule {i}", subject=[subject("rule", str(i))],
                              valid_from=ALWAYS, payload={"rule_id": str(i), "title": "t", "type": "x"}))
            ctx.emit(persona_note("needle"))

    Runner(shop_config, board, gateway=FakeGateway(), thinkers=[Many()], log=lambda _m: None).run()
    found = board.search("needle", limit=3, kinds=["persona"])
    assert [n.kind for n in found] == ["persona"]


def test_export_reads_frames_from_the_board_and_refuses_unsafe_names(shop_config, board, tmp_path):
    import pydantic

    from checky.export import frames_from_board

    runner = play(shop_config, board, ("a",))
    recorded = frames_from_board(board)
    assert [f.key for f in recorded] == [f.key for f in runner.frames] and recorded[0].label == "repo"
    assert [f.label for f in recorded if f.type == "pair"] == ["t0..head"]  # pairs are kept without a pair thinker
    out = export_board(shop_config, board, None, tmp_path / "results")
    (out / "marker").write_text("old export")
    out = export_board(shop_config, board, runner.frames, tmp_path / "results")
    assert not (out / "marker").exists() and (out / "manifest.json").exists()
    assert sorted(p.name for p in (tmp_path / "results").iterdir()) == [".index.lock", ".shop.export.lock", "index.json", "shop"]
    with pytest.raises(pydantic.ValidationError):
        shop_config.model_validate({**shop_config.model_dump(), "name": "../elsewhere"})


def test_a_reselected_run_brings_all_its_relations_back(shop_config, board):
    play(shop_config, board, ("a", "b"))
    play(shop_config, board, ("a", "c"))
    play(shop_config, board, ("a", "b"))
    metric, = board.notes("metric.value")
    sources = {board.get(r.dst).payload["rule_id"] for r in board.outgoing(metric.id, "derived_from")}
    assert sources == {"a", "b"}  # the run in between shared the edge to "a" and did not take it away


class LinkRules(Thinker):
    """Writes relations only: every rule relates to the first one."""

    id, level, stage, frame = "t.links", 2, 1, "repo"
    consumes, produces = needs("rule"), ()

    def run(self, ctx):
        rules = ctx.inputs("rule")
        for rule in rules[1:]:
            ctx.relate(rule, rules[0], "relates_to")


def test_a_thinker_that_writes_only_relations_is_retired_too(shop_config, board):
    def go(rules):
        RuleFeed.rules = rules
        Runner(shop_config, board, gateway=FakeGateway(), thinkers=[RuleFeed(), LinkRules()], log=lambda _m: None).run()

    go(("a", "b"))
    assert len(board.relations()) == 1
    go(())
    assert board.relations() == [] and len(board.relations(current_only=False)) == 1


class SpanMaker(Thinker):
    """Like an evidence thinker: one span per rule, with a relation from the rule to its span. Keeps old spans."""

    id, level, stage, frame = "t.spans", 0, 1, "repo"
    consumes, produces = needs("rule"), ("code.span",)

    def run(self, ctx):
        for rule in ctx.inputs("rule"):
            old = [n for n in ctx.board.get_many(r.dst for r in ctx.board.outgoing(rule.id, "evidence"))
                   if n.thinker == self.id]
            if old:
                ctx.keep(old[0])
                continue
            name = rule.payload["rule_id"]
            span = ctx.emit(Note(kind="code.span", summary=f"Line for {name}", subject=[subject("file", name)],
                                 valid_from=ALWAYS, locator={"commit": "abc1234", "path": name, "start": 1, "end": 1},
                                 payload={"path": name, "start": 1, "end": 1, "text": name, "commit": "abc1234"}))
            ctx.relate(rule, span, "evidence")


def test_a_kept_note_keeps_the_relations_that_point_to_it(shop_config, board):
    def go(rules):
        RuleFeed.rules = rules
        Runner(shop_config, board, gateway=FakeGateway(), thinkers=[RuleFeed(), SpanMaker()], log=lambda _m: None).run()

    go(("a",))
    go(("a", "b"))
    rule_a = next(n for n in board.notes("rule") if n.payload["rule_id"] == "a")
    assert len(board.notes("code.span")) == 2
    assert len(board.outgoing(rule_a.id, "evidence")) == 1  # the span of "a" was kept, and so was the link to it


def test_a_note_kept_from_the_history_takes_its_relations_along(shop_config, board):
    class Recall(Thinker):
        """One metric per rule. Finds its earlier note for a rule also when the run before did not hold it."""

        id, level, stage, frame = "t.recall", 2, 1, "repo"
        consumes, produces = needs("rule"), ("metric.value",)

        def run(self, ctx):
            for rule in ctx.inputs("rule"):
                made = ctx.board.incoming(rule.id, "derived_from", current_only=False)
                old = [n for n in ctx.board.get_many(r.src for r in made) if n.thinker == self.id]
                if old:
                    ctx.keep(old[0])
                    continue
                ctx.emit(Note(kind="metric.value", summary=f"Count for {rule.payload['rule_id']}", subject=rule.subject,
                              valid_from=ALWAYS, payload={"metric": "repo.files", "scope": "repo", "value": 1}),
                         sources=[rule])

    def go(rules):
        RuleFeed.rules = rules
        Runner(shop_config, board, gateway=FakeGateway(), thinkers=[RuleFeed(), Recall()], log=lambda _m: None).run()

    go(("a", "b"))
    rule_b = next(n for n in board.notes("rule") if n.payload["rule_id"] == "b")
    [metric_b] = board.get_many(r.src for r in board.incoming(rule_b.id, "derived_from"))
    go(("a",))
    assert metric_b.id not in {n.id for n in board.notes("metric.value")}
    assert board.outgoing(metric_b.id, "derived_from") == []  # its relation belongs to a replaced run
    go(("a", "b", "c"))  # rule b is back: its metric is kept from the first run, which the run before did not hold
    assert metric_b.id in {n.id for n in board.notes("metric.value")} and len(board.notes("metric.value")) == 3
    assert [r.dst for r in board.outgoing(metric_b.id, "derived_from")] == [rule_b.id]


def test_gate_checks_what_a_note_is_about_and_model_evidence(board):
    rule = Note(kind="rule", summary="Rule a", subject=[subject("rule", "a")], valid_from=ALWAYS,
                payload={"rule_id": "a", "title": "a", "type": "forbidden_dependency"})
    submit(board, [rule])

    def verdict(item):
        note = Note(kind="drift.verdict", summary="Verdict", subject=[subject("repo", "r")], valid_from=ALWAYS,
                    payload={"drift_item": item, "verdict": "goal_unknown"})
        note.frame = "repo"
        WriteGate(board).check_note(note, "decision_model", 3)
        return note

    missing = verdict("n_missing")
    result = submit(board, [missing], [Relation(missing.id, rule.id, "derived_from")], thinker_type="decision_model", level=3)
    assert not result.accepted and "drift_item" in result.rejected[0].reason
    good = verdict(rule.id)  # any note on the board will do for this check
    result = submit(board, [good], [Relation(good.id, rule.id, "derived_from"), Relation(good.id, rule.id, "evidence")],
                    thinker_type="decision_model", level=3)
    assert [n.id for n in result.accepted] == [good.id]
    assert any("without an evidence pack" in r.reason for r in result.rejected)
    assert [r.type for r in board.outgoing(good.id, current_only=False)] == ["derived_from"]  # the evidence was refused


def test_export_keeps_the_chain_through_light_frames_and_replaced_notes(shop_config, board, tmp_path):
    cfg = shop_config.model_copy(update={"quarterly_since": "2025-10-01"})

    class Snap(Thinker):
        id, type, level, stage, frame, produces = "t.snap", "feeder", 0, 1, "repo", ("repo.snapshot",)

        def run(self, ctx):
            for f in ctx.snapshot_frames():
                ctx.emit(Note(kind="repo.snapshot", summary=f"Snapshot {f.label}", subject=[subject("repo", "shop")],
                              valid_from=f.date, locator={"commit": f.commit},
                              payload={"label": f.label, "commit": f.commit, "date": f.date, "files": 1}))

    class Symbols(Thinker):
        id, level, stage, frame, detail = "t.symbols", 1, 1, "snapshot", "all"
        consumes, produces = needs("repo.snapshot"), ("code.symbols",)

        def run(self, ctx):
            ctx.emit(ctx.note("code.symbols", f"Symbols at {ctx.frame.label}", [subject("repo", "shop")],
                              {"commit": ctx.frame.commit, "files": 1, "parsed": 1}), sources=[ctx.one("repo.snapshot")])

    class Size(Thinker):
        id, level, stage, frame, detail = "t.size", 2, 1, "snapshot", "all"
        consumes, produces = needs("code.symbols"), ("metric.value",)

        def run(self, ctx):
            ctx.emit(ctx.note("metric.value", f"Files at {ctx.frame.label}", [subject("repo", "shop")],
                              {"metric": "repo.files", "scope": "repo", "value": 1}))

    runner = Runner(cfg, board, gateway=FakeGateway(), thinkers=[Snap(), Symbols(), Size()], log=lambda _m: None)
    runner.run()
    light = [f for f in runner.frames if f.type == "snapshot" and not f.key_frame]
    assert light, "the example needs at least one quarterly snapshot"
    out = export_board(cfg, board, None, tmp_path / "results")  # frames come from the board
    manifest = json.loads((out / "manifest.json").read_text())
    assert {s["label"] for s in manifest["snapshots"]} == {f.label for f in runner.frames if f.type == "snapshot"}
    symbols = json.loads((out / "notes" / "code.symbols.json").read_text())["notes"]
    stub = next(n for n in symbols if n["frame"] == light[0].key)
    assert stub["payload"] == {} and stub["payload_omitted"] is True
    relations = json.loads((out / "relations.json").read_text())
    metric = next(n for n in json.loads((out / "notes" / "metric.value.json").read_text())["notes"]
                  if n["frame"] == light[0].key)
    assert {"from": metric["id"], "to": stub["id"]} in [{"from": r["from"], "to": r["to"]} for r in relations]
    assert manifest["kinds"]["code.symbols"] == len([n for n in symbols if not n.get("payload_omitted")])


def test_notes_of_a_frame_that_is_no_longer_configured_drop_out(shop, shop_config, board, tmp_path):
    class PerSnapshot(Thinker):
        id, type, level, stage, frame, produces = "t.per", "feeder", 0, 1, "snapshot", ("repo.snapshot",)

        def run(self, ctx):
            ctx.emit(ctx.note("repo.snapshot", f"Snapshot {ctx.frame.label}", [subject("repo", "shop")],
                              {"label": ctx.frame.label, "commit": ctx.frame.commit, "date": ctx.frame.date, "files": 1},
                              locator={"commit": ctx.frame.commit}))

    def go(head):
        cfg = shop_config.model_copy(update={"snapshots": [
            shop_config.snapshots[0], shop_config.snapshots[1].model_copy(update={"ref": head})]})
        runner = Runner(cfg, board, gateway=FakeGateway(), thinkers=[PerSnapshot()], log=lambda _m: None)
        runner.run()
        return runner

    go("main~1")  # the head as it was one commit ago
    runner = go("main")
    live = {f.key for f in runner.frames if f.type == "snapshot"}
    assert {n.frame for n in board.notes("repo.snapshot")} == live and len(live) == 2
    assert len(board.notes("repo.snapshot", current_only=False)) == 3  # the old head stays as history
    out = export_board(shop_config, board, None, tmp_path / "results")
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["kinds"]["repo.snapshot"] == 2 and len(manifest["snapshots"]) == 2
    # a thinker that is no longer in the catalogue takes its notes out of the view too
    Runner(shop_config, board, gateway=FakeGateway(), thinkers=[FeedPersona()], log=lambda _m: None).run()
    assert board.notes("repo.snapshot") == [] and len(board.notes("persona")) == 2


def test_a_changed_summary_is_a_new_note(board):
    a, b = persona_note(), persona_note()
    b.summary = "Persona cto, reworded"
    result = submit(board, [a, b])
    assert len(result.accepted) == 2 and a.id != b.id


def test_back_ticks_pair_up_and_plural_number_fields_match():
    hay = "OrderService\nissue_numbers:100"
    assert check_model_text(["A `x` b `OrderService` c"], hay) is None
    assert "`Missing`" in check_model_text(["A `x` b `Missing` c"], hay)
    assert check_model_text(["Fixes #100."], hay) is None


def test_live_mode_from_a_key_falls_back_to_off_without_the_live_gateway(monkeypatch):
    import builtins

    from checky.llm import gateway

    real_import = builtins.__import__

    def no_live(name, *args, **kw):
        if name == "checky.llm.live":
            raise ImportError("no live gateway in this build")
        return real_import(name, *args, **kw)

    monkeypatch.setattr(builtins, "__import__", no_live)
    monkeypatch.delenv("CHECKY_LLM_MODE", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    assert gateway.build_gateway().mode == "off"
    with pytest.raises(gateway.ModelUnavailable):
        gateway.build_gateway("live")


def test_a_failed_attempt_stays_on_record_when_the_run_is_tried_again(shop_config, board):
    class Flaky(Thinker):
        id, type, level, stage, frame = "t.flaky", "llm", 2, 1, "repo"
        consumes, produces = needs("persona"), ("metric.value",)
        fail = True

        def run(self, ctx):
            ctx.models.claude(system="s", user="u", schema={"type": "object"}, fake=lambda: {"v": 1})
            ctx.input_tokens += 100  # what the attempt cost
            if Flaky.fail:
                raise RuntimeError("boom")
            ctx.emit(Note(kind="metric.value", summary="Done", subject=[subject("repo", "shop")], valid_from=ALWAYS,
                          payload={"metric": "repo.files", "scope": "repo", "value": 1}))

    def go():
        Runner(shop_config, board, gateway=FakeGateway(), thinkers=[FeedPersona(), Flaky()], log=lambda _m: None).run()

    go()
    Flaky.fail = False
    go()
    attempts = [(r["status"], r["input_tokens"]) for r in board.runs() if r["thinker"] == "t.flaky"]
    assert attempts == [("failed", 100), ("done", 100)]


def test_omitted_sources_count_only_what_is_not_exported(shop_config, board, tmp_path):
    class ManyCommits(Thinker):
        id, type, level, stage, frame, produces = "t.commits", "feeder", 0, 1, "repo", ("git.commit",)

        def run(self, ctx):
            for i in range(60):
                sha = f"{i:040x}"
                ctx.emit(Note(kind="git.commit", summary=f"Commit {i}", subject=[subject("commit", sha)],
                              valid_from=f"2026-01-01T00:00:{i:02d}Z", locator={"commit": sha},
                              payload={"sha": sha, "author_name": "a", "author_key": "k",
                                       "author_date": "2026-01-01T00:00:00Z", "subject": f"Commit {i}"}))

    class Sum(Thinker):
        id, level, stage, frame = "t.sum", 2, 1, "repo"
        consumes, produces = needs("git.commit"), ("metric.value", "rule")

        def run(self, ctx):
            commits = ctx.inputs("git.commit")
            metric = ctx.emit(Note(kind="metric.value", summary="60 commits", subject=[subject("repo", "shop")],
                                   valid_from=ALWAYS, payload={"metric": "repo.files", "scope": "repo", "value": 60}))
            ctx.relate(metric, commits[0], "evidence")  # one commit is pulled into the export as evidence

    Runner(shop_config, board, gateway=FakeGateway(), thinkers=[ManyCommits(), Sum()], log=lambda _m: None).run()
    out = export_board(shop_config, board, None, tmp_path / "results")
    metric = json.loads((out / "notes" / "metric.value.json").read_text())["notes"][0]
    assert metric["omitted_sources"] == {"git.commit": 59}
    assert len(json.loads((out / "notes" / "git.commit.json").read_text())["notes"]) == 1


def test_a_consumer_whose_producer_is_gone_loses_its_old_output(shop_config, board):
    play(shop_config, board, ("a",))
    assert len(board.notes("metric.value")) == 1
    runner = Runner(shop_config, board, gateway=FakeGateway(), thinkers=[RuleCount()], log=lambda _m: None)
    runner.run()
    assert runner.dropped == ["t.rulecount"]
    assert board.notes("rule") == [] and board.notes("metric.value") == []


def test_a_relation_keeps_the_confidence_of_the_run_that_stated_it(shop_config, board):
    class Linker(Thinker):
        id, level, stage, frame = "t.conf", 2, 1, "repo"
        consumes, produces = needs("rule"), ()
        confidence = 0.8

        def fingerprint(self, ctx):
            return Linker.confidence

        def run(self, ctx):
            rules = ctx.inputs("rule")
            ctx.relate(rules[1], rules[0], "relates_to", confidence=Linker.confidence)

    def go(confidence):
        RuleFeed.rules, Linker.confidence = ("a", "b"), confidence
        Runner(shop_config, board, gateway=FakeGateway(), thinkers=[RuleFeed(), Linker()], log=lambda _m: None).run()
        return board.relations()[0].confidence

    assert go(0.8) == 0.8
    assert go(0.2) == 0.2
    assert go(0.8) == 0.8  # the earlier run is selected again, with its own value


def test_gate_refuses_a_rank_whose_finding_was_refused_and_model_evidence_without_a_pack(board):
    rule = Note(kind="rule", summary="Rule a", subject=[subject("rule", "a")], valid_from=ALWAYS,
                payload={"rule_id": "a", "title": "a", "type": "forbidden_dependency"})
    submit(board, [rule])
    gate = WriteGate(board)
    candidate = Note(kind="finding.candidate", summary="No key", subject=[subject("repo", "r")], valid_from=ALWAYS,
                     payload={"detector": "hub", "category": "architecture", "title": "t"}, finding_key="hub:r")
    candidate.frame = "repo"
    gate.check_note(candidate, "deterministic", 2)
    ranked = Note(kind="finding.ranked", summary="Rank 1", subject=[subject("repo", "r")], valid_from=ALWAYS,
                  payload={"finding": candidate.id, "finding_key": "hub:r", "detector": "hub", "title": "t", "rank": 1,
                           "score": 0.5, "factors": {}})
    ranked.frame = "repo"
    gate.check_note(ranked, "deterministic", 2)
    # the candidate has no source and is refused, so the rank that is about it must go too
    result = submit(board, [candidate, ranked], [Relation(ranked.id, rule.id, "derived_from")], level=2)
    assert result.accepted == [] and any("finding" in r.reason for r in result.rejected)
    # a model may not attach evidence to a note that is already on the board without a pack
    result = submit(board, [], [Relation(rule.id, rule.id.replace("n_", "n_x"), "evidence")], thinker_type="llm", level=3)
    assert result.relations == 0
    other = persona_note()
    submit(board, [other])
    result = submit(board, [], [Relation(rule.id, other.id, "evidence")], thinker_type="llm", level=3)
    assert result.relations == 0 and "without an evidence pack" in result.rejected[0].reason


def test_the_trace_of_a_replaced_note_keeps_evidence_another_thinker_attached(shop_config, board, tmp_path):
    class Finder(Thinker):
        id, level, stage, frame = "t.finder", 2, 1, "repo"
        consumes, produces = needs("rule"), ("finding.candidate",)
        title = "first wording"

        def fingerprint(self, ctx):
            return Finder.title

        def run(self, ctx):
            new = ctx.emit(Note(kind="finding.candidate", summary=Finder.title, subject=[subject("repo", "shop")],
                                valid_from=ALWAYS, finding_key="hub:shop",
                                payload={"detector": "hub", "category": "architecture", "title": Finder.title}))
            for old in ctx.board.notes("finding.candidate", current_only=False):
                if old.id != new.id:
                    ctx.relate(new, old, "supersedes")

    class Spans(Thinker):
        id, level, stage, frame = "t.evidence", 0, 1, "repo"
        consumes, produces = needs("finding.candidate"), ("code.span",)

        def run(self, ctx):
            for finding in ctx.inputs("finding.candidate"):
                name = finding.payload["title"]
                span = ctx.emit(Note(kind="code.span", summary=f"Line for {name}", subject=[subject("file", name)],
                                     valid_from=ALWAYS, locator={"commit": "abc1234", "path": name, "start": 1, "end": 1},
                                     payload={"path": name, "start": 1, "end": 1, "text": name, "commit": "abc1234"}))
                ctx.relate(finding, span, "evidence")

    def go(title):
        RuleFeed.rules, Finder.title = ("a",), title
        Runner(shop_config, board, gateway=FakeGateway(), thinkers=[RuleFeed(), Finder(), Spans()], log=lambda _m: None).run()

    go("first wording")
    go("second wording")
    out = export_board(shop_config, board, None, tmp_path / "results")
    spans = json.loads((out / "notes" / "code.span.json").read_text())["notes"]
    assert {s["summary"]: s["current"] for s in spans} == {"Line for first wording": False, "Line for second wording": True}
    old = next(n for n in json.loads((out / "notes" / "finding.candidate.json").read_text())["notes"] if not n["current"])
    relations = json.loads((out / "relations.json").read_text())
    assert sorted(r["type"] for r in relations if r["from"] == old["id"]) == ["derived_from", "evidence"]


def test_a_board_of_an_older_version_is_refused(tmp_path):
    import sqlite3

    from checky.board.store import Board, BoardOutdated

    path = tmp_path / "old.sqlite"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE notes (id TEXT PRIMARY KEY)")
    db.commit()
    db.close()
    with pytest.raises(BoardOutdated, match="older version"):
        Board(path)
    fresh = Board(tmp_path / "new.sqlite")
    fresh.close()
    Board(tmp_path / "new.sqlite").close()  # opening it again is fine


def test_a_refused_model_call_still_counts_its_cost(shop_config, board):
    from checky.llm.gateway import ModelRefused, ModelResult

    class Refusing(FakeGateway):
        def claude(self, **kw):
            raise ModelRefused("refused", ModelResult({}, model="m", input_tokens=40, output_tokens=2, cost_usd=0.01))

    class Asker(Thinker):
        id, type, level, stage, frame = "t.refused", "llm", 3, 1, "repo"
        consumes, produces = needs("persona"), ("metric.value",)

        def run(self, ctx):
            try:
                ctx.models.claude(system="s", user="u", schema={"type": "object"}, fake=lambda: {})
            except ModelRefused:
                ctx.reject("answer", "the model refused")

    Runner(shop_config, board, gateway=Refusing(), thinkers=[FeedPersona(), Asker()], log=lambda _m: None).run()
    run = next(r for r in board.runs() if r["thinker"] == "t.refused")
    assert (run["input_tokens"], run["output_tokens"], run["cost_usd"]) == (40, 2, 0.01)


def test_module_patterns_are_not_shared_between_configurations():
    from checky.config import RepoConfig

    def cfg(pattern):
        return RepoConfig(name="r", path=".", modules=[{"pattern": pattern}])

    seen = set()
    for i in range(200):  # many short-lived objects: an id of a freed one is reused
        seen.add(cfg(f"a{i}/{{module}}/**").module_of(f"a{i}/core/X.java")[0])
        assert cfg(f"b{i}/{{module}}/**").module_of(f"a{i}/core/X.java") == (None, "")
    assert seen == {"core"}


class Answers(FakeGateway):
    """Refuses the personas in ``refuse`` and is out of service for those in ``down``. Counts the calls."""

    def __init__(self, refuse=(), down=()):
        self.refuse, self.down, self.calls = set(refuse), set(down), []

    def claude(self, *, user, **kw):
        from checky.llm.gateway import ModelRefused, ModelResult, ModelUnavailable

        self.calls.append(user)
        if user in self.down:
            raise ModelUnavailable("the service is down")
        if user in self.refuse:
            raise ModelRefused("refused", ModelResult({}, model="m", input_tokens=40, cost_usd=0.01))
        return ModelResult({"v": 1}, model="m", input_tokens=40, cost_usd=0.01)


class AskPerPersona(Thinker):
    """One paid answer per persona. Keeps the answers it has before it asks, as the model thinkers do."""

    id, type, level, stage, frame = "t.items", "llm", 2, 1, "repo"
    consumes, produces = needs("persona"), ("metric.value",)

    def run(self, ctx):
        from checky.llm.gateway import ModelRefused

        missing = []
        for persona in ctx.inputs("persona"):  # keep first: a stop at one item must not hide the answers after it
            history = ctx.board.incoming(persona.id, "derived_from", current_only=False)
            old = [n for n in ctx.board.get_many(r.src for r in history) if n.thinker == self.id]
            if old:
                ctx.keep(old[0])
            else:
                missing.append(persona)
        for persona in missing:
            pid = persona.payload["persona_id"]
            try:
                ctx.models.claude(system="s", user=pid, schema={"type": "object"}, fake=dict)
            except ModelRefused as err:
                ctx.reject("answer", str(err), "metric.value", pid)
                continue
            ctx.emit(Note(kind="metric.value", summary=f"Answer for {pid}", subject=persona.subject, valid_from=ALWAYS,
                          payload={"metric": "repo.files", "scope": "repo", "value": 1}), sources=[persona])


class ThreePersonas(FeedPersona):
    id = "t.three"

    def run(self, ctx):
        for pid in ("cto", "engineer", "reader"):  # they are asked in this order, the order of their note ids
            ctx.emit(persona_note(pid))


def answers_on(board):
    return sorted(n.summary for n in board.notes("metric.value"))


def item_runs(board):
    return [(r["status"], len(r["output_ids"]), len(r["rejected"])) for r in board.runs() if r["thinker"] == "t.items"]


def test_a_model_run_with_a_refused_item_is_shown_but_not_finished(shop_config, board):
    def go(gateway):
        runner = Runner(shop_config, board, gateway=gateway, thinkers=[ThreePersonas(), AskPerPersona()],
                        log=lambda _m: None)
        return [line["status"] for line in runner.run() if line["thinker"] == "t.items"], gateway.calls

    # one answer is refused: the two others are shown, and the run does not count as finished
    assert go(Answers(refuse={"engineer"})) == (["partial"], ["cto", "engineer", "reader"])  # one attempt per invocation
    assert answers_on(board) == ["Answer for cto", "Answer for reader"]
    assert board.find_done_run("t.items", "1.0.0", "repo", board.runs()[-1]["input_hash"]) is None
    # the next invocation runs the thinker again. It keeps what it has and asks only for the missing answer
    assert go(Answers(refuse={"engineer"})) == (["partial"], ["engineer"])
    assert answers_on(board) == ["Answer for cto", "Answer for reader"]
    assert go(Answers()) == (["done"], ["engineer"])
    assert answers_on(board) == ["Answer for cto", "Answer for engineer", "Answer for reader"]
    assert all(len(board.outgoing(n.id, "derived_from")) == 1 for n in board.notes("metric.value"))
    assert go(Answers()) == ([], [])  # finished: nothing runs
    # every attempt stays on record with what it cost
    assert item_runs(board) == [("partial", 2, 1), ("partial", 2, 1), ("done", 3, 0)]
    assert [r["cost_usd"] for r in board.runs() if r["thinker"] == "t.items"] == [0.03, 0.01, 0.01]


def test_a_service_error_in_the_middle_does_not_lose_the_paid_answers(shop_config, board):
    def go(gateway):
        runner = Runner(shop_config, board, gateway=gateway, thinkers=[ThreePersonas(), AskPerPersona()],
                        log=lambda _m: None)
        return [(line["status"], line["notes"], line["error"]) for line in runner.run() if line["thinker"] == "t.items"]

    # the service fails at the third item: the two answers before it were paid for and are kept
    assert go(Answers(down={"reader"})) == [("partial", 2, "stopped early: the service is down")]
    assert answers_on(board) == ["Answer for cto", "Answer for engineer"]
    run = next(r for r in board.runs() if r["thinker"] == "t.items")
    assert (run["input_tokens"], run["cost_usd"]) == (80, 0.02)
    # still down: the answers stay, nothing is asked twice
    down = Answers(down={"reader"})
    assert go(down) == [("partial", 2, "stopped early: the service is down")] and down.calls == ["reader"]
    assert answers_on(board) == ["Answer for cto", "Answer for engineer"]
    # back in service: only the missing answer is asked
    back = Answers()
    assert go(back) == [("done", 3, None)] and back.calls == ["reader"]
    assert len(answers_on(board)) == 3


class StopAt(Answers):
    """Raises SystemExit at the persona in ``stop``, as the handler of SIGTERM does in checky.cli."""

    def __init__(self, stop):
        super().__init__()
        self.stop = stop

    def claude(self, *, user, **kw):
        if user == self.stop:
            self.calls.append(user)
            raise SystemExit(143)
        return super().claude(user=user, **kw)


def test_a_stop_by_a_signal_keeps_the_paid_answers_and_ends_the_process(shop_config, board):
    def go(gateway):
        runner = Runner(shop_config, board, gateway=gateway, thinkers=[ThreePersonas(), AskPerPersona()],
                        log=lambda _m: None)
        return runner.run()

    with pytest.raises(SystemExit):
        go(StopAt("reader"))
    # the two answers before the stop were paid for and are on the board
    assert answers_on(board) == ["Answer for cto", "Answer for engineer"]
    run = next(r for r in board.runs() if r["thinker"] == "t.items")
    assert run["status"] == "partial" and run["error"] == "stopped by a signal (SystemExit)"
    # the next start asks only for the missing answer
    back = Answers()
    go(back)
    assert back.calls == ["reader"] and len(answers_on(board)) == 3


class StopAfterOne(FeedPersona):
    id = "t.stops"

    def run(self, ctx):
        ctx.emit(persona_note("cto"))
        raise SystemExit(143)


def test_a_stop_by_a_signal_skips_a_deterministic_run(shop_config, board):
    with pytest.raises(SystemExit):
        Runner(shop_config, board, gateway=FakeGateway(), thinkers=[StopAfterOne()], log=lambda _m: None).run()
    run = next(r for r in board.runs() if r["thinker"] == "t.stops")
    assert run["status"] == "skipped" and run["output_ids"] == []
    assert board.notes("persona") == []


def test_a_retry_that_stops_early_keeps_the_answers_it_did_not_reach(shop_config, board):
    def go(gateway):
        Runner(shop_config, board, gateway=gateway, thinkers=[ThreePersonas(), AskPerPersona()], log=lambda _m: None).run()
        return gateway.calls

    # cto and reader are answered, engineer is refused
    go(Answers(refuse={"engineer"}))
    assert answers_on(board) == ["Answer for cto", "Answer for reader"]
    # the retry asks only for engineer, and the service is down: the answer for reader, which comes after engineer, stays
    assert go(Answers(down={"engineer"})) == ["engineer"]
    assert answers_on(board) == ["Answer for cto", "Answer for reader"]
    assert item_runs(board)[-1] == ("partial", 2, 0)


def test_a_model_run_that_got_nowhere_is_skipped_and_tried_again(shop_config, board):
    from checky.llm.gateway import BudgetExceeded

    class Broke(FakeGateway):
        def claude(self, **kw):
            raise BudgetExceeded("the limit is reached")

    def go(gateway):
        runner = Runner(shop_config, board, gateway=gateway, thinkers=[ThreePersonas(), AskPerPersona()],
                        log=lambda _m: None)
        return [(line["status"], line["error"]) for line in runner.run() if line["thinker"] == "t.items"]

    assert go(Broke()) == [("skipped", "stopped early: the limit is reached")]
    assert go(Broke()) == [("skipped", "stopped early: the limit is reached")]  # not finished: tried again
    assert go(Answers()) == [("done", None)] and len(answers_on(board)) == 3


def test_a_skipped_run_leaves_the_export_as_it_is(shop_config, board):
    from checky.llm.gateway import BudgetExceeded

    class Broke(FakeGateway):
        def claude(self, **kw):
            raise BudgetExceeded("the limit is reached")

    def go():
        runner = Runner(shop_config, board, gateway=Broke(), thinkers=[ThreePersonas(), AskPerPersona()],
                        log=lambda _m: None)
        return [line["status"] for line in runner.run() if line["thinker"] == "t.items"], runner.changed

    assert go() == (["skipped"], True)  # t.three wrote the personas
    assert go() == (["skipped"], False)  # only the skipped run: nothing a view shows has changed


def _pack_notes():
    """A pull request 13013 whose title names issue 42, its commit, and a code span."""
    pull = Note(kind="github.pull_request", summary='PR #13013 "Fix issue #42 in the scheduler", merged on 2025-01-02.',
                subject=[subject("pr", "13013")], valid_from="2025-01-01T00:00:00Z", locator={"url": "u"},
                payload={"number": 13013, "title": "Fix issue #42 in the scheduler", "created_at": "2025-01-01",
                         "body": "Also see `GhostMailer` and abcdef1234567 and issue #77.", "url": "u"})
    commit = Note(kind="git.commit", summary="Commit 1a2b3c4d5e by Ann on 2025-01-02: Fix the scheduler",
                  subject=[subject("commit", "1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d")], valid_from="2025-01-02T00:00:00Z",
                  locator={"commit": "1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d"},
                  payload={"sha": "1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d", "author_name": "Ann", "author_key": "k",
                           "author_date": "2025-01-02", "subject": "Fix the scheduler", "body": "Touches `ShadowJob`."})
    span = Note(kind="code.span", summary="Lines 10 to 12 of src/sched/Scheduler.java", subject=[subject("file", "src/sched/Scheduler.java")],
                valid_from="2025-01-02T00:00:00Z",
                locator={"commit": "1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d", "path": "src/sched/Scheduler.java", "start": 10, "end": 12,
                         "url": "https://github.com/example/shop/blob/1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d/src/sched/Scheduler.java#L10-L12"},
                payload={"path": "src/sched/Scheduler.java", "start": 10, "end": 12, "text": "class Scheduler { void runJob() {} }",
                         "commit": "1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d"})
    return [pull, commit, span]


def test_the_gate_checks_references_by_type():
    from checky.board.gate import check_references

    pack = _pack_notes()
    # the old check on flattened text lets a pull request vouch for an issue number in its title
    flat = "\n".join(n.summary + json.dumps(n.payload) for n in pack)
    assert check_model_text(["Introduced in PR #42."], flat) is None
    assert "pull request #42" in check_references(["Introduced in PR #42."], pack)
    assert "pull request #42" in check_references(["Introduced in pull request 42."], pack)
    assert "#42" in check_references(["See #42."], pack)  # 42 stands only in a title, it is no issue of the pack
    assert check_references(["PR #13013 fixed it, see #13013."], pack) is None
    # the issue is in the pack once a change links it: "#42" and "issue #42" pass, "PR #42" still not
    change = Note(kind="change", summary="Pull request #13013", subject=[subject("pr", "13013")],
                  valid_from="2025-01-02T00:00:00Z",
                  payload={"change_id": "pr:13013", "title": "Fix issue #42", "pr_number": 13013, "issue_numbers": [42],
                           "commits": ["1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d"], "intent": "Fixes `IntentOnly`."})
    assert check_references(["See issue #42 and #42."], [*pack, change]) is None
    assert "pull request #42" in check_references(["PR #42"], [*pack, change])
    # commits: a short hash of a known commit, not a hash that only a pull request body names
    assert check_references(["Commit 1a2b3c4 and 1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d."], pack) is None
    assert "abcdef1234567" in check_references(["Commit abcdef1234567."], pack)
    # names: from code, paths, symbols and titles, not from the free text of a pull request, a commit or a change
    assert check_references(["`Scheduler` in `src/sched/Scheduler.java` calls `runJob`."], pack) is None
    for name in ("GhostMailer", "ShadowJob", "IntentOnly"):
        assert f"`{name}`" in check_references([f"Uses `{name}`."], [*pack, change])


def test_the_gate_refuses_a_note_that_cites_an_issue_as_a_pull_request(board):
    pack = _pack_notes()
    submit(board, pack)
    ids = [n.id for n in pack]

    def draft(decision):
        adr = Note(kind="adr", summary="Derived decision (draft): scheduler", subject=[subject("adr", "derived-1")],
                   valid_from="2025-01-02T00:00:00Z",
                   payload={"adr_id": "derived-1", "title": "Scheduler", "origin": "derived", "adr_status": "proposed",
                            "decision": decision, "sources": ids[:1]})
        adr.frame = "repo"
        WriteGate(board).check_note(adr, "llm", 3)
        return submit(board, [adr], [Relation(adr.id, ids[0], "derived_from")], thinker_type="llm", level=3,
                      packs={adr.id: ids})

    result = draft("The changes suggest that the team decided this in PR #42.")
    assert result.accepted == [] and "pull request #42" in result.rejected[0].reason
    assert len(draft("The changes suggest that the team decided this in PR #13013.").accepted) == 1


def test_code_mentions_in_plain_prose_must_come_from_the_pack():
    from checky.board.gate import check_code_mentions

    pack = _pack_notes()
    assert check_code_mentions(["The Scheduler in src/sched/Scheduler.java:11 calls runJob()."], pack) is None
    assert "src/ghost.py:99" in check_code_mentions(["InvoiceMailer fails at src/ghost.py:99."], pack)
    assert "src/sched/Scheduler.java:40" in check_code_mentions(["See src/sched/Scheduler.java:40."], pack)
    assert "InvoiceMailer" in check_code_mentions(["InvoiceMailer fails often."], pack)
    assert "send_invoice" in check_code_mentions(["It calls send_invoice."], pack)
    assert check_code_mentions(["Modules depend on each other. Billing grows."], pack) is None


def test_the_gate_reads_lists_spellings_and_whole_names():
    from checky.board.gate import check_code_mentions, check_references

    pack = _pack_notes()
    change = Note(kind="change", summary="Pull request #13013", subject=[subject("pr", "13013")],
                  valid_from="2025-01-02T00:00:00Z",
                  payload={"change_id": "pr:13013", "title": "Fix issue #42", "pr_number": 13013, "issue_numbers": [42],
                           "commits": ["1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d"], "intent": ""})
    with_issue = [*pack, change]
    # the label covers every number of a list, in any spelling
    for text in ("PRs #13013 and #42", "PRs 13013, 42", "pr #42", "PULL REQUEST #42", "Pull  requests #13013 or #42"):
        assert "pull request #42" in check_references([text], with_issue), text
    assert check_references(["PRs #13013 and #13013, and issue #42."], with_issue) is None
    # a name must stand in the pack as a whole name
    assert "`Schedule`" in check_references(["The class `Schedule`."], pack)
    assert "`sched/Sched`" in check_references(["In `sched/Sched`."], pack)
    assert check_references(["`Scheduler`, `runJob` and `sched/Scheduler.java`."], pack) is None
    assert "runJo" in check_code_mentions(["It calls runJo() in the class."], pack)  # runJo is not runJob
    # a hash of digits only after the word "commit"
    assert "1234567" in check_references(["See commit 1234567."], pack)
    assert check_references(["It has 1234567 lines."], pack) is None
    # a file name with several dots
    assert "src/ghost.component.ts:991" in check_code_mentions(["See src/ghost.component.ts:991."], pack)
    assert "src/app/ghost.component.ts" in check_code_mentions(["See src/app/ghost.component.ts."], pack)
    # a file name without a folder
    assert "Ghost.java" in check_code_mentions(["The class in Ghost.java grows."], pack, names=False)
    assert check_code_mentions(["Scheduler.java runs on Node.js, see README.md."], pack, names=False) is None
    assert "ghost.component.ts" in check_code_mentions(["The fix belongs in ghost.component.ts."], pack, names=False)
    assert check_code_mentions(["The fix belongs in Scheduler.java."], pack, names=False) is None
    # a count after a pull request is no pull request, a list still is
    change_pack = [*pack, change]
    assert check_references(["In PR #13013, 2 modules changed."], change_pack) is None
    assert check_references(["PRs #13013 and #13013, 2 of them large."], change_pack) is None
    assert "pull request #2" in check_references(["PRs 13013, 2."], change_pack)
    assert "pull request #42" in check_references(["PR #13013 and #42 moved it."], change_pack)
    assert "pull request #14" in check_references(["PRs 13013, 13013 and 14."], change_pack)
    assert check_references(["I reviewed PRs #13013, #13013, and 2 commits."], change_pack) is None
    # a number is a pull request before a verb, and an issue is no pull request
    assert "pull request #99" in check_references(["PRs 13013 and 99 changed billing."], change_pack)
    assert "pull request #42" in check_references(["PRs 13013 and 42 changed the build."], change_pack)
    assert "pull request #42" in check_references(["PRs 13013, 13013, and 42 changed the build."], change_pack)
    # it is a count before the thing that is counted, after a comma and after "and" alone
    assert check_references(["PRs #13013 and #13013 and 2 commits."], change_pack) is None
    assert check_references(["PRs #13013 and #13013 and 1 file changed."], change_pack) is None
    # a singular noun counts only behind the number 1: "change" and "test" are verbs behind any other number
    assert "pull request #99" in check_references(["PRs 13013 and 99 change billing."], change_pack)
    assert "pull request #42" in check_references(["PRs 13013 and 42 test the build."], change_pack)
    # a word that is not on the list of counted things may be a verb, also one that ends in "s"
    assert "pull request #99" in check_references(["PRs 13013 and 99 address the same regression."], change_pack)
    assert "pull request #99" in check_references(["PRs 13013 and 99 discuss the build."], change_pack)
    # "more" and "further" say nothing alone, only before the thing that is counted
    assert "pull request #99" in check_references(["PRs 13013 and 99 further reduce latency."], change_pack)
    assert "pull request #99" in check_references(["PRs 13013 and 99 more than doubled the build time."], change_pack)
    assert check_references(["PRs #13013 and #13013 and 2 more commits."], change_pack) is None
    assert check_references(["PRs #13013, #13013, and 3 other files."], change_pack) is None
    # a colon behind the label
    assert "pull request #42" in check_references(["Merged PRs: #13013 and #42."], change_pack)
    assert check_references(["Merged PR: #13013."], change_pack) is None
    for label in ("**Merged PRs:**", "**Merged PRs**:", "_PRs_", "`PRs`:"):
        assert "pull request #42" in check_references([f"{label} #13013 and #42."], change_pack), label
    assert check_references(["**Merged PRs:** #13013 and #13013."], change_pack) is None
    # a label in back-ticks is no name of code, and the marks of emphasis may stand around a number
    assert check_references(["`PRs`: #13013 and #13013."], change_pack) is None
    assert check_references(["`PRs`: `#13013`, `#13013`"], change_pack) is None
    assert "`pr`" in check_references(["The scheduler reads the `pr` field."], [pack[2]])  # no label: a name of code
    for text in ("Merged PRs: **#13013** and **#42**.", "PRs _#13013_ and _42_.", "PRs `#13013`, `#42`"):
        assert "pull request #42" in check_references([text], change_pack), text
    assert check_references(["Merged PRs: **#13013** and **#13013**, and 2 commits."], change_pack) is None
    # a note in brackets behind an item does not end the list
    assert "pull request #42" in check_references(["Merged PRs: #13013 (implementation) and #42 (tests)."], change_pack)
    assert check_references(["Merged PRs: #13013 (implementation), #13013 (tests), and 2 commits."], change_pack) is None
    # "of" counts only in "of them" and the like
    assert "pull request #42" in check_references(["PRs 13013 and 42 of the series both fix the build."], change_pack)
    assert check_references(["PRs #13013 and #13013, 2 of which are large."], change_pack) is None
    assert check_references(["We reviewed PRs #13013, #13013, and 2 more of those on the shortlist."], change_pack) is None
    assert "pull request #42" in check_references(["PRs 13013 and 42 more of the same."], change_pack)
    assert check_references(["PRs 13013, 13013, and 3 regressions followed."], change_pack) is None
    # a range must be shown as a whole, also in the form of a link, and a long file ending is a file too
    link = "https://github.com/example/shop/blob/1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d/src/sched/Scheduler.java"
    for cited in ("src/sched/Scheduler.java:10-90", "src/sched/Scheduler.java#L99", "src/sched/Scheduler.java#L10-L90",
                  "src/main/resources/application.properties:991", "src/sched/Scheduler.java:10\u201390",
                  "src/sched/Scheduler.java:12-10", f"{link}#L10-L90", "legacy/src/sched/Scheduler.java#L10-L12",
                  f"{link.replace('/src/', '/legacy/src/')}#L10-L12", f"{link.replace('example/shop', 'other/repo')}#L10-L12",
                  f"{link.replace('1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d', 'ffffffffffffffffffffffffffffffffffffffff')}#L10-L12"):
        problem = check_code_mentions([f"See {cited}."], pack, names=False)
        assert problem and "no note of the evidence pack shows" in problem, cited
    for cited in ("src/sched/Scheduler.java:10-12", "src/sched/Scheduler.java#L11", "Scheduler.java#L10-L12",
                  "src/sched/Scheduler.java:10\u201312", f"{link}#L10-L12"):
        assert check_code_mentions([f"See {cited}."], pack, names=False) is None, cited
    # a whole address without lines names a file at a commit, and one place of the pack must show it
    assert check_code_mentions([f"See {link}."], pack, names=False) is None
    for cited in (link.replace("/src/", "/old/src/"), link.replace("example/shop", "other/repo"),
                  link.replace("1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d", "develop")):
        assert "that file at that commit" in check_code_mentions([f"See {cited}."], pack, names=False), cited
    # a query between the path and the lines hides no line
    assert "that line" in check_code_mentions([f"See {link}?plain=1#L90."], pack, names=False)
    assert check_code_mentions([f"See {link}?plain=1#L11."], pack, names=False) is None
    # a note may show a file as a whole: its locator vouches for a link without lines, and for no line
    spec = Note(kind="api.spec", summary="API description api/openapi.yaml", subject=[subject("file", "api/openapi.yaml")],
                valid_from="2025-01-02T00:00:00Z",
                locator={"commit": "1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d", "path": "api/openapi.yaml",
                         "url": "https://github.com/example/shop/blob/1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d/api/openapi.yaml"},
                payload={"path": "api/openapi.yaml"})
    whole = link.replace("src/sched/Scheduler.java", "api/openapi.yaml")
    assert check_code_mentions([f"See {whole}."], [*pack, spec], names=False) is None
    assert "that line" in check_code_mentions([f"See {whole}#L3."], [*pack, spec], names=False)
    assert "api/openapi.yaml:3" in check_code_mentions(["See api/openapi.yaml:3."], [*pack, spec], names=False)
    for zero in (f"{whole}#L0", "api/openapi.yaml:0", "api/openapi.yaml#L0"):  # there is no line 0
        assert "no note of the evidence pack shows that line" in check_code_mentions([f"See {zero}."], [*pack, spec], names=False)
    # the file list of a commit shows no file: it names also what the commit deleted
    deleting = Note(kind="git.commit", summary="Commit 9f8e7d6c5b by Ann on 2025-01-03: Remove the old job",
                    subject=[subject("commit", "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432")], valid_from="2025-01-03T00:00:00Z",
                    locator={"commit": "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432",
                             "url": "https://github.com/example/shop/commit/9f8e7d6c5b4a39281706f5e4d3c2b1a098765432"},
                    payload={"sha": "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432", "author_name": "Ann", "author_key": "k",
                             "author_date": "2025-01-03", "subject": "Remove the old job",
                             "files": [{"path": "src/sched/OldJob.java", "additions": 0, "deletions": 43}]})
    gone = link.replace("1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d", "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432").replace(
        "src/sched/Scheduler.java", "src/sched/OldJob.java")
    assert "that file at that commit" in check_code_mentions([f"See {gone}."], [*pack, deleting], names=False)
    # a path with brackets, plain and escaped, and an address inside a Markdown link
    page = Note(kind="code.span", summary="Lines 1 to 9 of dashboard/src/app/[repo]/drift/page.tsx",
                subject=[subject("file", "dashboard/src/app/[repo]/drift/page.tsx")], valid_from="2025-01-02T00:00:00Z",
                locator={"commit": "1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d", "path": "dashboard/src/app/[repo]/drift/page.tsx",
                         "start": 1, "end": 9, "url": link.replace("src/sched/Scheduler.java", "dashboard/src/app/%5Brepo%5D/drift/page.tsx")},
                payload={"path": "dashboard/src/app/[repo]/drift/page.tsx", "start": 1, "end": 9, "text": "export default"})
    for spelled in ("dashboard/src/app/[repo]/drift/page.tsx", "dashboard/src/app/%5Brepo%5D/drift/page.tsx"):
        address = link.replace("src/sched/Scheduler.java", spelled)
        assert check_code_mentions([f"See {address}#L2-L3, and [the page]({address})."], [*pack, page], names=False) is None
        assert "that line" in check_code_mentions([f"See {address}?plain=1#L99."], [*pack, page], names=False)
    # repository, commit, path and lines must come from the same place: the lines of one commit do not vouch
    # for another commit of the pack, and a repository that some text mentions does not vouch for a link
    other = "9f8e7d6c5b4a39281706f5e4d3c2b1a098765432"
    later = Note(kind="code.span", summary="Lines 40 to 42 of src/sched/Scheduler.java", valid_from="2025-01-03T00:00:00Z",
                 subject=[subject("file", "src/sched/Scheduler.java")],
                 locator={"commit": other, "path": "src/sched/Scheduler.java", "start": 40, "end": 42,
                          "url": f"https://github.com/example/shop/blob/{other}/src/sched/Scheduler.java#L40-L42"},
                 payload={"path": "src/sched/Scheduler.java", "start": 40, "end": 42, "commit": other,
                          "text": "// see https://github.com/other/repo/pull/7"})
    two = [*pack, later]
    assert check_code_mentions([f"See {link}#L10-L12 and {link.replace('1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d', other)}#L40-L42."],
                               two, names=False) is None
    for cited in (f"{link.replace('1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d', other)}#L10-L12", f"{link}#L40-L42",
                  f"{link.replace('example/shop', 'other/repo')}#L10-L12"):
        assert "no note of the evidence pack shows" in check_code_mentions([f"See {cited}."], two, names=False), cited
    # without the name check only files and lines count
    assert check_code_mentions(["InvoiceMailer fails often."], pack, names=False) is None
    assert "src/ghost.py:99" in check_code_mentions(["InvoiceMailer fails at src/ghost.py:99."], pack, names=False)


def test_the_gate_passes_the_true_texts_it_refused_before_and_not_their_lookalikes():
    """docs/adr/0245: the known limits of docs/adr/0199, each with the text that must stay refused."""
    from checky.board.gate import check_code_mentions, check_references

    pack = _pack_notes()
    sha = "1a2b3c4d5e6f7a8b9c0d1a2b3c4d5e6f7a8b9c0d"
    # 1. a count behind a heading of a state of pull requests
    for text in ("Merged PRs: 37.", "Open pull requests: 5", "**Merged PRs:** 37", "Merged PRs: 2, 1 of them automated.",
                 "Closed PRs: 12\nOpen PRs: 3"):
        assert check_references([text], pack) is None, text
    for text, number in (("Fixing PR: 14", 14), ("Related PRs: 14 was the cache fix.", 14),
                         ("Merged PRs: 14 was the cache fix.", 14), ("Merged PRs: 12, 14 and 15.", 12),
                         ("Merged PRs: 13013, 14.", 14), ("Merged PRs: 13013\nand 14.", 14),
                         ("**Status:** merged\n**PRs:** 14", 14), ("Merged PRs: 14; it fixed the cache.", 14),
                         ("Merged PRs: 14, 2 files changed.", 14), ("Reverted PRs: 14.", 14)):
        assert f"pull request #{number}" in check_references([text], pack), text
    # 2. a count of further pull requests, behind a word that says so
    for text in ("PRs #13013, #13013, and 3 other PRs.", "PR #13013 and 2 more pull requests."):
        assert check_references([text], pack) is None, text
    for text, number in (("PRs 13013 and 14 pull requests from the retry queue.", 14), ("PRs 13013 and 2 PRs.", 2),
                         ("PRs 13013 and 14 pull in the same dependency.", 14)):
        assert f"pull request #{number}" in check_references([text], pack), text
    # 5. a count of a noun that is not the form of a verb
    assert check_references(["PRs #13013, #13013, and 2 services."], pack) is None
    assert "pull request #1" in check_references(["PRs 13013 and 1 release the fix."], pack)
    # 3. a whole address without lines in back-ticks, bold or italics; only the opening marks close it
    link = f"https://github.com/example/shop/blob/{sha}/src/sched/Scheduler.java"
    wide = Note(kind="code.span", summary="Scheduler.java as a whole", subject=[subject("file", "src/sched/Scheduler.java")],
                valid_from="2025-01-02T00:00:00Z", locator={"commit": sha, "path": "src/sched/Scheduler.java", "url": link},
                payload={})
    whole = [*pack, wide]
    for text in (f"See `{link}`.", f"See **{link}**.", f"See _{link}_.", f"See {link}."):
        assert check_references([text], whole) is None and check_code_mentions([text], whole) is None, text
    for text in (f"See https://docs.example/*{link.removeprefix('https://')}*", f"See {link}_ for it."):
        assert "no note of the evidence pack shows" in (check_code_mentions([text], whole) or ""), text
    # 15. an acronym before a part of a class name is code; a product name is not; a method of it stays one name
    assert "names HTTPClient" in check_code_mentions(["The HTTPClient retries."], pack)
    assert check_code_mentions(["It reads the CAMPUSOnline export and runs ESLint."], pack) is None
    assert "names XMLParser.parse()" in check_code_mentions(["The fix moved into XMLParser.parse()."], pack)
    # 4. a whole address with lines in back-ticks is an address, not a name of code, and is read exactly
    assert check_references([f"See `{link}#L11`."], pack) is None
    assert "no note of the evidence pack shows" in check_references([f"See `{link}!#L11`."], pack)
    assert "no note of the evidence pack shows" in check_references([f"See `{link}#L99`."], pack)
    # a path that really ends in a sign is read the same way by both checks
    odd = Note(kind="code.span", summary="The file docs/Ship-it!", subject=[subject("file", "docs/Ship-it!")],
               valid_from="2025-01-02T00:00:00Z", payload={},
               locator={"commit": sha, "path": "docs/Ship-it!", "url": "https://github.com/example/shop/blob/x/y"})
    odd_link = f"`https://github.com/example/shop/blob/{sha}/docs/Ship-it!`"
    assert check_references([f"See {odd_link}."], [odd]) is None and check_code_mentions([f"See {odd_link}."], [odd]) is None
    # the revision of an address is a commit: a branch that starts with the hash is another revision
    branch = "https://github.com/example/shop/blob/1a2b3c4-preview/src/sched/Scheduler.java#L11"
    assert "no note of the evidence pack shows" in check_code_mentions([f"See {branch}."], pack)


def test_the_gate_refuses_code_that_the_pack_does_not_show(board):
    pack = _pack_notes()
    submit(board, pack)
    ids = [n.id for n in pack]

    def model_note(kind, payload, level):
        note = Note(kind=kind, summary=f"A {kind}", subject=[subject("repo", "shop")], valid_from="2025-01-02T00:00:00Z",
                    payload=payload)
        note.frame = "repo"
        WriteGate(board).check_note(note, "llm", level)
        return submit(board, [note], [Relation(note.id, ids[0], "derived_from")], thinker_type="llm", level=level,
                      packs={note.id: ids})

    def draft(decision):
        return model_note("adr", {"adr_id": "derived-1", "title": "Scheduler", "origin": "derived",
                                  "adr_status": "proposed", "decision": decision, "sources": ids[:1]}, 3)

    # a draft decision: no file with a line, no file and no code name that the pack does not show
    for text, part in (("The changes suggest a move to src/billing/InvoiceAdapter.java:100.", "InvoiceAdapter.java:100"),
                       ("The changes suggest that InvoiceAdapter took over.", "InvoiceAdapter"),
                       ("The changes suggest this since commit 1234567.", "commit 1234567")):
        result = draft(text)
        assert result.accepted == [] and part in result.rejected[0].reason, text
    assert len(draft("The changes suggest that the Scheduler in src/sched/Scheduler.java:11 runs every job.").accepted) == 1


def test_snapshots_of_the_same_moment_keep_the_order_of_the_repo_file(shop_config):
    from checky.config import RepoConfig
    from checky.runner.runner import resolve_frames

    class SameMoment:
        """A stand-in for the clone: every commit has the same date."""

        def rev_parse(self, ref):
            return {"aaa": "a" * 40, "bbb": "b" * 40}[ref]

        def commit_date(self, sha):
            return "2026-06-28T10:00:00Z"

    cfg = shop_config.model_copy(update={"quarterly_since": None})
    cfg = RepoConfig.model_validate({**cfg.model_dump(), "snapshots": [{"label": "pre-x", "commit": "bbb"},
                                                                         {"label": "post-x", "commit": "aaa"}],
                                     "compare": [["pre-x", "post-x"]]})
    frames = resolve_frames(cfg, SameMoment())
    # "post-x" sorts before "pre-x" by its label, and it is the later snapshot all the same
    assert [f.label for f in frames if f.type == "snapshot"] == ["pre-x", "post-x"]
    assert [(f.label, f.commit_from[:1], f.commit[:1]) for f in frames if f.type == "pair"] == [("pre-x..post-x", "b", "a")]


def test_the_last_snapshot_is_never_an_earlier_one_in_the_export(board):
    from checky.export import Rules
    from checky.runner.manifest import Frame

    def snap(label, sha, date):
        return Frame("snapshot", f"snap:{sha}", label, commit=sha, date=date, key_frame=True)

    # "t0" and "head" name the same commit: the detail of that snapshot must stay in the export
    rules = Rules(board, [snap("t0", "c" * 12, "2026-01-01T00:00:00Z"), snap("head", "c" * 12, "2026-01-01T00:00:00Z")])
    assert rules.last == "snap:" + "c" * 12 and rules.earlier == set()
    rules = Rules(board, [snap("t0", "a" * 12, "2025-01-01T00:00:00Z"), snap("head", "c" * 12, "2026-01-01T00:00:00Z")])
    assert rules.last == "snap:" + "c" * 12 and rules.earlier == {"snap:" + "a" * 12}


def test_exports_from_different_boards_take_the_same_publication_lock(shop_config, tmp_path, monkeypatch):
    from checky import export

    first_board, other_board = tmp_path / "first.sqlite", tmp_path / "other.sqlite"
    for path in (first_board, other_board):
        with closing(Board(path)) as store:
            play(shop_config, store, ("a",))
    results = tmp_path / "results"
    results.mkdir()
    alias = tmp_path / "results-alias"
    alias.symlink_to(results, target_is_directory=True)
    staging, release, second_started = Event(), Event(), Event()
    dump_lines = export._dump_lines

    def pause_in_staging(path, *args):
        dump_lines(path, *args)
        if path.name == "relations.json" and not staging.is_set():
            staging.set()
            assert release.wait(10)

    def publish(path, results, display_name):
        config = shop_config.model_copy(update={"display_name": display_name})
        with board_lock(path, lambda: None), closing(Board(path)) as store:
            if path == other_board:
                second_started.set()
            return export_board(config, store, out_root=results)

    monkeypatch.setattr(export, "_dump_lines", pause_in_staging)
    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(publish, first_board, results, "First board")
        try:
            assert staging.wait(5)
            assert (results / ".shop.new" / "relations.json").is_file()
            second = workers.submit(publish, other_board, alias, "Second board")
            assert second_started.wait(5)
            with (results / ".shop.export.lock").open("a") as handle:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            release.set()
        final = results / "shop"
        assert first.result(timeout=5) == second.result(timeout=5) == final
    assert json.loads((final / "manifest.json").read_text())["display_name"] == "Second board"
    assert json.loads((results / "index.json").read_text())["repos"][0]["display_name"] == "Second board"
    assert not (results / ".shop.new").exists() and not (results / ".shop.old").exists()


def test_the_gate_checks_the_text_inside_the_blocks_of_an_answer(board):
    pack = _pack_notes()
    question = Note(kind="question", summary="Question: what runs the jobs?", subject=[subject("repo", "shop")],
                    valid_from="2026-11-01T00:00:00Z", payload={"text": "What runs the jobs?", "intent": "question"})
    submit(board, [*pack, question])
    ids = [n.id for n in pack]

    def answer(text, title="Scheduler"):
        blocks = [{"component": "Tabs", "tabs": [{"title": title, "blocks": [{"component": "Text", "text": text}]}]}]
        note = Note(kind="answer", summary="Answer", subject=[subject("repo", "shop")], valid_from="2026-11-01T00:00:00Z",
                    payload={"question": question.id, "title": "The scheduler", "blocks": blocks})
        note.frame = "repo"
        WriteGate(board).check_note(note, "llm", 4)
        return submit(board, [note], [Relation(note.id, question.id, "derived_from")], thinker_type="llm", level=4,
                      packs={note.id: [*ids, question.id]})

    # a text deep inside the blocks is checked like the title
    refused = answer("See src/ghost.component.ts:991 for the fix.")
    assert refused.accepted == [] and "ghost.component.ts:991" in refused.rejected[0].reason
    assert "PR #42" in answer("It runs.", title="Since PR #42").rejected[0].reason.replace("pull request #", "PR #")
    assert len(answer("The Scheduler in src/sched/Scheduler.java:11 runs every job, see PR #13013.").accepted) == 1
    # the filter of a query is no visible text
    table = {"component": "Table", "query": {"kind": "question", "where": {"text": "What changed in PR #42?"}}}
    note = Note(kind="answer", summary="Answer with a table", subject=[subject("repo", "shop")],
                valid_from="2026-11-01T00:00:00Z", payload={"question": question.id, "title": "Earlier questions", "blocks": [table]})
    note.frame = "repo"
    WriteGate(board).check_note(note, "llm", 4)
    assert len(submit(board, [note], [Relation(note.id, question.id, "derived_from")], thinker_type="llm", level=4,
                      packs={note.id: [*ids, question.id]}).accepted) == 1


def test_the_manifest_states_the_cap_of_the_runs_behind_the_current_findings(shop_config, board, tmp_path):
    """The cap belongs to the detector runs that wrote the findings, not to the last invocation."""
    from checky.export import detector_limits

    class Finder(Thinker):
        id, level, stage, frame = "t.finder", 2, 1, "snapshot"
        consumes, produces = needs("persona"), ("finding.candidate",)
        count = 2

        def fingerprint(self, ctx):
            return {"cap": ctx.repo.limit("max_candidates_per_detector", 40), "count": self.count}

        def run(self, ctx):
            persona = ctx.inputs("persona")[0]
            for index in range(min(self.count, ctx.repo.limit("max_candidates_per_detector", 40))):
                ctx.emit(ctx.note("finding.candidate", f"Finding {index}", [subject("repo", ctx.repo.name)],
                                  {"detector": "t", "category": "architecture", "title": f"Finding {index}"},
                                  finding_key=f"t:{index}"), sources=[persona])

    def capped(cap):
        return shop_config.model_copy(update={"limits": {**shop_config.limits, "max_candidates_per_detector": cap}})

    def go(config, *thinkers, only=None):
        return Runner(config, board, gateway=FakeGateway(), thinkers=list(thinkers), only=only, log=lambda _m: None).run()

    def smallest():
        return detector_limits(board).get("max_candidates_per_detector")

    finder = Finder()
    assert [r["status"] for r in go(capped(2), FeedPersona(), finder)] == ["done"] * 3
    assert smallest() == 2
    # an invocation that runs only a feeder, with another cap in the configuration, changes nothing
    class OtherFeed(FeedPersona):
        id = "t.feed2"
        produces = ("rule",)

        def run(self, ctx):
            return

    assert [r["thinker"] for r in go(capped(100), FeedPersona(), OtherFeed(), finder, only={"t.feed", "t.feed2"})] == ["t.feed2"]
    assert smallest() == 2
    # the detector runs again with the larger cap and finds more: the manifest follows these runs
    finder.count = 3
    assert {r["thinker"] for r in go(capped(100), FeedPersona(), OtherFeed(), finder)} == {"t.finder"}
    assert smallest() == 100
    # the cap goes back to 2: the first runs are selected again, and the manifest states their cap
    finder.count = 2
    assert go(capped(2), FeedPersona(), OtherFeed(), finder) == []
    assert len(board.notes("finding.candidate")) == 4 and smallest() == 2
    # a board of an older version has no cap per run: the cap of its findings is not known
    board.set_meta("limits", {"max_candidates_per_detector": 40})
    assert smallest() is None
    # an invocation that leaves the detectors out changes nothing about that
    assert go(capped(2), FeedPersona(), OtherFeed(), finder, only={"t.feed", "t.feed2"}) == []
    assert smallest() is None
    # an invocation that skips the detectors for an unchanged input states their cap: the cap is part of the input
    assert go(capped(2), FeedPersona(), OtherFeed(), finder) == []
    assert smallest() == 2
    # the cap of each detector at each snapshot is stated too (docs/adr/0246): a detector that ran with a larger
    # cap does not make the others look complete
    class Other(Finder):
        id = "t.finder2"

        def run(self, ctx):
            persona = ctx.inputs("persona")[0]
            for index in range(min(2, ctx.repo.limit("max_candidates_per_detector", 40))):
                ctx.emit(ctx.note("finding.candidate", f"Other {index}", [subject("repo", ctx.repo.name)],
                                  {"detector": "u", "category": "architecture", "title": f"Other {index}"},
                                  finding_key=f"u:{index}"), sources=[persona])

    other = Other()
    go(capped(2), FeedPersona(), OtherFeed(), finder, other)
    finder.count = 3
    go(capped(100), FeedPersona(), OtherFeed(), finder, other, only={"t.feed", "t.finder"})
    limits = detector_limits(board)
    assert limits["max_candidates_per_detector"] == 2
    assert {tuple(sorted(caps.items())) for caps in limits["by_frame"].values()} == {(("t", 100), ("u", 2))}
    board.set_meta("limits", {})
    assert {tuple(sorted(caps.items())) for caps in detector_limits(board)["by_frame"].values()} == {
        (("t", None), ("u", None))}



def test_the_manifest_names_the_thinkers_that_never_ran_and_the_input_they_lack(shop_config, board):
    """docs/adr/0246: a thinker without input is listed with the needed kind no note has and its writers."""
    from checky.export import idle_thinkers

    board.set_meta("thinkers", ["ask.cli", "detector.rules", "feed.config", "relate.adr"])
    idle = {entry["thinker"]: entry for entry in idle_thinkers(board, {"code.dependency_graph": 3})}
    assert "ask.cli" not in idle and set(idle) == {"detector.rules", "feed.config", "relate.adr"}
    assert idle["detector.rules"]["missing"] == [{"kind": "rule", "writers": [{"thinker": "feed.config", "ran": False}]}]
    adr_writers = {w["thinker"] for w in idle["relate.adr"]["missing"][0]["writers"]}
    assert idle["relate.adr"]["missing"][0]["kind"] == "adr" and {"adr.retro", "feed.docs"} <= adr_writers
    assert idle["feed.config"]["missing"] == []  # a thinker that needs nothing and never ran yet
