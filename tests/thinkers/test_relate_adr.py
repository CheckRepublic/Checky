from __future__ import annotations

import json

from checky.board.model import Note, subject
from checky.thinkers.relate_adr import RelateAdr, decision_pairs, keywords

from .model_stubs import (
    ADR_API,
    ADR_BILLING,
    ADR_DRAFT,
    ADR_INVOICES,
    ADR_PACKAGE,
    Decisions,
    Gateway,
    adr,
    run_record,
    run_thinkers,
)

RELATIONS = ("supersedes", "patches", "relates_to")


def decision(board, adr_id):
    return next(n for n in board.notes("adr") if n.payload["adr_id"] == adr_id)


def links(board):
    """(newer adr id, relation, older adr id) for every relation between decisions."""
    ids = {n.id: n.payload["adr_id"] for n in board.notes("adr")}
    return sorted((ids[r.src], r.type, ids[r.dst]) for r in board.relations() if r.type in RELATIONS)


def test_relate_writes_relations_from_the_newer_to_the_older_decision(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, [Decisions(ADR_API, ADR_BILLING, ADR_INVOICES, ADR_PACKAGE), RelateAdr()], gateway)
    # pairs: 0002/0003 share the module billing and the title word "billing", 0001/0004 only the word "package".
    # The pair with more in common is asked first.
    assert gateway.count("relate.adr") == 2
    asked = [(json.loads(c["text"])["older"], json.loads(c["text"])["newer"]) for c in gateway.calls]
    assert [(older["adr"], newer["adr"]) for older, newer in asked] == [("0002", "0003"), ("0001", "0004")]
    assert all(older["date"] < newer["date"] for older, newer in asked)
    assert set(gateway.calls[0]["questions"]["relation"]["criteria"]) == {"supersedes", "patches", "relates_to",
                                                                         "unrelated"}
    # the fake answers "unrelated" for a shared word and "relates_to" for a shared module
    assert links(board) == [("0003", "relates_to", "0002")]
    (relation,) = board.outgoing(decision(board, "0003").id, "relates_to")
    assert relation.confidence == 0.6
    assert board.counts_by_kind() == {"adr": 4}  # relations only, no notes


def test_relate_writes_supersedes_and_patches_as_the_model_says(shop_config, board):
    def answer(purpose, text, data):
        newer = json.loads(text)["newer"]["adr"]
        return {"relation": {"choice": "supersedes" if newer == "0003" else "patches", "confidence": 0.8}}

    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES, ADR_DRAFT), RelateAdr()],
                 Gateway(answer=answer))
    # by date: 0002 (2024-09), the draft (2024-12), 0003 (2025-01). All three share the module billing.
    assert links(board) == [("0003", "supersedes", "0002"), ("0003", "supersedes", "derived-1a2b3c4d"),
                            ("derived-1a2b3c4d", "patches", "0002")]


def test_relate_does_nothing_with_fewer_than_two_decisions(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING), RelateAdr()], gateway)
    assert gateway.calls == [] and links(board) == []
    assert run_record(board, "relate.adr", "repo")["status"] == "done"


def test_relate_does_not_ask_again_for_a_pair_that_has_a_relation(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES), RelateAdr()], gateway)
    assert gateway.count("relate.adr") == 1 and links(board) == [("0003", "relates_to", "0002")]
    # a third decision about billing adds two pairs. The first pair is not asked again.
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES, ADR_DRAFT), RelateAdr()], gateway)
    assert gateway.count("relate.adr") == 3 and len(links(board)) == 3


def test_relate_states_an_answered_relation_again_so_it_stays_current(shop_config, board):
    gateway = Gateway(answer=lambda purpose, text, data: {"relation": {"choice": "patches", "confidence": 0.85}})
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES), RelateAdr()], gateway)
    newer, older = decision(board, "0003"), decision(board, "0002")
    (first,) = board.outgoing(newer.id, "patches")
    assert (first.dst, first.confidence) == (older.id, 0.85)

    # A third decision starts a new run. The two notes of the first pair belong to another thinker, so
    # their relation is current only because this run states it again, with the same type and confidence.
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES, ADR_DRAFT), RelateAdr()], gateway)
    assert gateway.count("relate.adr") == 3
    assert first in board.outgoing(newer.id, "patches")
    assert links(board) == [("0003", "patches", "0002"), ("0003", "patches", "derived-1a2b3c4d"),
                            ("derived-1a2b3c4d", "patches", "0002")]

    # One decision alone gives no pair: no relation is current. Its relation is still on the board.
    run_thinkers(shop_config, board, [Decisions(ADR_INVOICES), RelateAdr()], gateway)
    assert links(board) == [] and board.outgoing(newer.id, "patches", current_only=False) != []

    # The pair comes back next to a decision it was never paired with. The earlier answer is found in the
    # history and stated again. Only the new pair is asked: 0004 and 0003 share no module and no title word,
    # 0004 and 0002 share nothing either, so no call is made at all.
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES, ADR_PACKAGE), RelateAdr()], gateway)
    assert gateway.count("relate.adr") == 3 and links(board) == [("0003", "patches", "0002")]
    assert board.outgoing(newer.id, "patches") == [first]


def test_relate_asks_again_when_the_models_change(shop_config, board):
    class Other(Gateway):
        def identity(self):
            return "live:claude-haiku-5-5:low:jev-latest"

    def patches(purpose, text, data):
        return {"relation": {"choice": "patches", "confidence": 0.9}}

    gateway, other = Gateway(), Other(answer=patches)
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES), RelateAdr()], gateway)
    assert links(board) == [("0003", "relates_to", "0002")]
    # other models: the answer of the first models is not stated again, the pair is asked
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES), RelateAdr()], other)
    assert other.count("relate.adr") == 1 and links(board) == [("0003", "patches", "0002")]
    # a third decision with the other models still in use: their answer for the first pair is stated again
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES, ADR_DRAFT), RelateAdr()], other)
    assert other.count("relate.adr") == 3 and len(links(board)) == 3
    # the first models with the third decision: their own answer for the first pair, two new questions
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES, ADR_DRAFT), RelateAdr()], gateway)
    assert gateway.count("relate.adr") == 3
    assert links(board) == [("0003", "relates_to", "0002"), ("0003", "relates_to", "derived-1a2b3c4d"),
                            ("derived-1a2b3c4d", "relates_to", "0002")]


def test_relate_states_answered_relations_before_the_budget_runs_out(shop_config, board, monkeypatch):
    gateway = Gateway(tokens=1000)
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES, ADR_DRAFT), RelateAdr()], gateway)
    assert len(links(board)) == 3
    # three older decisions about billing come before 0002 in the order of the pairs. The budget ends
    # after two calls, and the three relations from before are still in the current view.
    older = [adr(f"01{i:02d}", f"Rule {i} for billing", f"2023-01-{i + 1:02d}", "Billing stays small.", ("billing",))
             for i in range(3)]
    monkeypatch.setattr(RelateAdr, "budget_tokens", 1500)
    run_thinkers(shop_config, board, [Decisions(*older, ADR_BILLING, ADR_INVOICES, ADR_DRAFT), RelateAdr()], gateway)
    assert "stopped early" in run_record(board, "relate.adr", "repo")["error"]
    assert gateway.count("relate.adr") == 3 + 2
    current = links(board)
    assert len(current) == 3 + 2 and {("0003", "relates_to", "0002"), ("0003", "relates_to", "derived-1a2b3c4d"),
                                      ("derived-1a2b3c4d", "relates_to", "0002")} <= set(current)


def test_relation_is_current_after_an_earlier_set_of_decisions_comes_back(shop_config, board):
    gateway = Gateway()
    two = [Decisions(ADR_BILLING, ADR_INVOICES), RelateAdr()]
    run_thinkers(shop_config, board, two, gateway)
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES, ADR_DRAFT), RelateAdr()], gateway)
    run_thinkers(shop_config, board, two, gateway)  # the same input as the first run: the runner selects it again
    assert gateway.count("relate.adr") == 3
    assert links(board) == [("0003", "relates_to", "0002")]


def test_relate_refuses_an_answer_that_is_no_option(shop_config, board):
    gateway = Gateway(answer=lambda purpose, text, data: {"relation": {"choice": "replaces"}})
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES), RelateAdr()], gateway)
    assert links(board) == []
    assert "not one of the options" in run_record(board, "relate.adr", "repo")["rejected"][0]["reason"]


def test_relate_asks_at_most_the_limit_of_pairs_older_decisions_first(shop_config, board):
    shop_config.limits["relate_max_pairs"] = 30
    many = [adr(f"01{i:02d}", f"Rule {i} for billing", f"2025-01-{i + 1:02d}", "Billing stays small.", ("billing",))
            for i in range(9)]  # 36 pairs
    gateway = Gateway()
    run_thinkers(shop_config, board, [Decisions(*many), RelateAdr()], gateway)
    assert gateway.count("relate.adr") == 30 and len(links(board)) == 30
    first = json.loads(gateway.calls[0]["text"])
    assert (first["older"]["adr"], first["newer"]["adr"]) == ("0100", "0101")  # older decisions first


def test_relate_keeps_the_relations_written_before_the_budget_ran_out(shop_config, board, monkeypatch):
    monkeypatch.setattr(RelateAdr, "budget_tokens", 1500)
    gateway = Gateway(tokens=1000)
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES, ADR_DRAFT), RelateAdr()], gateway)
    assert gateway.count("relate.adr") == 2 and len(links(board)) == 2
    assert "stopped early" in run_record(board, "relate.adr", "repo")["error"]


def test_keywords_drop_short_and_filler_words():
    assert keywords("Modules talk through their api package") == {"talk", "package"}


def test_a_draft_close_in_time_to_a_written_decision_can_restate_it(shop_config, board):
    written = adr("0007", "Events between services", "2025-01-10", "Services talk through events.")
    draft = adr("derived-pr-30", "Migrate the shop to the event bus", "2025-01-20",
                "The changes suggest that the team decided to use an event bus.", origin="derived", status="proposed")
    late = adr("derived-pr-40", "Move pricing rules", "2025-09-01",
               "The changes suggest that the team decided to move pricing.", origin="derived", status="proposed")

    def answer(purpose, text, data):
        return {"relation": {"choice": "same_decision", "confidence": 0.7}}

    gateway = Gateway(answer=answer)
    run_thinkers(shop_config, board, [Decisions(written, draft, late), RelateAdr()], gateway)
    # no shared module, no shared title word: only the ten days between them make 0007 and the draft a pair
    assert gateway.count("relate.adr") == 1
    assert "same_decision" in gateway.calls[0]["questions"]["relation"]["criteria"]
    (relation,) = board.outgoing(decision(board, "derived-pr-30").id, "relates_to")
    assert (relation.dst, relation.selector, relation.confidence) == (decision(board, "0007").id, "same decision", 0.7)
    # the answer is stated again in the next run, with its selector, and nothing is asked
    run_thinkers(shop_config, board, [Decisions(written, draft, late, ADR_API), RelateAdr()], gateway)
    assert gateway.count("relate.adr") == 1
    assert board.outgoing(decision(board, "derived-pr-30").id, "relates_to")[0].selector == "same decision"


def test_two_written_decisions_cannot_restate_each_other(shop_config, board):
    def answer(purpose, text, data):
        return {"relation": {"choice": "same_decision", "confidence": 0.7}}

    gateway = Gateway(answer=answer)
    run_thinkers(shop_config, board, [Decisions(ADR_BILLING, ADR_INVOICES), RelateAdr()], gateway)
    assert "same_decision" not in gateway.calls[0]["questions"]["relation"]["criteria"]
    assert links(board) == [] and "is not one of the options" in run_record(board, "relate.adr", "repo")["rejected"][0]["reason"]


def test_with_many_drafts_the_pairs_of_the_same_module_and_period_come_first(shop_config, board):
    def draft(number, date, title):
        return adr(f"derived-pr-{number}", title, date, "The changes suggest that the team decided this.", ("billing",),
                   origin="derived", status="proposed")

    old = draft(1, "2023-02-01", "Move invoices to a queue")
    twin = draft(2, "2023-03-01", "Send invoices through a queue")
    late = draft(3, "2025-06-01", "Cache the price list")
    shop_config.limits["relate_max_pairs"] = 1

    def answer(purpose, text, data):
        return {"relation": {"choice": "same_decision", "confidence": 0.8}}

    gateway = Gateway(answer=answer)
    run_thinkers(shop_config, board, [Decisions(old, twin, late), RelateAdr()], gateway)
    # three pairs share the module. The one dated within 120 days is asked, the two across years are cut
    assert gateway.count("relate.adr") == 1
    asked = json.loads(gateway.calls[0]["text"])
    assert (asked["older"]["adr"], asked["newer"]["adr"]) == ("derived-pr-1", "derived-pr-2")
    # two drafts can state the same decision: the same choice came from two occasions
    assert "same_decision" in gateway.calls[0]["questions"]["relation"]["criteria"]
    (relation,) = board.outgoing(decision(board, "derived-pr-2").id, "relates_to")
    assert (relation.dst, relation.selector) == (decision(board, "derived-pr-1").id, "same decision")


def test_a_draft_that_continues_a_decision_forms_the_first_pair_with_it():
    def note(adr_id, date, title, **more):
        return Note(kind="adr", summary=title, subject=[subject("adr", adr_id), subject("module", "billing")],
                    payload={"adr_id": adr_id, "title": title, "origin": "derived", "date": date, **more},
                    valid_from=f"{date}T00:00:00Z")

    old = note("derived-pr-1", "2020-01-01", "Billing owns invoices")
    twin = note("derived-pr-2", "2024-01-01", "Billing owns invoices and receipts")
    new = note("derived-pr-3", "2024-02-01", "Split tax rules", continues="derived-pr-1")
    # the twin shares a module and title words with the old decision, the new draft only the module and years lie
    # between them: without what the draft says, the limit would cut its pair
    ((older, newer),) = decision_pairs([old, twin, new], limit=1)
    assert (older.payload["adr_id"], newer.payload["adr_id"]) == ("derived-pr-1", "derived-pr-3")
