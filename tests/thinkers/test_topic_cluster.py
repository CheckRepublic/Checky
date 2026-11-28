from __future__ import annotations

import json

from checky.thinkers.topic_cluster import SCHEMA, TopicCluster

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
    assert call["schema"] == SCHEMA and "At most 6 topics" in call["system"]
    assert {e["id"] for e in sent} == {n.id for n in judgments} | {decision.id}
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
    assert sorted(reasons) == ["member n_0000000000000000 is not in the pack",
                               "names `InvoiceMailer`, which is not in the evidence pack", "unknown dimension"]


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
