from __future__ import annotations

import json
from contextlib import closing

from checky.board.model import Frame, Note, subject
from checky.board.store import Board
from checky.commands.review import DRAFT_FIELDS
from checky.config import RepoConfig
from checky.llm.gateway import ModelUnavailable
from checky.thinkers.adr_retro import MAX_TEXT, AdrRetro, Signals, batches, readable
from checky.thinkers.triage_change import TriageChange
from fixtures.build_fixture import complete_config_dict

from . import model_stubs
from .model_stubs import (
    ADR_BILLING,
    ADR_PACKAGE,
    Changes,
    Decisions,
    Drift,
    Gateway,
    Reviews,
    run_record,
    run_thinkers,
    sources_of,
)

FIRST = "derived-pr-10"  # the draft of the step, named after the first change it cites
EVENT_BUS = "derived-pr-30"  # the draft of the change that reads like a decision


def thinkers(*, drift=True, changepoints=False, reviews=(), **changes):
    return [*([Drift(changepoints=changepoints)] if drift else []), Changes(**changes),
            *([Reviews(*reviews)] if reviews else []), TriageChange(), AdrRetro()]


def answers(retro=None, sort="architecture"):
    """A gateway answer: every change is sorted as ``sort`` (a sort, or a function of the request text), and
    ``retro`` may change the answer of adr.retro."""
    def answer(purpose, text, data):
        if purpose == "triage.change":
            return {"sort": {"choice": sort(text) if callable(sort) else sort, "confidence": 0.9}}
        return retro(text, data) if retro else data
    return answer


def only_the_migration(text):
    return "architecture" if "Migrate" in text else "none"


def drafts(board):
    return {n.payload["adr_id"]: n for n in board.notes("adr")}


def markers(board):
    return {n.payload["key"].split(":")[0] + ":" + ",".join(n.payload["changes"]): n for n in board.notes("adr.occasion")}


def coverage(board):
    (note,) = board.notes("adr.coverage")
    return note.payload


def request(text):
    return json.loads(text.split("\n\nYour previous answer was refused")[0])


def pack_of(text):
    return request(text)["pack"]


def is_step(text):
    return request(text)["occasion"] == "step"


def edit(data, **fields):
    """The fake answer with fields of its first decision replaced."""
    return {**data, "decisions": [{**data["decisions"][0], **fields}]}


def ids_of(text, kind):
    return [e["id"] for e in pack_of(text) if e["kind"] == kind]


def rejections(board):
    return [r["reason"] for r in run_record(board, "adr.retro", "repo")["rejected"] if r["what"] == "note"]


def test_a_step_between_snapshots_gives_a_draft_and_the_change_before_it_a_batch(shop_config, board):
    gateway = Gateway(answer=answers())
    run_thinkers(shop_config, board, thinkers(changepoints=True), gateway)
    assert gateway.count("adr.retro") == 2  # the change before the first snapshot, then the step from t0 to head
    batch, step = [c for c in gateway.calls if c["purpose"] == "adr.retro"]  # the oldest occasion is asked first
    assert "reasoned guess" in step["system"] and "cross-cutting" in step["system"]
    pack = pack_of(step["text"])
    # the changepoint of this step, the differences of the module graph (not the metric), then the changes
    assert [e["kind"] for e in pack] == ["drift.changepoint", "drift.item", "drift.item", "drift.item",
                                         "change", "change", "change"]
    # the changes with a pull request and an intent come first. pr:5 was merged before the first snapshot
    assert {e["payload"]["change_id"] for e in pack[4:]} == {"pr:10", "pr:20", "commit:0a1b2c3d4e5f"}
    assert pack[-1]["payload"]["change_id"] == "commit:0a1b2c3d4e5f" and "commits" not in pack[4]["payload"]
    decisions = step["schema"]["properties"]["decisions"]
    assert (decisions["minItems"], decisions["maxItems"]) == (0, 3)  # a step may hold no architecture decision
    entry = decisions["items"]["properties"]
    assert entry["sources"]["items"] == {"type": "string", "enum": [e["id"] for e in pack]}
    assert entry["kind"]["enum"] == ["structure", "technology", "convention", "cross-cutting"]
    assert step["schema"]["properties"]["features"]["items"]["enum"] == [e["id"] for e in pack[4:]]
    assert request(step["text"])["pull_requests"] == ["#10", "#20"] and request(step["text"])["issues"] == ["#100"]
    assert set(request(step["text"])["signals"]) == {e["id"] for e in pack[4:]}

    (draft,) = board.notes("adr")
    p = draft.payload
    # the first change the draft cites gives it its id and its date, not the end of the step
    assert (p["adr_id"], p["change"], p["changepoint"]) == (FIRST, "pr:10", pack[0]["id"])
    assert (p["origin"], p["adr_status"], p["date"], p["model"]) == ("derived", "proposed", "2025-04-07T10:00:00Z",
                                                                     "fake-claude")
    assert draft.level == 3 and draft.status == "proposed" and draft.frame == "repo"
    assert (p["kind"], p["kind_reason"]) == ("structure", "The dependencies between modules changed.")
    # the fake answer cites the changepoint, no measured difference: for these changes no change of the graph
    # is measured, so the kind is unsure
    assert p["signals"] == {"moved_graph": False, "build_files": False} and p["kind_unsure"] is True
    assert (p["reason"], p["reason_sources"], draft.confidence) == ("", [], 0.6)  # three changes, no stated reason
    assert draft.subject == [subject("adr", FIRST), subject("module", "billing"), subject("module", "notifications"),
                             subject("module", "orders")]
    assert set(p["sources"]) <= sources_of(board, draft) <= {e["id"] for e in pack}
    assert {r.dst for r in board.outgoing(draft.id, "evidence")} == set(p["sources"])

    # the batch: one change of the last quarter of 2024, with nothing but its own text
    assert [e["kind"] for e in pack_of(batch["text"])] == ["change"] and "intent" in pack_of(batch["text"])[0]["payload"]
    assert batch["schema"]["properties"]["decisions"]["maxItems"] == 1
    found = markers(board)
    assert sorted(found) == ["batch:pr:5", "step:commit:0a1b2c3d4e5f,pr:10,pr:20"]
    mark = found["step:commit:0a1b2c3d4e5f,pr:10,pr:20"].payload
    assert (mark["decisions"], mark["adr_ids"], mark["drafts"]) == (1, [FIRST], [draft.id])
    assert mark["classified"] == dict.fromkeys(["commit:0a1b2c3d4e5f", "pr:10", "pr:20"], "architecture")
    old = found["batch:pr:5"].payload  # the fake finds no decision in "Extend order pricing, step 4"
    assert (old["decisions"], old["classified"], old["period"]) == (0, {"pr:5": "none"}, "2024-Q4")
    c = coverage(board)
    assert (c["changes"], c["sorted"], c["read"], c["waiting"], c["decisions"]) == (4, 4, 4, 0, 1)
    assert (c["architecture"], c["feature"], c["none"], c["occasions"]) == (3, 0, 1, 2)
    assert [(q["period"], q["changes"]) for q in c["periods"]] == [("2024-Q4", 1), ("2025-Q2", 2), ("2026-Q3", 1)]
    assert [(s["label_from"], s["label_to"], s["asked"]) for s in c["steps"]] == [("t0", "head", True)]


def test_only_what_the_first_sort_passes_on_reaches_the_larger_model(shop_config, board):
    def sort(purpose, text, data):
        if purpose != "triage.change":
            return data
        choice = "feature" if "Notify customers" in text else "unclear" if "billing read" in text else "none"
        return {"sort": {"choice": choice, "confidence": 0.9}}

    gateway = Gateway(answer=sort)
    run_thinkers(shop_config, board, thinkers(), gateway)
    (call,) = [c for c in gateway.calls if c["purpose"] == "adr.retro"]
    assert [e["payload"]["change_id"] for e in pack_of(call["text"]) if e["kind"] == "change"] == ["pr:10"]
    c = coverage(board)
    # the feature change is counted, not dropped without a trace
    assert (c["changes"], c["passed_on"], c["read"], c["architecture"], c["feature"], c["none"]) == (4, 1, 1, 1, 1, 2)


def test_a_change_the_larger_model_calls_a_feature_gets_no_draft_and_is_not_asked_again(shop_config, board):
    def retro(text, data):
        return {"decisions": [], "features": ids_of(text, "change")}

    gateway = Gateway(answer=answers(retro, sort=only_the_migration))
    run_thinkers(shop_config, board, thinkers(drift=False, decision=True), gateway)
    assert gateway.count("adr.retro") == 1 and board.notes("adr") == [] and rejections(board) == []
    (marker,) = board.notes("adr.occasion")
    assert (marker.payload["occasion"], marker.payload["classified"], marker.payload["decisions"]) == (
        "batch", {"pr:30": "feature"}, 0)
    assert (coverage(board)["feature"], coverage(board)["waiting"]) == (1, 0)
    # another change arrives: the thinker runs again and the answered occasion costs nothing
    run_thinkers(shop_config, board, thinkers(drift=False, decision=True, extra=True), gateway)
    assert gateway.count("adr.retro") == 1 and [n.id for n in board.notes("adr.occasion")] == [marker.id]
    assert run_record(board, "adr.retro", "repo")["status"] == "done"


def test_a_change_that_reads_like_a_decision_gets_a_draft_from_the_text_of_its_pull_request(shop_config, board, monkeypatch):
    template = "<!-- Thanks for contributing! -->\n- [x] I followed the guidelines.\n\n"
    monkeypatch.setattr(model_stubs, "DECISION_PULL",
                        {**model_stubs.DECISION_PULL, "body": template + model_stubs.DECISION_PULL["body"]})

    def retro(text, data):
        (change,), (pull,) = ids_of(text, "change"), ids_of(text, "github.pull_request")
        return edit(data, sources=[change, pull], reason_sources=[pull], kind="structure",
                    kind_reason="The modules no longer call each other.",
                    reason="PR #30 says that direct calls between services made releases slow.",
                    alternatives="PR #30 names a shared database as the other option.")

    gateway = Gateway(answer=answers(retro, sort=only_the_migration))
    run_thinkers(shop_config, board, thinkers(drift=False, decision=True), gateway)  # no snapshots compared at all
    assert gateway.count("adr.retro") == 1 and gateway.count("triage.change") == 5
    call = next(c for c in gateway.calls if c["purpose"] == "adr.retro")
    change, pull = pack_of(call["text"])
    assert (change["kind"], pull["kind"]) == ("change", "github.pull_request")
    assert "intent" not in change["payload"]  # the pull request holds the whole text
    # the comments and check boxes of a template are not sent
    assert pull["payload"]["body"].startswith("Direct calls between services") and "shared database" in pull["payload"]["body"]
    (draft,) = board.notes("adr")
    p = draft.payload
    assert (p["adr_id"], p["date"], p["changepoint"], p["origin"]) == (EVENT_BUS, "2026-01-12T10:00:00Z", None, "derived")
    assert [s["ref"] for s in draft.subject[1:]] == ["billing", "inventory", "orders"] and draft.confidence == 0.7
    assert "shared database" in p["alternatives"]
    # a structure decision from a time without a compared graph: nothing was measured, so the kind is unsure
    assert p["signals"] == {"moved_graph": None, "build_files": False} and p["kind_unsure"] is True
    assert sources_of(board, draft) == {change["id"], pull["id"]}


def bad_answers(text, data):
    """The step cites a pull request that is not in the pack. The batch cites nothing wrong."""
    return edit(data, decision="The changes suggest that the team decided this in #999.") if is_step(text) else data


def test_gate_refuses_a_draft_with_a_pull_request_that_is_not_in_the_pack(shop_config, board):
    gateway = Gateway(answer=answers(bad_answers))
    run_thinkers(shop_config, board, thinkers(), gateway)
    calls = [c for c in gateway.calls if c["purpose"] == "adr.retro"]
    assert len(calls) == 3  # the step is asked once more with the reason
    assert "cites #999" in calls[2]["text"] and "Your previous answer was refused" in calls[2]["text"]
    assert board.notes("adr") == []
    assert rejections(board) == ["refused after one more request: cites #999, which is no pull request or issue of the evidence pack"]
    # the refused answer is remembered too: the next run does not pay for the same answer again
    run_thinkers(shop_config, board, thinkers(), gateway)
    assert gateway.count("adr.retro") == 3 and run_record(board, "adr.retro", "repo")["status"] == "done"
    assert {m.payload["refused"] for m in board.notes("adr.occasion")} == {0, 1}


def test_an_issue_is_no_pull_request_and_a_source_must_be_in_the_pack(shop_config, board):
    def retro(text, data):
        if is_step(text):  # pr:10 links issue 100
            return edit(data, decision="The changes suggest that the team decided this in PR #100.")
        return {"decisions": [{**json.loads(json.dumps(STEP_ENTRY)), "sources": ["n_0000000000000000"]}], "features": []}

    run_thinkers(shop_config, board, thinkers(), Gateway(answer=answers(retro)))
    assert board.notes("adr") == [] and sorted(rejections(board)) == [
        "refused after one more request: cited note n_0000000000000000 is not in the evidence pack",
        "refused after one more request: cites pull request #100, which is not a pull request of the evidence pack"]


STEP_ENTRY = {"title": "Keep pricing in orders", "kind": "structure", "kind_reason": "A boundary between modules.",
              "context": "Pricing grew.", "decision": "The changes suggest that the team decided to keep pricing in orders.",
              "reason": "", "alternatives": "", "consequences": "None measured.", "sources": [], "reason_sources": []}


def test_a_decision_must_say_which_criterion_it_meets(shop_config, board):
    def retro(text, data):
        return edit(data, kind_reason=" ") if is_step(text) else data

    run_thinkers(shop_config, board, thinkers(), Gateway(answer=answers(retro)))
    assert board.notes("adr") == [] and "which of the four criteria it meets" in rejections(board)[0]


def test_retro_keeps_what_is_answered_and_asks_only_about_a_new_change(shop_config, board):
    gateway = Gateway(answer=answers())
    run_thinkers(shop_config, board, thinkers(), gateway)
    assert gateway.count("adr.retro") == 2
    first, marks = {n.id for n in board.notes("adr")}, {n.id for n in board.notes("adr.occasion")}
    # one more change, in a module the step does not name: one batch of one change is asked
    run_thinkers(shop_config, board, thinkers(extra=True), gateway)
    assert gateway.count("adr.retro") == 3 and {n.id for n in board.notes("adr")} == first
    assert [e["payload"]["change_id"] for e in pack_of(gateway.calls[-1]["text"])] == ["pr:22"]
    assert marks < {n.id for n in board.notes("adr.occasion")} and coverage(board)["read"] == 5
    # a change the step read gets another note id (a release names it now): it is not sent to a model again
    by_title = model_stubs.CHANGES[0]
    model_stubs.CHANGES[0] = {**by_title, "release": "1.2.0"}
    try:
        run_thinkers(shop_config, board, thinkers(extra=True), gateway)
    finally:
        model_stubs.CHANGES[0] = by_title
    assert gateway.count("adr.retro") == 3 and {n.id for n in board.notes("adr")} == first


def test_retro_stops_at_the_token_budget_and_the_next_run_goes_on(shop_config, board, monkeypatch):
    shop_config.limits["adr_budget_tokens"] = 500

    def tokens_only_for_retro(purpose, text, data):
        return answers()(purpose, text, data)

    gateway = Gateway(answer=tokens_only_for_retro)
    run_thinkers(shop_config, board, [Drift(), Changes(decision=True), TriageChange()], gateway)  # sorted, free
    gateway.tokens = 1000
    run_thinkers(shop_config, board, thinkers(decision=True), gateway)
    assert gateway.count("adr.retro") == 1 and list(drafts(board)) == []  # the oldest change, which holds no decision
    record = run_record(board, "adr.retro", "repo")
    assert record["status"] == "partial" and "stopped early" in record["error"]
    assert (coverage(board)["read"], coverage(board)["waiting"]) == (1, 4)  # the page says the record is not complete
    # the same input again: the run is tried once more and stops at the same place, with nothing lost
    run_thinkers(shop_config, board, thinkers(decision=True), gateway)
    assert gateway.count("adr.retro") == 2 and coverage(board)["waiting"] == 0 and list(drafts(board)) == [FIRST]
    assert run_record(board, "adr.retro", "repo")["status"] == "done" and len(board.notes("adr.occasion")) == 2


def test_the_environment_sets_the_budget_of_a_first_run_over_a_long_history(shop_config, board, monkeypatch):
    shop_config.limits["adr_budget_tokens"] = 500
    monkeypatch.setenv("CHECKY_ADR_BUDGET_TOKENS", "100000")
    gateway = Gateway(answer=answers(), tokens=1000)
    run_thinkers(shop_config, board, thinkers(decision=True), gateway)
    assert gateway.count("adr.retro") == 2 and run_record(board, "adr.retro", "repo")["status"] == "done"


def test_retro_keeps_a_draft_when_a_later_call_stops(shop_config, board):
    gateway = Gateway(answer=answers())
    run_thinkers(shop_config, board, thinkers(), gateway)
    (draft,) = board.notes("adr")

    def unavailable(text, data):
        raise ModelUnavailable("service stopped")

    gateway.answer = answers(unavailable)
    run_thinkers(shop_config, board, thinkers(extra=True), gateway)
    assert run_record(board, "adr.retro", "repo")["status"] == "partial"
    assert [note.id for note in board.notes("adr")] == [draft.id] and coverage(board)["waiting"] == 1
    assert {r.dst for r in board.outgoing(draft.id, "evidence")} == set(draft.payload["sources"])


def test_a_step_with_two_unrelated_restructurings_gives_two_drafts(shop_config, board):
    def retro(text, data):
        if not is_step(text):
            return data
        items, changes = ids_of(text, "drift.item"), pack_of(text)[3:]
        pull = next(c["id"] for c in changes if c["payload"]["change_id"] == "pr:10")
        commit = next(c["id"] for c in changes if c["payload"]["change_id"].startswith("commit"))
        one = data["decisions"][0]
        return {"features": [], "decisions": [
            {**one, "title": "Billing reads orders", "sources": [items[0], pull],
             "reason": "PR #10 says that invoices need the current order state.", "reason_sources": [pull]},
            {**one, "title": "Rework order pricing", "sources": [commit]}]}

    gateway = Gateway(answer=answers(retro))
    run_thinkers(shop_config, board, thinkers(), gateway)
    found = drafts(board)
    assert sorted(found) == ["derived-commit-0a1b2c3d4e5f", FIRST]
    billing, pricing = found[FIRST], found["derived-commit-0a1b2c3d4e5f"]
    assert (billing.payload["date"], pricing.payload["date"]) == ("2025-04-07T10:00:00Z", "2025-06-16T10:00:00Z")
    # the subject holds the modules of the step that the cited changes touch
    assert [s["ref"] for s in billing.subject[1:]] == ["billing"] and [s["ref"] for s in pricing.subject[1:]] == ["orders"]
    # a stated reason and a measured difference raise the confidence, a lone commit without a reason does not
    assert (billing.confidence, pricing.confidence) == (0.8, 0.4)
    # a cited difference of the graph is a measured change of it. The lone commit has none: unsure
    assert (billing.payload["kind_unsure"], pricing.payload["kind_unsure"]) == (False, True)
    step = next(m for m in board.notes("adr.occasion") if m.payload["occasion"] == "step")
    assert step.payload["classified"] == {"commit:0a1b2c3d4e5f": "architecture", "pr:10": "architecture", "pr:20": "none"}


def test_two_decisions_from_the_same_change_and_a_reason_without_a_source_are_refused(shop_config, board):
    def retro(text, data):
        one = data["decisions"][0] if data["decisions"] else None
        if is_step(text):
            return {**data, "decisions": [one, {**one, "title": "The same again"}]}
        return data

    gateway = Gateway(answer=answers(retro))
    run_thinkers(shop_config, board, thinkers(), gateway)
    assert list(drafts(board)) == [FIRST]  # the first of the two equal drafts stays
    assert len(rejections(board)) == 1 and "start from the same change" in rejections(board)[0]

    def no_source(text, data):
        return edit(data, reason="The team wanted faster releases.") if is_step(text) else data

    with closing(Board(board.path.parent / "other.sqlite")) as other:
        run_thinkers(shop_config, other, thinkers(), Gateway(answer=answers(no_source)))
        assert rejections(other)[0].endswith('a decision gives a reason and names no note in "reason_sources"')

    def measured(text, data):
        return edit(data, reason="The cycle was not wanted.", reason_sources=ids_of(text, "drift.item")[:1]) if is_step(text) else data

    with closing(Board(board.path.parent / "third.sqlite")) as third:
        run_thinkers(shop_config, third, thinkers(), Gateway(answer=answers(measured)))
        assert third.notes("adr") == [] and "is no change, pull request or issue" in rejections(third)[0]


def test_the_last_step_of_several_is_open_and_is_not_asked(shop, tmp_path):
    cfg = RepoConfig.model_validate(complete_config_dict(shop["repo"], shop["cache"]))
    gateway = Gateway(answer=answers(sort="none"))
    with closing(Board(tmp_path / "steps.sqlite")) as store:
        class EveryStep(Drift):  # differences for the light steps between quarterly snapshots too
            detail = "all"

        run_thinkers(cfg, store, [EveryStep(), *thinkers(drift=False)], gateway)
        steps = coverage(store)["steps"]
        # eight steps between nine snapshots: the one that ends at head moves with every commit and waits
        assert len(steps) == 7 and steps[-1]["label_to"] == "2026-10" and all(s["asked"] for s in steps)
        assert gateway.count("adr.retro") == 7
        # no change was passed on, so a step has only its differences: one decision without a change
        (call, *_rest) = [c for c in gateway.calls if c["purpose"] == "adr.retro"]
        assert call["schema"]["properties"]["decisions"]["maxItems"] == 1 and "features" not in call["schema"]["properties"]
        assert len(store.notes("adr")) == 7 and all(n.payload["change"] is None for n in store.notes("adr"))


def test_a_step_that_closes_after_its_changes_were_read_in_batches_takes_no_change_from_them(shop_config, board):
    gateway = Gateway(answer=answers())
    run_thinkers(shop_config, board, thinkers(drift=False), gateway)  # no compared step yet: batches only
    batch_marks = {n.id for n in board.notes("adr.occasion")}
    assert gateway.count("adr.retro") == 3 and coverage(board)["read"] == 4
    # now the step has differences. It reads its changes once more, and they stay with their batch markers
    run_thinkers(shop_config, board, thinkers(), gateway)
    step = next(n for n in board.notes("adr.occasion") if n.payload["occasion"] == "step")
    assert gateway.count("adr.retro") == 4 and len(pack_of(gateway.calls[-1]["text"])) > 3
    assert (step.payload["changes"], step.payload["classified"]) == ([], {})
    assert batch_marks < {n.id for n in board.notes("adr.occasion")}
    # later runs ask about a new change only: no marker drops another one
    for _ in range(2):
        run_thinkers(shop_config, board, thinkers(extra=True), gateway)
        assert gateway.count("adr.retro") == 5 and len(board.notes("adr.occasion")) == 5
        assert run_record(board, "adr.retro", "repo")["status"] == "done" and coverage(board)["read"] == 5


def test_a_run_that_only_applies_a_verdict_asks_no_open_occasion(shop_config, board):
    shop_config.limits["adr_ask"] = False  # as `checky review` sets it
    gateway = Gateway(answer=answers())
    run_thinkers(shop_config, board, thinkers(), gateway)
    assert gateway.count("adr.retro") == 0 and coverage(board)["waiting"] == 4
    assert run_record(board, "adr.retro", "repo")["status"] == "partial"  # so the next checky run asks them
    shop_config.limits["adr_ask"] = True
    run_thinkers(shop_config, board, thinkers(), gateway)
    assert gateway.count("adr.retro") == 2 and coverage(board)["waiting"] == 0


def test_a_draft_is_derived_from_every_note_its_text_names(shop_config, board):
    def retro(text, data):  # the text names the issue of pr:10 and cites only the commit
        if not is_step(text):
            return data
        commit = next(e["id"] for e in pack_of(text) if e["kind"] == "change" and e["payload"]["change_id"].startswith("commit"))
        return edit(data, sources=[commit], context="Issue #100 asked for the current order state.")

    run_thinkers(shop_config, board, thinkers(), Gateway(answer=answers(retro)))
    (draft,) = board.notes("adr")
    named = {n.payload["change_id"] for n in board.get_many(sources_of(board, draft)) if n.kind == "change"}
    assert named == {"commit:0a1b2c3d4e5f", "pr:10"}  # pr:10 links issue 100: a review can cite it later


def test_batches_keep_the_changes_of_one_module_and_of_one_issue_together():
    def change(number, date, module, issues=()):
        return Note(kind="change", summary=f"Change pr:{number}.", subject=[subject("pr", str(number))],
                    payload={"change_id": f"pr:{number}", "title": "T", "merged_at": date, "modules": [module],
                             "issue_numbers": list(issues)}, valid_from=date)

    def modules(batch):
        return [c.payload["modules"][0] for c in batch]

    old = [change(i, f"2023-02-{i:02d}T10:00:00Z", "exam" if i % 2 else "atlas") for i in range(1, 26)]
    new = [change(40, "2025-05-01T10:00:00Z", "core")]
    cut = batches([*new, *old])
    # the oldest quarter first. Twelve and thirteen changes do not fit one batch, and no module is split to fill one
    assert [modules(b) for b in cut] == [["atlas"] * 12, ["exam"] * 13, ["core"]]
    # what is left after the first batch of a quarter is cut the same way by a later run
    assert [[c.id for c in b] for b in batches([*cut[1], *cut[2]])] == [[c.id for c in b] for b in cut[1:]]

    # a module with twenty changes or more fills batches of its own, and what is left shares one with the next
    many = [change(i, f"2023-03-{i % 28 + 1:02d}T10:00:00Z", "atlas") for i in range(100, 125)]
    assert [len(b) for b in batches([*many, *old[:2]])] == [20, 7]
    # changes that link the same issue stand together, also across modules and through a chain of issues
    linked = [change(1, "2023-02-01T10:00:00Z", "atlas", [7]), change(2, "2023-02-02T10:00:00Z", "exam", [7, 8]),
              change(3, "2023-02-03T10:00:00Z", "core"), change(4, "2023-02-04T10:00:00Z", "quiz", [8])]
    (batch,) = batches(linked)
    assert modules(batch) == ["exam", "quiz", "atlas", "core"] or modules(batch) == ["atlas", "exam", "quiz", "core"]


def test_the_text_of_a_pull_request_is_cleaned_before_it_is_cut():
    boxes = "### Checklist\r\n#### General\r\n" + "- [x] I followed the guidelines of the project.\r\n" * 100
    body = (boxes + "<!-- say why -->\r\n### Motivation and Context\r\nDirect calls made releases slow.\r\n\r\n"
            "### Steps for Testing\r\n1. Log in.\r\n#### Exam mode\r\n2. Start an exam.\r\n"
            "### Latest state\r\nWe chose the event bus.\r\n### Screenshots\r\n![x](y.png)\r\n")
    # the board holds the first 4000 characters as "body" and what follows as "body_rest"
    text = readable({"body": body[:4000], "body_rest": body[4000:]})
    assert text == ("### Motivation and Context\nDirect calls made releases slow.\n"
                    "### Latest state\nWe chose the event bus.")
    assert len(readable({"body": "word " * 2000})) == MAX_TEXT


def test_a_request_names_the_decisions_on_record_and_a_draft_says_which_one_it_continues(shop_config, board):
    def retro(text, data):
        if is_step(text):
            return edit(data, continues="0002")
        (change,) = ids_of(text, "change")  # the change before the first snapshot gives a draft this time
        return {"features": [], "decisions": [{
            "title": "Keep pricing in orders", "kind": "convention", "kind_reason": "Later code must follow it.",
            "context": "Pricing grew.", "decision": "Pricing stays in orders.", "reason": "", "alternatives": "",
            "consequences": "The pack shows no effect.", "sources": [change], "reason_sources": [],
            "continues": "0099"}]}  # not among the known decisions of the request

    gateway = Gateway(answer=answers(retro))
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_PACKAGE), *thinkers()], gateway)
    calls = [c for c in gateway.calls if c["purpose"] == "adr.retro"]
    batch, step = [request(c["text"]) for c in calls]
    # the record about billing and orders goes with a request about these modules, the unrelated record with none
    assert batch["known"] == [{"adr": "0002", "title": ADR_BILLING["title"], "origin": "documented",
                               "date": "2024-09-01", "decision": ADR_BILLING["decision"]}]
    # the step is the later occasion: it also knows the draft the batch before it gave
    assert [(k["adr"], k["origin"]) for k in step["known"]] == [("0002", "documented"), ("derived-pr-5", "derived")]
    assert calls[1]["schema"]["properties"]["decisions"]["items"]["properties"]["continues"]["enum"] == [
        "", "0002", "derived-pr-5"]
    found = drafts(board)
    assert (found[FIRST].payload["continues"], found["derived-pr-5"].payload["continues"]) == ("0002", None)


def test_a_change_that_only_carries_out_a_known_decision_gets_no_draft_and_counts_as_architecture(shop_config, board):
    def retro(text, data):
        return {"decisions": [], "features": [], "repeats": ids_of(text, "change")} if is_step(text) else data

    gateway = Gateway(answer=answers(retro))
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING), *thinkers()], gateway)
    assert drafts(board).keys() == {"0002"}
    mark = markers(board)["step:commit:0a1b2c3d4e5f,pr:10,pr:20"].payload
    assert (mark["decisions"], set(mark["classified"].values())) == (0, {"architecture"})
    assert (coverage(board)["architecture"], coverage(board)["waiting"]) == (3, 0)


def test_signals_are_measured_from_the_step_a_change_was_merged_in():
    def note(kind, payload, date="2025-05-01T10:00:00Z"):
        return Note(kind=kind, summary="A note.", subject=[subject("repo", "shop")], payload=payload, valid_from=date)

    step = Frame(type="pair", key="pair:a..b", label="t0..head", commit="b", date="2025-06-30T00:00:00Z",
                 commit_from="a", date_from="2025-04-01T00:00:00Z")
    usage = note("drift.item", {"type": "new_usage", "measures": {"src": "billing", "dst": "orders"},
                                "locations": [{"path": "src/billing/Invoice.java", "start": 3, "end": 3}]})
    commits = [note("git.commit", {"sha": sha, "files": [{"path": path}]})
               for sha, path in (("c1", "src/billing/Invoice.java"), ("c2", "pom.xml"), ("c3", "docs/readme.md"))]
    signals = Signals([step], {"pair:a..b": [usage]}, commits)

    def change(commit, date, modules=()):
        return note("change", {"change_id": "pr:1", "commits": [commit], "merged_at": date, "modules": list(modules)}, date)

    inside, before = "2025-05-01T10:00:00Z", "2024-01-01T10:00:00Z"
    assert signals.of(change("c1", inside)) == {"moved_graph": True, "build_files": False}  # the file with the new import
    assert signals.of(change("c3", inside, ["billing", "orders"]))["moved_graph"] is True  # both ends of the new edge
    assert signals.of(change("c2", inside, ["billing"])) == {"moved_graph": False, "build_files": True}
    assert signals.of(change("c1", before))["moved_graph"] is None  # no step: nothing to compare


def review_of(note, verdict, **more):
    """A line of the review log about a draft, as ``checky review`` writes it."""
    draft = {k: note.payload.get(k) for k in DRAFT_FIELDS}
    draft |= {"modules": [s["ref"] for s in note.subject if s["type"] == "module"], "confidence": note.confidence}
    return {"adr_id": note.payload["adr_id"], "verdict": verdict, "reviewer": "Ada", "at": "2026-12-01T09:00:00Z",
            "comment": "", "draft": draft, "refs": {"prs": [10], "issues": [], "commits": []}, **more}



def test_a_confirmed_draft_is_frozen_and_no_model_is_asked_about_it_again(shop_config, board):
    gateway = Gateway(answer=answers())
    run_thinkers(shop_config, board, thinkers(decision=True), gateway)
    before = drafts(board)
    assert sorted(before) == [FIRST] and gateway.count("adr.retro") == 2  # pr:30 is one of the changes of the step
    said = review_of(before[FIRST], "corrected", reason="Invoices were wrong after a price change.",
                     comment="I was in that meeting.")
    run_thinkers(shop_config, board, thinkers(decision=True, reviews=[said]), gateway)
    assert gateway.count("adr.retro") == 2  # the two calls of the first run
    confirmed = drafts(board)[FIRST]
    p = confirmed.payload
    assert (p["origin"], p["adr_status"], confirmed.status) == ("confirmed", "accepted", "active")
    assert confirmed.summary.startswith("Derived decision (confirmed by Ada)")
    # the text of the model stays, the words of the reviewer stand next to it
    assert p["decision"] == before[FIRST].payload["decision"] and p["reason"] == ""
    assert (p["kind"], p["kind_reason"], p["signals"]) == ("structure", before[FIRST].payload["kind_reason"], {"moved_graph": True, "build_files": False})
    assert p["reviewer_reason"] == "Invoices were wrong after a price change."
    assert (p["review"]["verdict"], p["review"]["reviewer"], p["review"]["comment"]) == ("corrected", "Ada",
                                                                                      "I was in that meeting.")
    (review,) = board.notes("adr.review")
    assert review.id in p["sources"] and set(before[FIRST].payload["sources"]) <= set(p["sources"])
    assert {r.dst for r in board.outgoing(confirmed.id, "evidence")} == set(p["sources"])
    assert coverage(board)["decisions"] == 1


def test_a_rejected_draft_is_not_written_and_a_withdrawn_verdict_brings_it_back(shop_config, board):
    gateway = Gateway(answer=answers(sort=only_the_migration))
    run_thinkers(shop_config, board, thinkers(drift=False, decision=True), gateway)
    before = drafts(board)
    assert sorted(before) == [EVENT_BUS] and gateway.count("adr.retro") == 1
    no = review_of(before[EVENT_BUS], "rejected", comment="Only a clean-up.", ground="not_architecture")
    run_thinkers(shop_config, board, thinkers(drift=False, decision=True, reviews=[no]), gateway)
    assert drafts(board) == {} and gateway.count("adr.retro") == 1
    c = coverage(board)
    assert (c["decisions"], c["not_architecture"]) == (0, 1)  # how often the sorting was wrong, in the eyes of a human

    # a new board: the change that would lead the rejected decision is not even asked about
    fresh = Gateway(answer=answers(sort=only_the_migration))
    with closing(Board(board.path.parent / "fresh.sqlite")) as other:
        run_thinkers(shop_config, other, thinkers(drift=False, decision=True, reviews=[no]), fresh)
        assert fresh.count("adr.retro") == 0 and drafts(other) == {}
        # the verdict says what the change is: it does not wait for a model for ever
        assert (coverage(other)["waiting"], coverage(other)["feature"]) == (0, 1)

    back = {**no, "verdict": "withdrawn", "at": "2026-12-02T09:00:00Z"}
    run_thinkers(shop_config, board, thinkers(drift=False, decision=True, reviews=[no, back]), gateway)
    assert sorted(drafts(board)) == [EVENT_BUS] and gateway.count("adr.retro") == 1  # kept, not asked
    assert drafts(board)[EVENT_BUS].id == before[EVENT_BUS].id


def test_a_draft_may_name_what_the_pull_request_text_names_and_nothing_else(shop_config, board, monkeypatch):
    pull = {**model_stubs.DECISION_PULL, "body": model_stubs.DECISION_PULL["body"] + " The OrderEventBus replaces RestClient calls."}
    monkeypatch.setattr(model_stubs, "DECISION_PULL", pull)

    def retro(text, data):
        if "Your previous answer was refused" in text:
            return edit(data, decision="The changes suggest that the team decided to send orders through the OrderEventBus.")
        return edit(data, decision="The changes suggest that the team decided to use the OrderEventBus and a GhostBroker.")

    gateway = Gateway(answer=answers(retro, sort=only_the_migration))
    run_thinkers(shop_config, board, thinkers(drift=False, decision=True), gateway)
    # the name from the pull request text passes, also at the gate. The made-up one costs a second request.
    assert gateway.count("adr.retro") == 2 and "names GhostBroker" in gateway.calls[-1]["text"]
    (draft,) = board.notes("adr")
    assert "OrderEventBus" in draft.payload["decision"] and rejections(board) == []


def test_only_for_a_decision_the_text_of_a_pull_request_vouches_for_a_name():
    from checky.board.gate import pack_refs

    pull = Note(kind="github.pull_request", summary="Pull request #30.", subject=[subject("pr", "30")],
                payload={"number": 30, "title": "Migrate", "body": "The OrderEventBus replaces direct calls."},
                valid_from="2026-01-05T10:00:00Z")
    commit = Note(kind="git.commit", summary="Commit abc.", subject=[subject("commit", "a" * 40)],
                  payload={"sha": "a" * 40, "subject": "Migrate", "body": "Adds the LegacyBridge."},
                  valid_from="2026-01-05T10:00:00Z")
    strict, decision = pack_refs([pull, commit]), pack_refs([pull, commit], change_text_names=True)
    assert "OrderEventBus" not in strict.names and "OrderEventBus" in decision.names
    assert "LegacyBridge" not in decision.names  # the body of a commit vouches for nothing
