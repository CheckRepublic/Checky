from __future__ import annotations

import json

from checky.llm.gateway import ModelRefused
from checky.thinkers.triage_finding import TriageFinding

from .model_stubs import Findings, Gateway, frame_key, run_record, run_thinkers, sources_of


def ranked_by_rank(board, frame):
    return sorted(board.notes("finding.ranked", frames=[frame]), key=lambda n: n.payload["rank"])


def ranking(board, frame):
    """Id, rank and score of every ranked finding of a snapshot, in the order of the ranking."""
    return [(n.id, n.payload["rank"], n.payload["score"]) for n in ranked_by_rank(board, frame)]


def test_triage_assesses_the_top_findings_of_head_only(shop_config, board):
    shop_config.limits["triage_top_n"] = 3
    # the ranking as it stands before the model thinker has run
    runner = run_thinkers(shop_config, board, [Findings(count=5)])
    head = frame_key(runner, "head")
    ranking_before = ranking(board, head)
    assert len(ranking_before) == 5 and not board.notes("finding.triage")

    gateway = Gateway()
    run_thinkers(shop_config, board, [Findings(count=5), TriageFinding()], gateway)
    notes = board.notes("finding.triage")
    assert len(notes) == 3 and gateway.count("triage.finding") == 3
    assert {n.frame for n in notes} == {head} and {n.level for n in notes} == {2}
    top = ranked_by_rank(board, head)[:3]
    by_finding = {n.payload["finding"]: n for n in notes}
    assert set(by_finding) == {r.payload["finding"] for r in top}
    for ranked in top:
        note, candidate = by_finding[ranked.payload["finding"]], board.get(ranked.payload["finding"])
        assert note.subject == candidate.subject
        assert sources_of(board, note) == {candidate.id}  # the model read the candidate, not the rank
        assert note.payload["plausible"] == 0.9 and note.payload["model"] == "fake-jev"
        assert note.payload["severity_confidence"] == 0.8
    # the model counts levels from 0, the note states 1 to 5: severity factor 0.9 gives level 4, so 5
    assert by_finding[top[0].payload["finding"]].payload["severity_score"] == 5.0
    assert by_finding[top[1].payload["finding"]].payload["severity_score"] == 3.0
    assert ranking(board, head) == ranking_before  # the same notes, ranks and scores as before the model ran
    assert by_finding[top[0].payload["finding"]].summary == (
        'Triage of "Module cycle between billing and orders": plausible 0.90, severity 5 of 5.')

    call = gateway.calls[0]
    state = json.loads(call["text"])
    assert set(state) == {"title", "detector", "category", "measures", "modules", "files", "locations"}
    assert state["title"] == "Module cycle between billing and orders" and len(state["locations"]) <= 3
    assert call["questions"]["plausible"]["type"] == "noul" and call["questions"]["severity"]["type"] == "score"
    assert len(call["questions"]["severity"]["criteria"]) == 5


def test_triage_runs_in_every_snapshot_the_limit_names(shop_config, board):
    shop_config.limits["model_snapshots"] = ["t0", "head"]
    runner = run_thinkers(shop_config, board, [Findings(count=2), TriageFinding()])
    assert {n.frame for n in board.notes("finding.triage")} == {frame_key(runner, "t0"), frame_key(runner, "head")}
    assert len(board.notes("finding.triage")) == 4


def test_triage_keeps_what_it_already_assessed(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, [Findings(count=3), TriageFinding()], gateway)
    assert gateway.count("triage.finding") == 3
    first = {n.id for n in board.notes("finding.triage")}
    run_thinkers(shop_config, board, [Findings(count=4), TriageFinding()], gateway)
    assert gateway.count("triage.finding") == 4  # only the new finding was asked
    now = {n.id for n in board.notes("finding.triage")}
    assert first < now and len(now) == 4


def test_triage_keeps_a_note_of_a_replaced_run_when_its_finding_comes_back(shop_config, board):
    gateway = Gateway()
    runner = run_thinkers(shop_config, board, [Findings(count=3), TriageFinding()], gateway)
    head = frame_key(runner, "head")
    third = ranked_by_rank(board, head)[2]
    (first,) = [n for n in board.notes("finding.triage") if sources_of(board, n) == {third.payload["finding"]}]

    run_thinkers(shop_config, board, [Findings(count=2), TriageFinding()], gateway)
    assert first.id not in {n.id for n in board.notes("finding.triage")}  # finding 3 is gone, and so is its note
    assert board.outgoing(first.id, "derived_from") == []  # its relation belongs to a replaced run

    # finding 3 comes back next to a new one: its note is found in the history and kept, with its relation
    run_thinkers(shop_config, board, [Findings(count=4), TriageFinding()], gateway)
    assert gateway.count("triage.finding") == 4  # three at first, then only finding 4
    assert first.id in {n.id for n in board.notes("finding.triage")} and len(board.notes("finding.triage")) == 4
    assert sources_of(board, first) == {third.payload["finding"]}


def test_a_finding_that_moves_to_another_rank_keeps_its_triage(shop_config, board):
    """The decision model reads the candidate only. A new rank is a new ranked note, and no new question."""
    gateway = Gateway()
    runner = run_thinkers(shop_config, board, [Findings(count=3), TriageFinding()], gateway)
    head = frame_key(runner, "head")
    before = {n.id for n in board.notes("finding.triage")}
    ranked_before = {n.id for n in ranked_by_rank(board, head)}
    assert gateway.count("triage.finding") == 3

    run_thinkers(shop_config, board, [Findings(count=3, shift=1), TriageFinding()], gateway)
    assert [n.payload["rank"] for n in ranked_by_rank(board, head)] == [2, 3, 4]
    assert not ranked_before & {n.id for n in ranked_by_rank(board, head)}  # every ranked note is a new note
    assert gateway.count("triage.finding") == 3  # and the model was not asked again
    assert {n.id for n in board.notes("finding.triage")} == before


def test_triage_asks_again_when_the_models_change(shop_config, board):
    class Other(Gateway):
        def identity(self):
            return "live:claude-haiku-5-5:low:jev-1.14"

    gateway, other = Gateway(), Other()
    thinkers = [Findings(count=3), TriageFinding()]
    run_thinkers(shop_config, board, thinkers, gateway)
    first = {n.id for n in board.notes("finding.triage")}
    # the same findings, other models: nothing of the first run is kept
    run_thinkers(shop_config, board, thinkers, other)
    second = {n.id for n in board.notes("finding.triage")}
    assert other.count("triage.finding") == 3 and len(second) == 3 and not first & second
    # a new finding with the other models still in use: their three notes are kept
    run_thinkers(shop_config, board, [Findings(count=4), TriageFinding()], other)
    assert other.count("triage.finding") == 4 and second < {n.id for n in board.notes("finding.triage")}
    # back to the first models and the first findings: that run is selected again, no model is asked
    run_thinkers(shop_config, board, thinkers, gateway)
    assert gateway.count("triage.finding") == 3 and {n.id for n in board.notes("finding.triage")} == first


def test_triage_skips_a_finding_that_was_not_analysed(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, [Findings(count=3, not_analysed=1), TriageFinding()], gateway)
    assert gateway.count("triage.finding") == 2 and len(board.notes("finding.triage")) == 2


def test_one_unusable_answer_does_not_cost_the_other_findings(shop_config, board):
    def answer(purpose, text, data):
        if "hub with 11" in text:
            raise ModelRefused("the model returned no usable output")
        if "hub with 12" in text:
            return {"severity": {"score": 2.0, "confidence": 0.5}}  # the probability is missing
        return data

    runner = run_thinkers(shop_config, board, [Findings(count=4), TriageFinding()], Gateway(answer=answer))
    assert len(board.notes("finding.triage")) == 2
    rejected = run_record(board, "triage.finding", frame_key(runner, "head"))["rejected"]
    assert [r["what"] for r in rejected] == ["answer", "answer"]
    assert "no usable output" in rejected[0]["reason"] and "no answer for plausible" in rejected[1]["reason"]


def test_triage_refuses_values_outside_their_range(shop_config, board):
    bad = {
        "hub with 11": {"plausible": {"noul": 1.1}, "severity": {"score": 2.0, "confidence": 0.5}},
        "hub with 12": {"plausible": {"noul": 0.9}, "severity": {"score": 2.0, "confidence": 1.2}},
        "hub with 13": {"plausible": {"noul": 0.9}, "severity": {"score": 5, "confidence": 0.5}},  # levels are 0 to 4
        "hub with 14": {"plausible": {"noul": float("nan")}, "severity": {"score": 2.0, "confidence": 0.5}},
    }

    def answer(purpose, text, data):
        return next((value for title, value in bad.items() if title in text), data)

    shop_config.limits["triage_top_n"] = 6
    runner = run_thinkers(shop_config, board, [Findings(count=6), TriageFinding()], Gateway(answer=answer))
    notes = board.notes("finding.triage")
    assert len(notes) == 2  # the cycle and the hub with 15
    assert not any("6 of 5" in n.summary for n in notes)
    assert all(0 <= n.payload["plausible"] <= 1 and 1 <= n.payload["severity_score"] <= 5 for n in notes)
    record = run_record(board, "triage.finding", frame_key(runner, "head"))
    assert [r["reason"].removeprefix("the answer has a value that cannot be used: ") for r in record["rejected"]] == [
        "plausible.noul is 1.1, outside the range 0 to 1", "severity.confidence is 1.2, outside the range 0 to 1",
        "severity.score is 5, outside the range 0 to 4", "plausible.noul is not a number"]
    assert record["status"] == "partial"  # the four findings are asked again at the next invocation


def test_the_schema_of_a_triage_note_refuses_values_outside_their_range():
    from pydantic import ValidationError

    from checky.kinds.stage2 import FindingTriage

    FindingTriage(finding="n_1", plausible=1.0, severity_score=5.0, severity_confidence=0.0)
    for bad in ({"plausible": 1.1}, {"plausible": 0.5, "severity_score": 6.0}, {"plausible": 0.5, "severity_score": 0.5},
                {"plausible": 0.5, "severity_confidence": 1.2}):
        try:
            FindingTriage(finding="n_1", **bad)
        except ValidationError:
            continue
        raise AssertionError(f"{bad} was accepted")


def test_triage_stops_at_the_token_budget_and_keeps_its_notes(shop_config, board, monkeypatch):
    monkeypatch.setattr(TriageFinding, "budget_tokens", 2500)
    gateway = Gateway(tokens=1000)
    runner = run_thinkers(shop_config, board, [Findings(count=6), TriageFinding()], gateway)
    assert gateway.count("triage.finding") == 3
    assert len(board.notes("finding.triage")) == 3
    record = run_record(board, "triage.finding", frame_key(runner, "head"))
    assert record["status"] == "partial" and "stopped early" in record["error"] and record["input_tokens"] == 3000


def test_a_retry_that_stops_early_keeps_the_triage_it_did_not_reach(shop_config, board):
    from checky.llm.gateway import ModelUnavailable

    shop_config.limits["triage_top_n"] = 3
    runner = run_thinkers(shop_config, board, [Findings(count=3)])
    head = frame_key(runner, "head")
    first, second, third = (board.get(r.payload["finding"]) for r in ranked_by_rank(board, head))

    def failing(error):
        def answer(purpose, text, data):
            if json.loads(text)["title"] == second.payload["title"]:
                raise error
            return data
        return answer

    run_thinkers(shop_config, board, [Findings(count=3), TriageFinding()], Gateway(answer=failing(ModelRefused("refused"))))
    assert {n.payload["finding"] for n in board.notes("finding.triage")} == {first.id, third.id}
    # the retry asks only for the second finding, and the service is down: the third answer stays current
    down = Gateway(answer=failing(ModelUnavailable("the service is down")))
    run_thinkers(shop_config, board, [Findings(count=3), TriageFinding()], down)
    assert down.count("triage.finding") == 1
    assert {n.payload["finding"] for n in board.notes("finding.triage")} == {first.id, third.id}
    assert run_record(board, "triage.finding", head)["status"] == "partial"
