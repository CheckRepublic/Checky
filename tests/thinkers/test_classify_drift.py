from __future__ import annotations

import json

from checky.thinkers.classify_drift import ClassifyDrift, names_module

from .model_stubs import (
    ADR_API,
    ADR_BILLING,
    ADR_DRAFT,
    Changes,
    Decisions,
    Drift,
    Gateway,
    frame_key,
    run_record,
    run_thinkers,
    sources_of,
)


def verdicts_by_title(board):
    return {board.get(n.payload["drift_item"]).payload["title"]: n for n in board.notes("drift.verdict")}


def change_ids(board, ids):
    return [n.payload["change_id"] for i in ids if (n := board.get(i)).kind == "change"]


def test_without_changes_and_decisions_the_verdict_is_goal_unknown_and_no_model_runs(shop_config, board):
    gateway = Gateway()
    runner = run_thinkers(shop_config, board, [Drift(), ClassifyDrift()], gateway)
    assert gateway.calls == []
    verdicts = board.notes("drift.verdict")
    assert len(verdicts) == 4 and {n.frame for n in verdicts} == {frame_key(runner, "t0..head")}
    for note in verdicts:
        item = board.get(note.payload["drift_item"])
        assert note.payload["verdict"] == "goal_unknown" and note.payload["basis"] == []
        assert note.payload["confidence"] is None and note.payload["model"] == ""
        assert note.level == 3 and note.subject == item.subject and sources_of(board, note) == {item.id}


class OtherModels(Gateway):
    def identity(self):
        return "live:claude-haiku-5-5:low:jev-1.14"


def test_other_models_ask_again_but_a_verdict_without_a_model_stays_the_same_note(shop_config, board):
    gateway, other = Gateway(), OtherModels()
    # no change and no decision: the verdicts are written without a model, so other models change nothing
    run_thinkers(shop_config, board, [Drift(), ClassifyDrift()], gateway)
    without_model = {n.id for n in board.notes("drift.verdict")}
    run_thinkers(shop_config, board, [Drift(), ClassifyDrift()], other)
    assert other.calls == [] and {n.id for n in board.notes("drift.verdict")} == without_model

    # with changes every item is asked. Other models are asked again, and their verdicts are other notes
    thinkers = [Drift(), Changes(), ClassifyDrift()]
    run_thinkers(shop_config, board, thinkers, gateway)
    first = {n.id for n in board.notes("drift.verdict")}
    assert gateway.count("classify.drift") == 4
    run_thinkers(shop_config, board, thinkers, other)
    assert other.count("classify.drift") == 4 and not first & {n.id for n in board.notes("drift.verdict")}
    assert run_record(board, "classify.drift", board.notes("drift.verdict")[0].frame)["rejected"] == []


def test_classify_asks_with_the_changes_and_decisions_of_the_modules(shop_config, board):
    shop_config.limits["classify_top_n"] = 3
    gateway = Gateway()
    run_thinkers(shop_config, board, [Drift(), Changes(), Decisions(ADR_API, ADR_BILLING), ClassifyDrift()], gateway)
    assert gateway.count("classify.drift") == 3  # the three largest items
    verdicts = verdicts_by_title(board)
    assert "Fan-out of inventory fell from 2 to 1" not in verdicts

    usage = verdicts["New usage: billing uses orders"]
    # the change the item names comes first, then the one in the window that touches orders.
    # pr:5 was merged before the first snapshot, pr:20 touches other modules.
    assert change_ids(board, usage.payload["basis"]) == ["pr:10", "commit:0a1b2c3d4e5f"]
    decisions = [board.get(i) for i in usage.payload["basis"] if board.get(i).kind == "adr"]
    assert [d.payload["adr_id"] for d in decisions] == ["0002"]  # 0001 names neither billing nor orders
    assert usage.payload["verdict"] == "intended" and usage.payload["confidence"] == 0.7
    assert usage.payload["model"] == "fake-jev" and usage.confidence == 0.7
    assert sources_of(board, usage) == {usage.payload["drift_item"], *usage.payload["basis"]}

    cycle = verdicts["New module cycle between billing and orders"]
    assert cycle.payload["verdict"] == "against_goal" and cycle.payload["against_derived_adr"] is False
    assert "against a stated goal" in cycle.summary

    call = next(c for c in gateway.calls if "billing uses orders" in c["text"])
    state = json.loads(call["text"])
    assert state["drift"]["type"] == "new_usage"
    assert state["changes"][0]["intent"].startswith("Let billing read open orders")
    assert state["decisions"][0]["decision"].startswith("The module billing may read orders")
    assert set(call["questions"]["verdict"]["criteria"]) == {"intended", "incidental", "against_goal", "goal_unknown"}


def test_drift_against_a_draft_decision_is_marked(shop_config, board):
    run_thinkers(shop_config, board, [Drift(), Decisions(ADR_DRAFT), ClassifyDrift()])
    cycle = verdicts_by_title(board)["New module cycle between billing and orders"]
    assert cycle.payload["verdict"] == "against_goal" and cycle.payload["against_derived_adr"] is True
    # an item no decision names stays without a model call
    assert verdicts_by_title(board)["Fan-out of inventory fell from 2 to 1"].payload["verdict"] == "goal_unknown"


def test_classify_keeps_a_verdict_while_item_and_basis_are_the_same(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, [Drift(), Changes(), ClassifyDrift()], gateway)
    asked = gateway.count("classify.drift")
    first = {title: n.id for title, n in verdicts_by_title(board).items()}
    assert asked == 4 and len(first) == 4  # every item has a change in its modules
    # a new change in another module: the thinker runs again and asks nothing
    run_thinkers(shop_config, board, [Drift(), Changes(extra=True), ClassifyDrift()], gateway)
    assert gateway.count("classify.drift") == asked
    assert {title: n.id for title, n in verdicts_by_title(board).items()} == first
    # a decision about billing and orders is new context for three items
    run_thinkers(shop_config, board, [Drift(), Changes(extra=True), Decisions(ADR_BILLING), ClassifyDrift()], gateway)
    assert gateway.count("classify.drift") == asked + 3


def test_classify_refuses_an_answer_that_is_no_option(shop_config, board):
    def answer(purpose, text, data):
        return {"verdict": {"choice": "nice", "confidence": 0.9}} if "notifications uses billing" in text else data

    runner = run_thinkers(shop_config, board, [Drift(), Changes(), ClassifyDrift()], Gateway(answer=answer))
    assert "New usage: notifications uses billing" not in verdicts_by_title(board)
    assert len(board.notes("drift.verdict")) == 3
    rejected = run_record(board, "classify.drift", frame_key(runner, "t0..head"))["rejected"]
    assert len(rejected) == 1 and "not one of the options" in rejected[0]["reason"]


def test_names_module_matches_whole_words_only():
    assert names_module("Billing reads orders through the api.", ["billing"])
    assert not names_module("The rebilling job is slow.", ["billing"])
    assert not names_module("client-orders shows a list.", ["orders"])
