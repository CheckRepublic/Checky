from __future__ import annotations

import json

from checky.board.model import content_hash, subject
from checky.llm.gateway import ModelUnavailable
from checky.thinkers.adr_retro import AdrRetro

from . import model_stubs
from .model_stubs import Changes, Drift, Gateway, run_record, run_thinkers, sources_of


def drafts_by_window(board):
    return {n.payload["date"]: n for n in board.notes("adr")}


def pack_of(text):
    return json.loads(text.split("\n\nYour previous answer was refused")[0])["pack"]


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
    assert "reasoned guess" in call["system"]
    # a source can only be a note of this pack, and there is at least one
    sources = call["schema"]["properties"]["sources"]
    assert sources["items"] == {"type": "string", "enum": [e["id"] for e in pack]} and sources["minItems"] == 1
    assert json.loads(call["text"])["pull_requests"] == ["#10"] and json.loads(call["text"])["issues"] == ["#100"]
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
    assert gateway.count("adr.retro") == 3  # the first window is asked once more with the reason
    assert "cites #999" in gateway.calls[1]["text"] and "Your previous answer was refused" in gateway.calls[1]["text"]
    drafts = drafts_by_window(board)
    assert list(drafts) == ["2026-09-30"] and "#20" in drafts["2026-09-30"].payload["context"]
    reasons = [r["reason"] for r in run_record(board, "adr.retro", "repo")["rejected"]
               if r["what"] == "note"]
    assert reasons == ["refused after one more request: cites #999, which is no pull request or issue of the evidence pack"]


def test_an_issue_is_no_pull_request(shop_config, board):
    def answer(purpose, text, data):
        if pack_of(text)[0]["payload"]["window_to"] == "2025-06-30":  # pr:10 links issue 100
            return {**data, "decision": "The changes suggest that the team decided this in PR #100."}
        return {**data, "decision": "The changes suggest that the team decided this in PR #20."}

    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], Gateway(answer=answer))
    drafts = drafts_by_window(board)
    reasons = [r["reason"] for r in run_record(board, "adr.retro", "repo")["rejected"] if r["what"] == "note"]
    assert list(drafts) == ["2026-09-30"] and reasons == [
        "refused after one more request: cites pull request #100, which is not a pull request of the evidence pack"]


def test_gate_checks_the_title_and_the_thinker_checks_the_sources(shop_config, board):
    def answer(purpose, text, data):
        if pack_of(text)[0]["payload"]["window_to"] == "2025-06-30":
            return {**data, "title": "Follow #999"}
        return {**data, "sources": [*data["sources"], "n_0000000000000000"]}

    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], Gateway(answer=answer))
    assert board.notes("adr") == []
    reasons = [r["reason"] for r in run_record(board, "adr.retro", "repo")["rejected"]
               if r["what"] == "note"]
    assert sorted(reasons) == ["refused after one more request: cited note n_0000000000000000 is not in the evidence pack",
                               "refused after one more request: cites #999, which is no pull request or issue of the "
                               "evidence pack"]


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


def test_retro_retries_when_a_line_is_outside_the_pack(shop_config, board):
    shop_config.limits["adr_max_changepoints"] = 1
    bad = "The entry moved from src/billing/InvoiceAdapter.java:100."

    def answer(purpose, text, data):
        return data if "Your previous answer was refused" in text else {**data, "context": bad}

    gateway = Gateway(answer=answer)
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 2
    assert "cites src/billing/InvoiceAdapter.java:100" in gateway.calls[1]["text"]
    (draft,) = board.notes("adr")
    assert draft.payload["context"] != bad


def test_retro_keeps_a_lower_scoring_draft_when_the_first_call_stops(shop_config, board, monkeypatch):
    first, second = model_stubs.CHANGEPOINTS
    thinkers = [Drift(changepoints=True), Changes(), AdrRetro()]
    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", [second])
    run_thinkers(shop_config, board, thinkers)
    (draft,) = board.notes("adr")

    def unavailable(purpose, text, data):
        assert pack_of(text)[0]["payload"]["window_to"] == first["window_to"]
        raise ModelUnavailable("service stopped")

    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", [first, second])
    gateway = Gateway(answer=unavailable)
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(extra=True), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 1
    assert run_record(board, "adr.retro", "repo")["status"] == "partial"
    assert [note.id for note in board.notes("adr")] == [draft.id]
    assert {r.dst for r in board.outgoing(draft.id, "evidence")} == set(draft.payload["sources"])
