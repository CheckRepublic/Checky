from __future__ import annotations

import json

import pytest

from checky.export import top_findings
from checky.llm.gateway import ModelRefused
from checky.thinkers.judge_finding import SCHEMA, JudgeFinding
from checky.thinkers.triage_finding import TriageFinding

from .model_stubs import Changes, Drift, Findings, Gateway, frame_key, run_record, run_thinkers, sources_of


def judgments_by_rank(board, frame):
    """rank -> judgment, through the candidate the judgment names."""
    rank = {n.payload["finding"]: n.payload["rank"] for n in board.notes("finding.ranked", frames=[frame])}
    return {rank[n.payload["finding"]]: n for n in board.notes("judgment", frames=[frame])}


def pack_of(call):
    return json.loads(call["text"])["pack"]


def test_judge_writes_a_judgment_for_the_top_findings_of_head(shop_config, board):
    gateway = Gateway()  # the fixture sets judge_top_n to 5
    runner = run_thinkers(shop_config, board, [Findings(count=7), JudgeFinding()], gateway)
    head = frame_key(runner, "head")
    order_before = top_findings(board, head)

    assert gateway.count("judge.finding") == 5
    assert {n.frame for n in board.notes("judgment")} == {head}
    judgments = judgments_by_rank(board, head)
    assert sorted(judgments) == [1, 2, 3, 4, 5]
    first = judgments[1]
    candidate = board.get(first.payload["finding"])
    ranked = next(n for n in board.notes("finding.ranked", frames=[head]) if n.payload["rank"] == 1)
    span = board.get(next(r.dst for r in board.outgoing(candidate.id, "evidence") if not r.selector))
    assert first.level == 3 and first.subject == candidate.subject
    assert first.payload["verdict"] == "confirmed" and first.payload["confidence"] == "medium"
    assert first.payload["claim"] == "Module cycle between billing and orders."
    assert first.payload["evidence"] == [
        {"note": span.id, "quote": "import com.example.shop.orders.service.OrderService;"}]
    assert first.payload["model"] == "fake-claude"
    assert sources_of(board, first) == {ranked.id, candidate.id, span.id}
    assert {r.dst for r in board.outgoing(first.id, "evidence")} == {span.id}
    assert top_findings(board, head) == order_before
    assert run_record(board, "judge.finding", head)["rejected"] == []


def test_judge_sends_an_evidence_pack_and_never_a_whole_file(shop_config, board):
    # drift verdicts come from a thinker of build stage 3; without it this test has nothing to send
    ClassifyDrift = pytest.importorskip("checky.thinkers.classify_drift").ClassifyDrift  # noqa: N806
    gateway = Gateway()
    thinkers = [Findings(count=3), Drift(), Changes(), TriageFinding(), ClassifyDrift(), JudgeFinding()]
    run_thinkers(shop_config, board, thinkers, gateway)
    calls = [c for c in gateway.calls if c["purpose"] == "judge.finding"]
    assert len(calls) == 3 and calls[0]["schema"] == SCHEMA and "word for word" in calls[0]["system"]

    cycle, hub = pack_of(calls[0]), pack_of(calls[1])
    assert all(set(entry) == {"id", "kind", "summary", "payload"} for entry in cycle + hub)
    kinds = [entry["kind"] for entry in cycle]
    assert kinds[:3] == ["finding.ranked", "finding.candidate", "code.span"]
    # the graph note goes in with id, summary and selectors only
    graph = next(e for e in cycle if e["kind"] == "code.dependency_graph")
    assert graph["payload"] == {"selectors": ["billing->orders", "orders->billing"]}
    assert "SECRET_ATTACHMENT" not in calls[0]["text"]
    assert "finding.triage" in kinds
    # three drift items are about billing or orders, so their verdicts are in the pack of the cycle
    verdicts = [e for e in cycle if e["kind"] == "drift.verdict"]
    assert len(verdicts) == 3 and all(board.get(v["id"]).thinker == "classify.drift" for v in verdicts)
    # the hub in orders has a span of 100 lines: 60 are sent
    span = next(e for e in hub if e["kind"] == "code.span")
    assert len(span["payload"]["text"].splitlines()) == 60 and span["payload"]["cut_after_lines"] == 60
    assert len(board.get(span["id"]).payload["text"].splitlines()) == 100


def bad_answers(purpose, text, data):
    """Rank 2 gets a quote that is not in the code, rank 3 names a class that is not in the pack."""
    if purpose != "judge.finding":
        return data
    rank = pack_of({"text": text})[0]["payload"]["rank"]
    if rank == 2:
        data["evidence"][0]["quote"] = "this line is not in the code"
    if rank == 3:
        data["claim"] = "The class `InvoiceMailer` causes the problem."
    return data


def test_gate_refuses_a_wrong_quote_and_an_unknown_name_and_passes_the_rest(shop_config, board):
    gateway = Gateway(answer=bad_answers)
    runner = run_thinkers(shop_config, board, [Findings(count=5), JudgeFinding()], gateway)
    head = frame_key(runner, "head")
    assert gateway.count("judge.finding") == 5
    assert sorted(judgments_by_rank(board, head)) == [1, 4, 5]
    reasons = [r["reason"] for r in run_record(board, "judge.finding", head)["rejected"] if r["what"] == "note"]
    assert len(reasons) == 2
    assert any("word for word" in r for r in reasons) and any("`InvoiceMailer`" in r for r in reasons)
    assert len(board.notes("finding.ranked", frames=[head])) == 5  # the findings stay, with their facts

    # the next run asks again only for the two refused findings
    run_thinkers(shop_config, board, [Findings(count=6), JudgeFinding()], gateway)
    assert gateway.count("judge.finding") == 7
    assert sorted(judgments_by_rank(board, head)) == [1, 4, 5]


def test_judge_refuses_an_unknown_verdict_itself_and_survives_an_unusable_answer(shop_config, board):
    def answer(purpose, text, data):
        rank = pack_of({"text": text})[0]["payload"]["rank"]
        if rank == 2:
            raise ModelRefused("the model declined")
        if rank == 3:
            return {**data, "evidence": []}
        return {**data, "verdict": "maybe"} if rank == 1 else data

    runner = run_thinkers(shop_config, board, [Findings(count=4), JudgeFinding()], Gateway(answer=answer))
    head = frame_key(runner, "head")
    assert sorted(judgments_by_rank(board, head)) == [4]
    reasons = [r["reason"] for r in run_record(board, "judge.finding", head)["rejected"]]
    assert reasons == ["the answer has an unknown verdict or confidence", "the model declined",
                       "the answer cites no evidence"]


def test_judge_keeps_a_judgment_while_its_pack_is_the_same(shop_config, board):
    gateway = Gateway()
    runner = run_thinkers(shop_config, board, [Findings(count=3), JudgeFinding()], gateway)
    head = frame_key(runner, "head")
    assert gateway.count("judge.finding") == 3
    first = judgments_by_rank(board, head)

    # a new finding below the others: three judgments are kept, one is new
    run_thinkers(shop_config, board, [Findings(count=4), JudgeFinding()], gateway)
    assert gateway.count("judge.finding") == 4
    second = judgments_by_rank(board, head)
    assert [second[r].id for r in (1, 2, 3)] == [first[r].id for r in (1, 2, 3)] and 4 in second

    # the code behind finding 1 changes: only this finding is judged again
    run_thinkers(shop_config, board, [Findings(count=4, revision=1), JudgeFinding()], gateway)
    assert gateway.count("judge.finding") == 5
    third = judgments_by_rank(board, head)
    assert third[1].id != second[1].id and [third[r].id for r in (2, 3, 4)] == [second[r].id for r in (2, 3, 4)]


def test_judge_stops_at_the_token_budget_and_keeps_its_judgments(shop_config, board, monkeypatch):
    monkeypatch.setattr(JudgeFinding, "budget_tokens", 2500)
    gateway = Gateway(tokens=1000)
    runner = run_thinkers(shop_config, board, [Findings(count=5), JudgeFinding()], gateway)
    head = frame_key(runner, "head")
    assert gateway.count("judge.finding") == 3
    assert sorted(judgments_by_rank(board, head)) == [1, 2, 3]
    record = run_record(board, "judge.finding", head)
    assert record["status"] == "done" and "stopped early" in record["error"]
