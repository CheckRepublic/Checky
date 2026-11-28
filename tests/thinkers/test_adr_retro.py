from __future__ import annotations

import json
from contextlib import closing

from checky.board.model import subject
from checky.board.store import Board
from checky.llm.gateway import ModelUnavailable
from checky.thinkers.adr_retro import AdrRetro

from . import model_stubs
from .model_stubs import Changes, Drift, Gateway, Reviews, run_record, run_thinkers, sources_of

FIRST, SECOND = "derived-pr-10", "derived-pr-20"  # the drafts of the two windows, named after their first change


def drafts(board):
    return {n.payload["adr_id"]: n for n in board.notes("adr")}


def window(text):
    return pack_of(text)[0]["payload"]["window_to"]


def edit(data, **fields):
    """The fake answer with fields of its one decision replaced."""
    return {"decisions": [{**data["decisions"][0], **fields}]}


def ids_of(text, kind):
    return [e["id"] for e in pack_of(text) if e["kind"] == kind]


def rejections(board):
    return [r["reason"] for r in run_record(board, "adr.retro", "repo")["rejected"] if r["what"] == "note"]


def pack_of(text):
    return json.loads(text.split("\n\nYour previous answer was refused")[0])["pack"]


def test_retro_writes_a_draft_for_the_changepoint_with_the_highest_score(shop_config, board, monkeypatch):
    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", model_stubs.CHANGEPOINTS[:1])
    gateway = Gateway()
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 1
    (draft,) = board.notes("adr")
    changepoint = max(board.notes("drift.changepoint"), key=lambda n: n.payload["score"])
    p = draft.payload
    # the first change the draft cites gives it its id and its date, not the end of the window
    assert (p["adr_id"], p["change"], p["changepoint"]) == (FIRST, "pr:10", changepoint.id)
    assert (p["origin"], p["adr_status"], p["date"], p["model"]) == ("derived", "proposed", "2025-04-07T10:00:00Z",
                                                                     "fake-claude")
    assert draft.level == 3 and draft.status == "proposed" and draft.valid_from == "2025-04-07T10:00:00Z"
    assert (p["reason"], p["reason_sources"], draft.confidence) == ("", [], 0.6)  # two changes, no stated reason
    assert draft.frame == "repo"  # changepoints come from the repo frame, so the drafts sit there too
    assert draft.subject == [subject("adr", p["adr_id"]), subject("module", "billing"), subject("module", "orders")]
    assert p["decision"].startswith("The changes suggest that the team decided")

    call = gateway.calls[0]
    pack = pack_of(call["text"])
    assert "reasoned guess" in call["system"]
    # a source can only be a note of this pack, and there is at least one
    decisions = call["schema"]["properties"]["decisions"]
    assert (decisions["minItems"], decisions["maxItems"]) == (1, 3)
    sources = decisions["items"]["properties"]["sources"]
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
    if window(text) == "2025-06-30":
        return edit(data, decision="The changes suggest that the team decided this in #999.")
    return edit(data, context="The pull request #20 says that the notifier asks billing for the invoice state.")


def test_gate_refuses_a_draft_with_a_pull_request_that_is_not_in_the_pack(shop_config, board):
    gateway = Gateway(answer=bad_answers)
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 3  # the first window is asked once more with the reason
    assert "cites #999" in gateway.calls[1]["text"] and "Your previous answer was refused" in gateway.calls[1]["text"]
    found = drafts(board)
    assert list(found) == [SECOND] and "#20" in found[SECOND].payload["context"]
    assert rejections(board) == ["refused after one more request: cites #999, which is no pull request or issue of the evidence pack"]


def test_an_issue_is_no_pull_request(shop_config, board):
    def answer(purpose, text, data):
        if window(text) == "2025-06-30":  # pr:10 links issue 100
            return edit(data, decision="The changes suggest that the team decided this in PR #100.")
        return edit(data, decision="The changes suggest that the team decided this in PR #20.")

    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], Gateway(answer=answer))
    assert list(drafts(board)) == [SECOND] and rejections(board) == [
        "refused after one more request: cites pull request #100, which is not a pull request of the evidence pack"]


def test_gate_checks_the_title_and_the_thinker_checks_the_sources(shop_config, board):
    def answer(purpose, text, data):
        if window(text) == "2025-06-30":
            return edit(data, title="Follow #999")
        return edit(data, sources=[*data["decisions"][0]["sources"], "n_0000000000000000"])

    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], Gateway(answer=answer))
    assert board.notes("adr") == []
    assert sorted(rejections(board)) == ["refused after one more request: cited note n_0000000000000000 is not in the evidence pack",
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


def test_retro_stops_at_the_token_budget_and_the_next_run_goes_on(shop_config, board, monkeypatch):
    shop_config.limits["adr_budget_tokens"] = 500
    gateway = Gateway(tokens=1000)
    thinkers = [Drift(changepoints=True), Changes(decision=True), AdrRetro()]
    run_thinkers(shop_config, board, thinkers, gateway)
    assert gateway.count("adr.retro") == 1 and list(drafts(board)) == [FIRST]
    record = run_record(board, "adr.retro", "repo")
    assert record["status"] == "partial" and "stopped early" in record["error"]
    # the same input again: one more occasion per run, and what is answered stays
    run_thinkers(shop_config, board, thinkers, gateway)
    assert gateway.count("adr.retro") == 2 and sorted(drafts(board)) == [FIRST, SECOND]
    # the environment variable is the budget of a first run over a long history
    monkeypatch.setenv("CHECKY_ADR_BUDGET_TOKENS", "100000")
    run_thinkers(shop_config, board, thinkers, gateway)
    assert gateway.count("adr.retro") == 3 and len(drafts(board)) == 3
    assert run_record(board, "adr.retro", "repo")["status"] == "done"
    assert [m.payload["decisions"] for m in board.notes("adr.occasion")] == [1, 1, 1]


def test_retro_retries_when_a_line_is_outside_the_pack(shop_config, board, monkeypatch):
    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", model_stubs.CHANGEPOINTS[:1])
    bad = "The entry moved from src/billing/InvoiceAdapter.java:100."

    def answer(purpose, text, data):
        return data if "Your previous answer was refused" in text else edit(data, context=bad)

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
        assert window(text) == first["window_to"]
        raise ModelUnavailable("service stopped")

    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", [first, second])
    gateway = Gateway(answer=unavailable)
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(extra=True), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 1
    assert run_record(board, "adr.retro", "repo")["status"] == "partial"
    assert [note.id for note in board.notes("adr")] == [draft.id]
    assert {r.dst for r in board.outgoing(draft.id, "evidence")} == set(draft.payload["sources"])


def test_a_window_with_two_unrelated_restructurings_gives_two_drafts(shop_config, board, monkeypatch):
    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", model_stubs.CHANGEPOINTS[:1])

    def answer(purpose, text, data):
        point, items, (pull, commit) = ids_of(text, "drift.changepoint"), ids_of(text, "drift.item"), ids_of(text, "change")
        one = data["decisions"][0]
        return {"decisions": [
            {**one, "title": "Billing reads orders", "sources": [*point, items[0], pull],
             "reason": "PR #10 says that invoices need the current order state.", "reason_sources": [pull]},
            {**one, "title": "Rework order pricing", "sources": [commit]}]}

    gateway = Gateway(answer=answer)
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 1  # still one call per window
    found = drafts(board)
    assert sorted(found) == ["derived-commit-0a1b2c3d4e5f", FIRST]
    billing, pricing = found[FIRST], found["derived-commit-0a1b2c3d4e5f"]
    assert (billing.payload["date"], pricing.payload["date"]) == ("2025-04-07T10:00:00Z", "2025-06-16T10:00:00Z")
    # the subject holds the modules of the window that the cited changes touch
    assert [s["ref"] for s in billing.subject[1:]] == ["billing"] and [s["ref"] for s in pricing.subject[1:]] == ["orders"]
    # a stated reason and a measured difference raise the confidence, a lone commit without a reason does not
    assert (billing.confidence, pricing.confidence) == (0.8, 0.4)
    assert set(billing.payload["reason_sources"]) <= {r.dst for r in board.outgoing(billing.id, "evidence")}


def test_two_decisions_from_the_same_change_and_a_reason_without_a_source_are_refused(shop_config, board):
    def answer(purpose, text, data):
        one = data["decisions"][0]
        if window(text) == "2025-06-30":
            return {"decisions": [one, {**one, "title": "The same again"}]}
        return edit(data, reason="The team wanted faster releases.")

    gateway = Gateway(answer=answer)
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 4  # both windows are asked once more
    assert list(drafts(board)) == [FIRST]  # the first of the two equal drafts stays
    assert len(rejections(board)) == 2 and "start from the same change" in rejections(board)[0]
    assert rejections(board)[1].endswith('a decision gives a reason and names no note in "reason_sources"')


def test_a_measured_difference_states_no_reason(shop_config, board, monkeypatch):
    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", model_stubs.CHANGEPOINTS[:1])

    def answer(purpose, text, data):
        return edit(data, reason="The cycle was not wanted.", reason_sources=ids_of(text, "drift.item")[:1])

    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], Gateway(answer=answer))
    assert board.notes("adr") == [] and "is no change, pull request or issue" in rejections(board)[0]


def test_a_change_that_reads_like_a_decision_gets_a_draft_without_a_changepoint(shop_config, board):
    def answer(purpose, text, data):
        (change,), (pull,) = ids_of(text, "change"), ids_of(text, "github.pull_request")
        return edit(data, sources=[change, pull], reason_sources=[pull],
                    reason="PR #30 says that direct calls between services made releases slow.",
                    alternatives="PR #30 names a shared database as the other option.")

    gateway = Gateway(answer=answer)
    run_thinkers(shop_config, board, [Changes(decision=True), AdrRetro()], gateway)  # no drift at all
    assert gateway.count("adr.retro") == 1
    call = gateway.calls[0]
    assert [e["kind"] for e in pack_of(call["text"])] == ["change", "github.pull_request"]
    assert "shared database" in pack_of(call["text"])[1]["payload"]["body"]  # the text behind the start of the intent
    decisions = call["schema"]["properties"]["decisions"]
    assert (decisions["minItems"], decisions["maxItems"]) == (0, 1)  # the model may say it is no decision
    (draft,) = board.notes("adr")
    p = draft.payload
    assert (p["adr_id"], p["date"], p["changepoint"], p["origin"]) == ("derived-pr-30", "2026-01-12T10:00:00Z", None,
                                                                      "derived")
    assert [s["ref"] for s in draft.subject[1:]] == ["billing", "inventory", "orders"] and draft.confidence == 0.7
    assert "shared database" in p["alternatives"]


def test_a_change_the_model_calls_no_decision_and_one_a_window_uses_give_no_draft(shop_config, board, monkeypatch):
    gateway = Gateway(answer=lambda purpose, text, data: {"decisions": []})
    run_thinkers(shop_config, board, [Changes(decision=True), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 1 and board.notes("adr") == [] and rejections(board) == []
    # the empty answer left a marker, so the change is not paid again when the thinker runs with other inputs
    (marker,) = board.notes("adr.occasion")
    assert (marker.payload["occasion"], marker.payload["changes"], marker.payload["decisions"]) == ("change", ["pr:30"], 0)
    run_thinkers(shop_config, board, [Changes(decision=True, extra=True), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 1 and [n.id for n in board.notes("adr.occasion")] == [marker.id]
    # the same change inside a window belongs to the changepoint: it is not asked about a second time
    inside = {**model_stubs.CHANGEPOINTS[1], "window_from": "2026-01-01", "modules": ["billing"]}
    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", [inside])
    gateway = Gateway()
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(decision=True), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 1 and "drift.changepoint" in [e["kind"] for e in pack_of(gateway.calls[0]["text"])]


def review_of(note, verdict, **more):
    """A line of the review log about a draft, as ``checky review`` writes it."""
    draft = {k: note.payload.get(k) for k in ("title", "context", "decision", "reason", "alternatives", "consequences",
                                               "date", "sources", "reason_sources", "model", "changepoint", "change")}
    draft |= {"modules": [s["ref"] for s in note.subject if s["type"] == "module"], "confidence": note.confidence}
    return {"adr_id": note.payload["adr_id"], "verdict": verdict, "reviewer": "Ada", "at": "2026-12-01T09:00:00Z",
            "comment": "", "draft": draft, "refs": {"prs": [10], "issues": [], "commits": []}, **more}


def test_a_confirmed_draft_is_frozen_and_no_model_is_asked_about_it_again(shop_config, board, monkeypatch):
    gateway = Gateway()
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    before = drafts(board)
    said = review_of(before[FIRST], "corrected", reason="Invoices were wrong after a price change.",
                     comment="I was in that meeting.")
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), Reviews(said), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 2  # the two calls of the first run
    after = drafts(board)
    confirmed = after[FIRST]
    p = confirmed.payload
    assert (p["origin"], p["adr_status"], confirmed.status) == ("confirmed", "accepted", "active")
    assert confirmed.summary.startswith("Derived decision (confirmed by Ada)")
    # the text of the model stays, the words of the reviewer stand next to it
    assert p["decision"] == before[FIRST].payload["decision"] and p["reason"] == ""
    assert p["reviewer_reason"] == "Invoices were wrong after a price change."
    assert (p["review"]["verdict"], p["review"]["reviewer"], p["review"]["comment"]) == ("corrected", "Ada",
                                                                                      "I was in that meeting.")
    (review,) = board.notes("adr.review")
    assert review.id in p["sources"] and set(before[FIRST].payload["sources"]) <= set(p["sources"])
    assert {r.dst for r in board.outgoing(confirmed.id, "evidence")} == set(p["sources"])
    assert after[SECOND].id == before[SECOND].id  # the other draft is kept as it is

    # the window changes: the model is asked again, and its new draft with this id does not replace the frozen text
    first, second = model_stubs.CHANGEPOINTS
    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", [{**first, "score": 0.95}, second])
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), Reviews(said), AdrRetro()], gateway)
    assert gateway.count("adr.retro") == 3
    again = drafts(board)[FIRST]
    assert again.payload["origin"] == "confirmed" and again.payload["decision"] == p["decision"]
    assert again.payload["changepoint"] == p["changepoint"]  # as the reviewer saw it


def test_a_window_whose_changes_all_lead_reviewed_decisions_costs_no_call(shop_config, board, monkeypatch):
    # a window whose only change leads a rejected decision is not asked: an answer could add nothing
    first, second = model_stubs.CHANGEPOINTS
    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", [second])  # its window holds pr:20 alone
    gateway = Gateway()
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    (draft,) = board.notes("adr")
    assert draft.payload["adr_id"] == SECOND and gateway.count("adr.retro") == 1
    no = review_of(draft, "rejected")
    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", [{**second, "score": 0.7}])  # another pack, so no kept draft
    for extra in (False, True):
        run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(extra=extra), Reviews(no), AdrRetro()], gateway)
        assert gateway.count("adr.retro") == 1 and board.notes("adr") == []


def test_a_window_without_changes_gets_one_decision(shop_config, board, monkeypatch):
    monkeypatch.setattr(model_stubs, "CHANGES", [model_stubs.CHANGES[2]])  # only the change before every window
    monkeypatch.setattr(model_stubs, "CHANGEPOINTS", model_stubs.CHANGEPOINTS[:1])
    gateway = Gateway()
    run_thinkers(shop_config, board, [Drift(changepoints=True), Changes(), AdrRetro()], gateway)
    decisions = gateway.calls[0]["schema"]["properties"]["decisions"]
    assert (decisions["minItems"], decisions["maxItems"]) == (1, 1)
    (draft,) = board.notes("adr")
    assert draft.payload["change"] is None and draft.payload["date"] == "2025-06-30"  # the end of the window


def test_a_rejected_draft_is_not_written_and_a_withdrawn_verdict_brings_it_back(shop_config, board):
    gateway = Gateway()
    thinkers = [Drift(changepoints=True), Changes(decision=True)]
    run_thinkers(shop_config, board, [*thinkers, AdrRetro()], gateway)
    before = drafts(board)
    assert sorted(before) == [FIRST, SECOND, "derived-pr-30"] and gateway.count("adr.retro") == 3
    no = [review_of(before[FIRST], "rejected", comment="Only a clean-up."), review_of(before["derived-pr-30"], "rejected")]
    run_thinkers(shop_config, board, [*thinkers, Reviews(*no), AdrRetro()], gateway)
    assert sorted(drafts(board)) == [SECOND] and gateway.count("adr.retro") == 3

    # a new board: the rejected single change is not even asked about
    fresh = Gateway()
    with closing(Board(board.path.parent / "fresh.sqlite")) as other:
        run_thinkers(shop_config, other, [*thinkers, Reviews(*no), AdrRetro()], fresh)
        assert fresh.count("adr.retro") == 2 and sorted(drafts(other)) == [SECOND]

    back = {**no[0], "verdict": "withdrawn", "at": "2026-12-02T09:00:00Z"}
    run_thinkers(shop_config, board, [*thinkers, Reviews(*no, back), AdrRetro()], gateway)
    assert sorted(drafts(board)) == [FIRST, SECOND] and gateway.count("adr.retro") == 3  # kept, not asked
    assert drafts(board)[FIRST].id == before[FIRST].id


def test_a_draft_may_name_what_the_pull_request_text_names_and_nothing_else(shop_config, board, monkeypatch):
    pull = {**model_stubs.DECISION_PULL, "body": model_stubs.DECISION_PULL["body"] + " The OrderEventBus replaces RestClient calls."}
    monkeypatch.setattr(model_stubs, "DECISION_PULL", pull)

    def answer(purpose, text, data):
        if "Your previous answer was refused" in text:
            return edit(data, decision="The changes suggest that the team decided to send orders through the OrderEventBus.")
        return edit(data, decision="The changes suggest that the team decided to use the OrderEventBus and a GhostBroker.")

    gateway = Gateway(answer=answer)
    run_thinkers(shop_config, board, [Changes(decision=True), AdrRetro()], gateway)
    # the name from the pull request text passes, also at the gate. The made-up one costs a second request.
    assert gateway.count("adr.retro") == 2 and "names GhostBroker" in gateway.calls[1]["text"]
    (draft,) = board.notes("adr")
    assert "OrderEventBus" in draft.payload["decision"] and rejections(board) == []


def test_only_for_a_decision_the_text_of_a_pull_request_vouches_for_a_name():
    from checky.board.gate import pack_refs
    from checky.board.model import Note

    pull = Note(kind="github.pull_request", summary="Pull request #30.", subject=[subject("pr", "30")],
                payload={"number": 30, "title": "Migrate", "body": "The OrderEventBus replaces direct calls."},
                valid_from="2026-01-05T10:00:00Z")
    commit = Note(kind="git.commit", summary="Commit abc.", subject=[subject("commit", "a" * 40)],
                  payload={"sha": "a" * 40, "subject": "Migrate", "body": "Adds the LegacyBridge."},
                  valid_from="2026-01-05T10:00:00Z")
    strict, decision = pack_refs([pull, commit]), pack_refs([pull, commit], change_text_names=True)
    assert "OrderEventBus" not in strict.names and "OrderEventBus" in decision.names
    assert "LegacyBridge" not in decision.names  # the body of a commit vouches for nothing
