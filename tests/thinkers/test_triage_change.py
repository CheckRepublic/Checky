from __future__ import annotations

import json

from checky.llm.gateway import ModelRefused
from checky.thinkers.triage_change import TriageChange

from .model_stubs import Changes, Gateway, run_record, run_thinkers, sources_of


def sorts(board):
    return {n.payload["change_id"]: n.payload["sort"] for n in board.notes("change.triage")}


def test_every_change_gets_one_sort_from_its_title_and_the_start_of_its_text(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, [Changes(decision=True), TriageChange()], gateway)
    assert gateway.count("triage.change") == 5  # one small request per change, also for a lone commit
    # the fake reads the title ("Migrate ..."), and calls a pull request with a text unclear
    assert sorts(board) == {"pr:10": "unclear", "pr:20": "unclear", "pr:5": "none", "commit:0a1b2c3d4e5f": "none",
                            "pr:30": "architecture"}
    note = next(n for n in board.notes("change.triage") if n.payload["change_id"] == "pr:30")
    change = board.get(note.payload["change"])
    assert (note.level, note.frame, note.subject, note.valid_from) == (2, "repo", change.subject, change.valid_from)
    assert sources_of(board, note) == {change.id} and note.payload["confidence"] == 0.8
    assert note.summary == 'Change pr:30 is sorted as "architecture" for the search for architecture decisions.'

    call = next(c for c in gateway.calls if "Migrate" in c["text"])
    state = json.loads(call["text"])
    assert set(state) == {"title", "text", "labels", "files", "modules"}
    assert state["text"].startswith("Migrate the shop to the event bus. Direct calls")  # the start, not the whole text
    question = call["questions"]["sort"]
    assert question["type"] == "choice" and list(question["criteria"]) == ["architecture", "feature", "none", "unclear"]
    for word in ("structure", "technology", "convention", "cross-cutting"):  # the four criteria of an architecture topic
        assert word in question["criteria"]["architecture"]


def test_a_sorted_change_is_not_asked_again_and_a_new_one_is(shop_config, board):
    gateway = Gateway()
    run_thinkers(shop_config, board, [Changes(), TriageChange()], gateway)
    first = {n.id for n in board.notes("change.triage")}
    assert gateway.count("triage.change") == 4
    run_thinkers(shop_config, board, [Changes(extra=True), TriageChange()], gateway)
    assert gateway.count("triage.change") == 5 and first < {n.id for n in board.notes("change.triage")}


def test_an_answer_outside_the_four_sorts_is_refused_and_asked_again_by_the_next_run(shop_config, board):
    def answer(purpose, text, data):
        if "Notify customers" in text:
            return {"sort": {"choice": "refactoring", "confidence": 0.9}}
        if "step 9" in text:
            raise ModelRefused("no usable answer")
        return {"sort": {"choice": "feature", "confidence": 0.7}}

    gateway = Gateway(answer=answer)
    run_thinkers(shop_config, board, [Changes(), TriageChange()], gateway)
    assert sorts(board) == {"pr:10": "feature", "pr:5": "feature"}
    record = run_record(board, "triage.change", "repo")
    assert record["status"] == "partial" and len(record["rejected"]) == 2
    assert "sort.choice is not one of the options" in " ".join(r["reason"] for r in record["rejected"])
    # the next run asks only for the two that are missing
    gateway.answer = None
    run_thinkers(shop_config, board, [Changes(), TriageChange()], gateway)
    assert gateway.count("triage.change") == 6 and len(sorts(board)) == 4
