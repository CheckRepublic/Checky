from __future__ import annotations

import json

from checky.board.model import content_hash, subject
from checky.thinkers.adr_retro import SCHEMA, AdrRetro

from .model_stubs import Changes, Drift, Gateway, run_record, run_thinkers, sources_of


def drafts_by_window(board):
    return {n.payload["date"]: n for n in board.notes("adr")}


def pack_of(text):
    return json.loads(text)["pack"]


def test_retro_writes_a_draft_for_the_changepoint_with_the_highest_score(shop_config, board):
    shop_config.limits["adr_max_changepoints"] = 1
    gateway = Gateway()
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 1
    (draft,) = board.notes("adr")
    changepoint = max(board.notes("drift.changepoint"), key=lambda n: n.payload["score"])
    p = draft.payload
    assert p["adr_id"] == "derived-" + content_hash(changepoint.id, 8)
    assert (p["origin"], p["adr_status"], p["date"], p["model"]) == ("derived", "proposed", "2025-06-30", "fake-claude")
    assert draft.level == 3 and draft.status == "proposed" and draft.valid_from == "2025-06-30"
    assert draft.frame == "repo"  # changepoints come from the repo frame, so the drafts sit there too
    assert draft.subject == [subject("adr", p["adr_id"]), subject("module", "billing"), subject("module", "orders")]
    assert p["decision"].startswith("The changes suggest that the team decided")

    call = gateway.calls[0]
    pack = pack_of(call["text"])
    assert call["schema"] == SCHEMA and "reasoned guess" in call["system"]
    assert [e["kind"] for e in pack] == ["drift.changepoint", "drift.item", "drift.item", "change", "change"]
    # the change with a pull request and an intent comes first. pr:5 is outside the window, pr:20 in other modules
    assert [e["payload"]["change_id"] for e in pack if e["kind"] == "change"] == ["pr:10", "commit:0a1b2c3d4e5f"]
    assert sources_of(board, draft) == {e["id"] for e in pack}
    assert set(p["sources"]) <= {e["id"] for e in pack} and changepoint.id in p["sources"]
    assert {r.dst for r in board.outgoing(draft.id, "evidence")} == set(p["sources"])


def bad_answers(purpose, text, data):
    """The first window cites a pull request that is not in the pack. The second cites one that is."""
    window = pack_of(text)[0]["payload"]["window_to"]
    if window == "2025-06-30":
        data["decision"] = "The changes suggest that the team decided this in #999."
    else:
        data["context"] = "The pull request #20 says that the notifier asks billing for the invoice state."
    return data


def test_gate_refuses_a_draft_with_a_pull_request_that_is_not_in_the_pack(shop_config, board):
    gateway = Gateway(answer=bad_answers)
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 2
    drafts = drafts_by_window(board)
    assert list(drafts) == ["2026-09-30"] and "#20" in drafts["2026-09-30"].payload["context"]
    reasons = [r["reason"] for r in run_record(board, "adr.retro", "repo")["rejected"]
               if r["what"] == "note"]
    assert reasons == ["cites pull request #999, which is not in the evidence pack"]


def test_gate_checks_the_title_and_the_thinker_checks_the_sources(shop_config, board):
    def answer(purpose, text, data):
        if pack_of(text)[0]["payload"]["window_to"] == "2025-06-30":
            return {**data, "title": "Follow #999"}
        return {**data, "sources": [*data["sources"], "n_0000000000000000"]}

    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], Gateway(answer=answer))
    assert board.notes("adr") == []
    reasons = [r["reason"] for r in run_record(board, "adr.retro", "repo")["rejected"]
               if r["what"] == "note"]
    assert sorted(reasons) == ["cites n_0000000000000000, which is not in the evidence pack",
                               "cites pull request #999, which is not in the evidence pack"]


def test_retro_keeps_a_draft_while_its_pack_is_the_same(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 2
    first = {n.id for n in board.notes("adr")}
    assert len(first) == 2
    # a change outside every window: the thinker runs again and asks nothing
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(extra=True), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 2 and {n.id for n in board.notes("adr")} == first


def test_retro_stops_at_the_token_budget_and_keeps_the_first_draft(shop_config, board, monkeypatch):
    monkeypatch.setattr(AdrRetro, "budget_tokens", 500)
    gateway = Gateway(tokens=1000)
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 1 and list(drafts_by_window(board)) == ["2025-06-30"]
    assert "stopped early" in run_record(board, "adr.retro", "repo")["error"]
