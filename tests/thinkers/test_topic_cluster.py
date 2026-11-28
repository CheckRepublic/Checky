from __future__ import annotations

import json

from checky.thinkers.topic_cluster import TopicCluster

from .model_stubs import (
    ADR_BILLING,
    Decisions,
    Gateway,
    Judgments,
    frame_key,
    run_record,
    run_thinkers,
    sources_of,
)


def topics_by_title(board):
    return {n.payload["title"]: n for n in board.notes("topic")}


def test_cluster_writes_topics_for_the_judgments_and_decisions_of_head(shop_config, board):
    gateway = Gateway()
    runner = run_thinkers(shop_config, board, [Judgments(count=4), Decisions(ADR_BILLING), TopicCluster()], gateway)
    head = frame_key(runner, "head")
    assert gateway.count("topic.cluster") == 1  # one call, and none for t0
    call = gateway.calls[0]
    sent = json.loads(call["text"])["notes"]
    judgments = board.notes("judgment", frames=[head])
    decision = board.notes("adr")[0]
    assert "At most 6 topics" in call["system"]
    assert {e["id"] for e in sent} == {n.id for n in judgments} | {decision.id}
    members = call["schema"]["properties"]["topics"]["items"]["properties"]["members"]
    assert members["items"] == {"type": "string", "enum": [e["id"] for e in sent]} and members["minItems"] == 1
    assert set(sent[0]) == {"id", "kind", "verdict", "claim", "modules"}
    assert set(sent[-1]) == {"id", "kind", "title", "decision", "origin", "modules"}

    topics = topics_by_title(board)
    assert set(topics) == {"Findings in billing", "Findings in orders", "Architecture decisions"}
    for note in topics.values():
        assert note.level == 4 and note.frame == head and note.payload["model"] == "fake-claude"
        assert sources_of(board, note) == set(note.payload["members"])
        assert {r.dst for r in board.outgoing(note.id, "relates_to")} == set(note.payload["members"])
    billing = topics["Findings in billing"]
    assert billing.payload["dimension"] == "architecture" and len(billing.payload["members"]) == 2
    assert billing.subject == [{"type": "module", "ref": "billing"}]
    assert topics["Architecture decisions"].payload["members"] == [decision.id]
    assert topics["Architecture decisions"].payload["dimension"] == "decisions"
    assert run_record(board, "topic.cluster", head)["rejected"] == []


def test_cluster_writes_topics_without_any_decision(shop_config, board):
    gateway = Gateway()
    runner = run_thinkers(shop_config, board, [Judgments(count=4), TopicCluster()], gateway)
    sent = json.loads(gateway.calls[0]["text"])["notes"]
    assert gateway.count("topic.cluster") == 1 and {e["kind"] for e in sent} == {"judgment"}
    assert set(topics_by_title(board)) == {"Findings in billing", "Findings in orders"}
    assert run_record(board, "topic.cluster", frame_key(runner, "head"))["status"] == "done"


def test_cluster_writes_nothing_for_fewer_than_two_judgments(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, [Judgments(count=1), Decisions(ADR_BILLING), TopicCluster()], gateway)
    assert gateway.calls == [] and board.notes("topic") == []


def bad_answers(purpose, text, data):
    topics = data["topics"]
    topics[0]["members"].append("n_0000000000000000")  # not in the pack: the thinker refuses
    topics[1]["description"] = "The class `InvoiceMailer` is at the centre. It needs a new owner."  # the gate refuses
    topics.append({"title": "No dimension", "description": "One. Two.", "members": topics[2]["members"],
                   "dimension": "style"})
    return data


def test_a_topic_with_a_foreign_member_or_an_unknown_name_is_refused(shop_config, board):
    runner = run_thinkers(shop_config, board, [Judgments(count=4), Decisions(ADR_BILLING), TopicCluster()],
                          Gateway(answer=bad_answers))
    assert set(topics_by_title(board)) == {"Architecture decisions"}
    reasons = [r["reason"] for r in run_record(board, "topic.cluster", frame_key(runner, "head"))["rejected"]
               if r["what"] == "note"]
    assert sorted(reasons) == ["refused after one more request: member n_0000000000000000 is not in the evidence pack",
                               "refused after one more request: names `InvoiceMailer`, which is not in the evidence pack",
                               "refused after one more request: unknown dimension"]


def test_a_topic_with_an_invented_code_place_in_plain_prose_is_refused(shop_config, board):
    def answer(purpose, text, data):
        data["topics"][0]["description"] = "InvoiceMailer fails at src/ghost.py:99. Fix it first."
        data["topics"][1]["description"] = "The orders module calls send_invoice. It needs an owner."
        return data

    runner = run_thinkers(shop_config, board, [Judgments(count=4), Decisions(ADR_BILLING), TopicCluster()],
                          Gateway(answer=answer))
    assert set(topics_by_title(board)) == {"Architecture decisions"}
    reasons = sorted(r["reason"] for r in run_record(board, "topic.cluster", frame_key(runner, "head"))["rejected"])
    assert reasons == [
        "refused after one more request: cites src/ghost.py:99, and no note of the evidence pack shows that line",
        "refused after one more request: names send_invoice, which is not in the evidence pack"]


def test_an_earlier_snapshot_leaves_out_later_decisions(shop_config, board):
    later = {**ADR_BILLING, "adr_id": "0099", "date": "2099-01-01"}
    shop_config.limits["model_snapshots"] = ["t0", "head"]
    gateway = Gateway()
    runner = run_thinkers(shop_config, board, [Judgments(count=4), Decisions(ADR_BILLING, later), TopicCluster()], gateway)
    sent = {c["text"]: json.loads(c["text"])["notes"] for c in gateway.calls}
    by_frame = {}
    for note in board.notes("topic"):
        by_frame.setdefault(note.frame, set()).update(note.payload["members"])
    later_id = next(n.id for n in board.notes("adr") if n.payload["adr_id"] == "0099")
    assert len(sent) == 2
    assert later_id in by_frame[frame_key(runner, "head")] and later_id not in by_frame[frame_key(runner, "t0")]


def test_a_decision_later_on_the_day_of_the_snapshot_is_later():
    from checky.thinkers.topic_cluster import _later

    snapshot = "2026-06-28T19:18:44Z"
    assert _later("2026-06-28T19:21:06Z", snapshot) and not _later("2026-06-28T19:18:44Z", snapshot)
    assert not _later("2026-06-28T21:00:00+02:00", snapshot)  # 19:00 UTC
    # a date without a time counts by the day
    assert not _later("2026-06-28", snapshot) and _later("2026-06-29", snapshot)


def test_the_prompt_keeps_separate_things_apart():
    from checky.thinkers.topic_cluster import SYSTEM

    assert "Two cycles are two cycles" in SYSTEM and "draft decision" in SYSTEM


def test_cluster_takes_at_most_six_topics(shop_config, board):
    def answer(purpose, text, data):
        member = json.loads(text)["notes"][0]["id"]
        return {"topics": [{"title": f"Topic {i}", "description": "One. Two.", "members": [member],
                            "dimension": "testing"} for i in range(8)]}

    run_thinkers(shop_config, board, [Judgments(count=2), Decisions(ADR_BILLING), TopicCluster()],
                 Gateway(answer=answer))
    assert sorted(topics_by_title(board)) == [f"Topic {i}" for i in range(6)]


def test_cluster_keeps_its_topics_while_the_pack_is_the_same(shop_config, board):
    gateway = Gateway()
    thinkers = [Judgments(count=4), Decisions(ADR_BILLING), TopicCluster()]
    runner = run_thinkers(shop_config, board, thinkers, gateway)
    head, t0 = frame_key(runner, "head"), frame_key(runner, "t0")
    first = {n.id for n in board.notes("topic")}
    assert gateway.count("topic.cluster") == 1 and len(first) == 3
    # the limit now names both snapshots: head runs again and keeps its topics, t0 is new
    shop_config.limits["model_snapshots"] = ["t0", "head"]
    run_thinkers(shop_config, board, thinkers, gateway)
    assert gateway.count("topic.cluster") == 2
    assert {n.id for n in board.notes("topic", frames=[head])} == first
    assert len(board.notes("topic", frames=[t0])) == 3
    # a new judgment changes the pack: both snapshots are asked again
    run_thinkers(shop_config, board, [Judgments(count=5), Decisions(ADR_BILLING), TopicCluster()], gateway)
    assert gateway.count("topic.cluster") == 4
