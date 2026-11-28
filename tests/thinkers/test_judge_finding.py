from __future__ import annotations

import json

from checky.board.gate import note_text
from checky.llm.gateway import ModelRefused
from checky.thinkers.judge_finding import JudgeFinding, answer_schema
from checky.thinkers.model_support import quotable
from checky.thinkers.triage_finding import TriageFinding

from .model_stubs import Changes, Drift, Findings, Gateway, frame_key, run_record, run_thinkers, sources_of


def ranking(board, frame):
    """Id, rank and score of every ranked finding of a snapshot, in the order of the ranking."""
    ranked = sorted(board.notes("finding.ranked", frames=[frame]), key=lambda n: n.payload["rank"])
    return [(n.id, n.payload["rank"], n.payload["score"]) for n in ranked]


def judgments_by_rank(board, frame):
    """rank -> judgment, through the candidate the judgment names."""
    rank = {n.payload["finding"]: n.payload["rank"] for n in board.notes("finding.ranked", frames=[frame])}
    return {rank[n.payload["finding"]]: n for n in board.notes("judgment", frames=[frame])}


def request_of(call):
    """The JSON object at the start of a request. A second request has the reason of the refusal after it."""
    return json.JSONDecoder().raw_decode(call["text"])[0]


def pack_of(call):
    return request_of(call)["pack"]


def rank_of(text):
    """The rank of the finding of a request, without a shift of the stub ranking. The pack holds no rank
    (docs/adr/0246): finding 1 of the stub is the module cycle, finding i a hub with 10 + i - 1 incoming."""
    candidate = pack_of({"text": text})[0]["payload"]
    return 1 if candidate["detector"] == "cycle.module" else candidate["measures"]["fan_in"] - 9


def judge_calls(gateway):
    return [c for c in gateway.calls if c["purpose"] == "judge.finding"]


def reasons_of(board, frame):
    return [r["reason"] for r in run_record(board, "judge.finding", frame)["rejected"]]


def test_judge_writes_a_judgment_for_the_top_findings_of_head(shop_config, board):
    # the ranking as it stands before the model thinker has run
    runner = run_thinkers(shop_config, board, [Findings(count=7)])
    head = frame_key(runner, "head")
    ranking_before = ranking(board, head)
    assert len(ranking_before) == 7 and not board.notes("judgment")

    gateway = Gateway()  # the fixture sets judge_top_n to 5
    run_thinkers(shop_config, board, [Findings(count=7), JudgeFinding()], gateway)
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
    assert sources_of(board, first) == {candidate.id, span.id}  # the rank chooses the finding, the model reads none
    assert ranked.payload["finding"] == candidate.id
    assert {r.dst for r in board.outgoing(first.id, "evidence")} == {span.id}
    assert ranking(board, head) == ranking_before  # the same notes, ranks and scores as before the model ran
    record = run_record(board, "judge.finding", head)
    assert record["rejected"] == [] and record["status"] == "done"


def pack_thinkers():
    """The thinkers behind a full evidence pack, and whether drift verdicts are among them.

    Drift verdicts come from a thinker of build stage 3. Without it the pack has no verdicts and
    everything else is checked all the same."""
    try:
        from checky.thinkers.classify_drift import ClassifyDrift
    except ImportError:
        return [Findings(count=3), TriageFinding(), JudgeFinding()], False
    return [Findings(count=3), Drift(), Changes(), TriageFinding(), ClassifyDrift(), JudgeFinding()], True


def test_judge_sends_an_evidence_pack_and_never_a_whole_file(shop_config, board):
    gateway = Gateway()
    thinkers, with_drift = pack_thinkers()
    run_thinkers(shop_config, board, thinkers, gateway)
    calls = judge_calls(gateway)
    assert len(calls) == 3 and "\"quotable\"" in calls[0]["system"] and "\"pointers\"" in calls[0]["system"]

    cycle, hub = pack_of(calls[0]), pack_of(calls[1])
    assert all(set(entry) - {"pointers"} == {"id", "kind", "quotable", "payload"} for entry in cycle + hub)
    kinds = [entry["kind"] for entry in cycle]
    assert kinds[:2] == ["finding.candidate", "code.span"] and "finding.ranked" not in kinds
    assert not any("Rank " in text for entry in cycle for text in entry["quotable"])
    # the answer can name only the finding of the call and the notes of its pack
    candidate = board.get(cycle[0]["id"])
    schema = calls[0]["schema"]
    assert schema == answer_schema(candidate, [board.get(e["id"]) for e in cycle])
    assert schema["properties"]["finding"]["enum"] == [request_of(calls[0])["finding"]] == [candidate.id]
    evidence = schema["properties"]["evidence"]
    assert evidence["minItems"] == 1 and evidence["items"]["properties"]["note"]["enum"] == [e["id"] for e in cycle]
    # the graph note: its summary can be quoted, its selectors are pointers and no text of the note
    graph = next(e for e in cycle if e["kind"] == "code.dependency_graph")
    assert graph["payload"] == {} and graph["quotable"] == [board.get(graph["id"]).summary]
    assert graph["pointers"] == {"selectors": ["billing->orders", "orders->billing"]}
    assert "billing->orders" not in note_text(board.get(graph["id"]))
    assert "SECRET_ATTACHMENT" not in calls[0]["text"]
    assert "finding.triage" in kinds
    # three drift items are about billing or orders, so their verdicts are in the pack of the cycle
    verdicts = [e for e in cycle if e["kind"] == "drift.verdict"]
    assert len(verdicts) == (3 if with_drift else 0)
    assert all(board.get(v["id"]).thinker == "classify.drift" for v in verdicts)
    # the hub in orders has a span of 100 lines: 60 are sent, once, as the text to quote from
    span = next(e for e in hub if e["kind"] == "code.span")
    assert len(span["quotable"][-1].splitlines()) == 60 and span["payload"]["cut_after_lines"] == 60
    assert "text" not in span["payload"] and calls[1]["text"].count("int value7 = 7;") == 1
    assert len(board.get(span["id"]).payload["text"].splitlines()) == 100


def test_every_line_the_model_may_quote_stands_in_the_text_the_gate_searches(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, pack_thinkers()[0], gateway)
    lines = 0
    for call in judge_calls(gateway):
        for entry in pack_of(call):
            searched = note_text(board.get(entry["id"]))
            for text in entry["quotable"]:
                for line in text.splitlines():
                    assert line in searched, (entry["kind"], line)
                    lines += 1
            # a pointer is shown apart, because it is no text of the note
            assert all(pointer not in searched for pointer in entry.get("pointers", {}).get("selectors", []))
    assert lines > 80
    # names and ids are not offered as quotes: they are named, not quoted
    graph = board.notes("code.dependency_graph")[0]
    assert quotable(graph, {"modules": ["billing"], "note": "two words"}) == [graph.summary, "two words"]


def test_a_quote_from_the_quotable_text_passes_and_a_quoted_pointer_is_refused(shop_config, board):
    def answer(purpose, text, data):
        pack = pack_of({"text": text})
        graph = next(e for e in pack if e["kind"] == "code.dependency_graph") if rank_of(text) == 1 else None
        if graph:  # rank 1 cites the graph note: first with a selector as the quote, then with its summary
            quote = graph["quotable"][0] if "previous answer was refused" in text else graph["pointers"]["selectors"][0]
            return {**data, "evidence": [{"note": graph["id"], "quote": quote}]}
        return {**data, "evidence": [{"note": pack[0]["id"], "quote": pack[0]["quotable"][0]}]}  # the candidate

    gateway = Gateway(answer=answer)
    runner = run_thinkers(shop_config, board, [Findings(count=3), JudgeFinding()], gateway)
    head = frame_key(runner, "head")
    calls = judge_calls(gateway)
    assert len(calls) == 4  # one more request for rank 1, with the exact reason
    assert ("Your previous answer was refused: the quote 'billing->orders' is not in note "
            f"{pack_of(calls[0])[2]['id']} word for word") in calls[1]["text"]
    assert "quotable" in calls[1]["text"].split("Your previous answer was refused")[1]
    judgments = judgments_by_rank(board, head)
    assert sorted(judgments) == [1, 2, 3] and reasons_of(board, head) == []
    graph = board.notes("code.dependency_graph", frames=[head])[0]
    assert judgments[1].payload["evidence"] == [{"note": graph.id, "quote": graph.summary}]
    assert run_record(board, "judge.finding", head)["status"] == "done"


def bad_answers(purpose, text, data):
    """Rank 2 gets a quote that is not in the code, rank 3 names a class that is not in the pack."""
    if purpose != "judge.finding":
        return data
    rank = rank_of(text)
    if rank == 2:
        data["evidence"][0]["quote"] = "this line is not in the code"
    if rank == 3:
        data["claim"] = "The class `InvoiceMailer` causes the problem."
    return data


def test_judge_asks_once_more_and_then_refuses_a_wrong_quote_and_an_unknown_name(shop_config, board):
    gateway = Gateway(answer=bad_answers)
    thinkers = [Findings(count=5), JudgeFinding()]
    runner = run_thinkers(shop_config, board, thinkers, gateway)
    head = frame_key(runner, "head")
    assert gateway.count("judge.finding") == 7  # five findings, and one more request for each of the two bad answers
    assert sorted(judgments_by_rank(board, head)) == [1, 4, 5]
    record = run_record(board, "judge.finding", head)
    assert [r["what"] for r in record["rejected"]] == ["answer", "answer"]  # refused before a note was built
    reasons = [r["reason"] for r in record["rejected"]]
    assert all(r.startswith("refused after one more request: ") for r in reasons)
    assert "word for word" in reasons[0] and "`InvoiceMailer`" in reasons[1]
    assert len(board.notes("finding.ranked", frames=[head])) == 5  # the findings stay, with their facts

    # two answers are missing, so the run is not finished: the next invocation asks again, only for these two
    assert record["status"] == "partial"
    run_thinkers(shop_config, board, thinkers, gateway)
    assert gateway.count("judge.finding") == 11
    assert sorted(judgments_by_rank(board, head)) == [1, 4, 5]


def test_a_second_answer_that_passes_the_checks_becomes_the_judgment(shop_config, board):
    def answer(purpose, text, data):
        return data if "previous answer was refused" in text else bad_answers(purpose, text, data)

    gateway = Gateway(answer=answer)
    runner = run_thinkers(shop_config, board, [Findings(count=5), JudgeFinding()], gateway)
    head = frame_key(runner, "head")
    assert gateway.count("judge.finding") == 7 and sorted(judgments_by_rank(board, head)) == [1, 2, 3, 4, 5]
    second = [c["text"] for c in judge_calls(gateway) if "previous answer was refused" in c["text"]]
    assert len(second) == 2 and "this line is not in the code" in second[0] and "names `InvoiceMailer`" in second[1]
    record = run_record(board, "judge.finding", head)
    assert record["rejected"] == [] and record["status"] == "done"


def test_judge_refuses_an_unknown_verdict_itself_and_survives_an_unusable_answer(shop_config, board):
    def answer(purpose, text, data):
        rank = rank_of(text)
        if rank == 2:
            raise ModelRefused("the model declined")
        if rank == 3:
            return {**data, "evidence": []}
        return {**data, "verdict": "maybe"} if rank == 1 else data

    runner = run_thinkers(shop_config, board, [Findings(count=4), JudgeFinding()], Gateway(answer=answer))
    head = frame_key(runner, "head")
    assert sorted(judgments_by_rank(board, head)) == [4]
    assert reasons_of(board, head) == [
        "refused after one more request: the answer has an unknown verdict or confidence", "the model declined",
        "refused after one more request: the answer cites no evidence"]


def test_an_answer_about_another_finding_is_refused(shop_config, board):
    first = {}

    def answer(purpose, text, data):
        first.setdefault("finding", data["finding"])
        return {**data, "finding": first["finding"]} if rank_of(text) == 2 else data  # rank 2 names the finding of rank 1

    gateway = Gateway(answer=answer)
    runner = run_thinkers(shop_config, board, [Findings(count=3), JudgeFinding()], gateway)
    head = frame_key(runner, "head")
    ranked = {n.payload["rank"]: n.payload["finding"] for n in board.notes("finding.ranked", frames=[head])}
    judged = [n.payload["finding"] for n in board.notes("judgment", frames=[head])]
    assert sorted(judged) == sorted([ranked[1], ranked[3]])  # no judgment under the finding of rank 2
    assert reasons_of(board, head) == [
        f"refused after one more request: the answer is about finding {ranked[1]!r}, "
        f"the request was about finding {ranked[2]!r}"]
    assert gateway.count("judge.finding") == 4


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


def test_a_changed_evidence_relation_is_a_new_input_for_its_finding_only(shop_config, board):
    gateway = Gateway()
    runner = run_thinkers(shop_config, board, [Findings(count=3), JudgeFinding()], gateway)
    head = frame_key(runner, "head")
    notes_before = {n.id for n in board.notes()}
    first = judgments_by_rank(board, head)
    runs_before = len([r for r in board.runs() if r["thinker"] == "judge.finding" and r["frame_key"] == head])

    # the candidate now points to another edge of the graph: a relation changed, and no note
    run_thinkers(shop_config, board, [Findings(count=3, selector="orders->shared"), JudgeFinding()], gateway)
    assert {n.id for n in board.notes()} - {n.id for n in board.notes("judgment")} == notes_before - {
        j.id for j in first.values()}
    runs = [r for r in board.runs() if r["thinker"] == "judge.finding" and r["frame_key"] == head]
    assert len(runs) == runs_before + 1  # the relations are part of the input set: the thinker ran again
    assert gateway.count("judge.finding") == 4  # and what is sent for finding 1 changed, so it was judged again
    graph = next(e for e in pack_of(judge_calls(gateway)[-1]) if e["kind"] == "code.dependency_graph")
    assert graph["pointers"] == {"selectors": ["billing->orders", "orders->billing", "orders->shared"]}
    second = judgments_by_rank(board, head)
    assert second[1].payload["input_key"] != first[1].payload["input_key"]
    assert [second[r].id for r in (2, 3)] == [first[r].id for r in (2, 3)]  # the others are kept


def test_judge_stops_at_the_token_budget_and_keeps_its_judgments(shop_config, board, monkeypatch):
    monkeypatch.setattr(JudgeFinding, "budget_tokens", 2500)
    gateway = Gateway(tokens=1000)
    thinkers = [Findings(count=5), JudgeFinding()]
    runner = run_thinkers(shop_config, board, thinkers, gateway)
    head = frame_key(runner, "head")
    assert gateway.count("judge.finding") == 3
    assert sorted(judgments_by_rank(board, head)) == [1, 2, 3]
    record = run_record(board, "judge.finding", head)
    assert record["status"] == "partial" and "stopped early" in record["error"]
    # the next invocation goes on where the budget stopped the run
    run_thinkers(shop_config, board, thinkers, gateway)
    assert gateway.count("judge.finding") == 5 and sorted(judgments_by_rank(board, head)) == [1, 2, 3, 4, 5]
    assert run_record(board, "judge.finding", head)["status"] == "done"


def test_a_retry_that_stops_early_keeps_the_judgments_it_did_not_reach(shop_config, board):
    from checky.llm.gateway import ModelUnavailable

    runner = run_thinkers(shop_config, board, [Findings(count=3)])
    head = frame_key(runner, "head")
    ranked = sorted(board.notes("finding.ranked", frames=[head]), key=lambda n: n.payload["rank"])
    second = ranked[1].payload["finding"]

    def failing(error):
        def answer(purpose, text, data):
            if json.loads(text)["finding"] == second:
                raise error
            return data
        return answer

    run_thinkers(shop_config, board, [Findings(count=3), JudgeFinding()], Gateway(answer=failing(ModelRefused("refused"))))
    assert sorted(judgments_by_rank(board, head)) == [1, 3]
    # the retry asks only for the second finding, and the service is down: the third judgment stays current
    down = Gateway(answer=failing(ModelUnavailable("the service is down")))
    run_thinkers(shop_config, board, [Findings(count=3), JudgeFinding()], down)
    assert down.count("judge.finding") == 1 and sorted(judgments_by_rank(board, head)) == [1, 3]
    assert run_record(board, "judge.finding", head)["status"] == "partial"


def test_a_finding_that_moves_to_another_rank_keeps_its_judgment(shop_config, board):
    """docs/adr/0246: the model reads no rank, so a new rank is no new input for the judgment."""
    gateway = Gateway()
    runner = run_thinkers(shop_config, board, [Findings(count=3), JudgeFinding()], gateway)
    head = frame_key(runner, "head")
    before = {n.payload["finding"]: n.id for n in board.notes("judgment", frames=[head])}
    ranked_before = {n.id for n in board.notes("finding.ranked", frames=[head])}
    run_thinkers(shop_config, board, [Findings(count=3, shift=1), JudgeFinding()], gateway)
    ranked_after = board.notes("finding.ranked", frames=[head])
    assert sorted(n.payload["rank"] for n in ranked_after) == [2, 3, 4] and not ranked_before & {n.id for n in ranked_after}
    assert gateway.count("judge.finding") == 3  # nothing asked again
    after = {n.payload["finding"]: n.id for n in board.notes("judgment", frames=[head])}
    assert after == before
    assert all(board.get(src).kind != "finding.ranked" for j in after.values() for src in sources_of(board, board.get(j)))
