"""rank.score: the order follows config/ranking.yaml, is stable, and changes when the numbers change."""

from __future__ import annotations

import pytest

from checky.export import top_findings
from checky.runner.runner import discover
from tests.conftest import requires, run_pipeline
from tests.thinkers.stage2_support import (
    ORDER_EXPORT,
    ORDER_SERVICE,
    STAGE2,
    DriftStub,
    config,
    findings,
    frame_key,
    one,
    ranking,
    run_stage2,
)

CYCLE = "cycle.module:billing|orders"


@pytest.fixture(scope="module")
def plain(shop, tmp_path_factory):
    """Stage 2 without a model and without drift items."""
    board, runner = run_stage2(config(shop), tmp_path_factory.mktemp("rank") / "b.sqlite")
    yield board, runner
    board.close()


def test_one_ranked_note_per_candidate(shop_board):
    board, runner = shop_board
    for label in ("t0", "head"):
        candidates = findings(board, runner, label)
        ranked = ranking(board, runner, label)
        assert [n.payload["rank"] for n in ranked] == list(range(1, len(candidates) + 1))
        assert {n.payload["finding_key"] for n in ranked} == set(candidates)
        for note in ranked:
            candidate = candidates[note.payload["finding_key"]]
            p = note.payload
            assert p["finding"] == candidate.id and note.subject == candidate.subject and note.level == 2
            assert (p["title"], p["detector"]) == (candidate.payload["title"], candidate.payload["detector"])
            assert [r.dst for r in board.outgoing(note.id, "derived_from")] == [candidate.id]
            assert set(p["factors"]) == {"severity", "reach", "activity", "confidence"} and p["of"] == len(ranked)
            assert note.summary.startswith(f"Rank {p['rank']} of {len(ranked)} at {label}: {p['title']}")


def test_score_and_order_follow_the_configuration(shop_board):
    board, runner = shop_board
    settings = runner.settings["ranking"]
    ranked = ranking(board, runner, "head")
    for note in ranked:
        p, f = note.payload, note.payload["factors"]
        assert f["severity"] == settings["severity"].get(p["detector"], settings["default_severity"])
        assert settings["min_factor"] <= f["reach"] <= 1 and settings["min_factor"] <= f["activity"] <= 1
        if p["analysis_status"] == "analysed":
            assert p["score"] == round(f["severity"] * f["reach"] * f["activity"] * f["confidence"], 6)
    order = sorted(ranked, key=lambda n: (n.payload["analysis_status"] != "analysed", -n.payload["score"],
                                          -n.payload["factors"]["severity"], n.payload["finding_key"]))
    assert [n.id for n in order] == [n.id for n in ranked]
    assert ranked[0].payload["finding_key"] == CYCLE and ranked[0].payload["factors"]["severity"] == 0.9
    # equal score and severity: the finding key decides
    ties = [(a, b) for a, b in zip(ranked, ranked[1:], strict=False)
            if a.payload["score"] == b.payload["score"] and a.payload["factors"] == b.payload["factors"]]
    assert ties and all(a.payload["finding_key"] < b.payload["finding_key"] for a, b in ties)


def test_reach_and_activity_come_from_the_tables_the_finding_is_about(shop_board):
    board, runner = shop_board
    by_key = {n.payload["finding_key"]: n.payload for n in ranking(board, runner, "head")}
    cycle = by_key[CYCLE]
    assert cycle["basis"] == {"reach": "module.fan_in", "activity": "module.churn_12m"} and not cycle["missing"]
    hotspot = by_key[f"hotspot:{ORDER_SERVICE}"]
    assert hotspot["basis"] == {"reach": "file.reach", "activity": "file.churn_12m"}
    assert hotspot["factors"]["activity"] == 0.8889  # the percentile of its five commits
    # nothing depends on the export: its reach is the floor, not zero
    coupling = next(p for key, p in by_key.items() if key.startswith("hidden_coupling") and ORDER_EXPORT in key)
    assert coupling["factors"]["reach"] == runner.settings["ranking"]["min_factor"]


def test_confidence_is_the_share_of_edges_found_through_an_import(shop_board):
    board, runner = shop_board
    by_key = {n.payload["finding_key"]: n.payload for n in ranking(board, runner, "head")}
    graph = one(board, runner, "code.dependency_graph", "head")
    att = board.attachment(graph)
    hub = by_key["hub:orders"]
    edges = [flag for s, d, _line, flag in att["edges"]
             if "orders" in (att["modules"][att["file_module"][s]], att["modules"][att["file_module"][d]])
             and att["file_module"][s] != att["file_module"][d]]
    assert 0 < sum(edges) < len(edges)  # the wildcard import of inventory is a heuristic edge
    assert hub["factors"]["confidence"] == round(1 - sum(edges) / len(edges), 4)
    assert by_key[CYCLE]["factors"]["confidence"] == 1.0
    assert by_key[f"hotspot:{ORDER_SERVICE}"]["factors"]["confidence"] == 1.0  # a finding without edges


@requires("import.scan")
def test_a_finding_that_was_not_analysed_has_score_zero_and_comes_last(shop_board):
    board, runner = shop_board
    last = ranking(board, runner, "head")[-1].payload
    assert last["analysis_status"] == "not_analysed" and last["score"] == 0
    # it is about the repo, so reach and activity cannot be computed: the default, with a hint
    assert last["missing"] == ["activity", "reach"]
    assert last["factors"]["reach"] == last["factors"]["activity"] == runner.settings["ranking"]["missing_value"]


def test_two_runs_give_the_same_order(shop, tmp_path, plain):
    board, runner = plain
    again, runner_again = run_stage2(config(shop), tmp_path / "b.sqlite")
    for label in ("t0", "head"):
        first = top_findings(board, frame_key(runner, label), limit=50)
        assert first and first == top_findings(again, frame_key(runner_again, label), limit=50)
        assert [n.id for n in ranking(board, runner, label)] == [n.id for n in ranking(again, runner_again, label)]
    again.close()


def test_a_changed_severity_changes_the_order(shop, tmp_path, plain):
    board, runner = plain
    before = top_findings(board, frame_key(runner, "head"))
    assert before[0] == (1, CYCLE)
    changed = config(shop, ranking={"severity": {"cycle.module": 0.1, "duplicates": 1.0}})
    other, other_runner = run_stage2(changed, tmp_path / "b.sqlite")
    after = top_findings(other, frame_key(other_runner, "head"))
    assert {key for _rank, key in after} == {key for _rank, key in before} and after != before
    assert after[0][1].startswith("duplicates:")
    place = {key: rank for rank, key in after}
    assert place[CYCLE] > 5
    # the candidates are the same notes: only the ranking ran with new numbers
    assert set(findings(other, other_runner, "head")) == set(findings(board, runner, "head"))
    other.close()


def test_new_since_marks_findings_the_earlier_snapshot_did_not_have(shop, tmp_path, plain):
    board, runner = plain
    assert not any("new_since" in n.payload for n in ranking(board, runner, "head"))
    thinkers = [t for t in discover() if t.id in STAGE2] + [DriftStub()]
    other, other_runner = run_pipeline(config(shop), tmp_path / "b.sqlite", thinkers=thinkers)
    marked = {n.payload["finding_key"]: n.payload.get("new_since") for n in ranking(other, other_runner, "head")}
    assert marked[CYCLE] == "t0"
    assert marked[f"hotspot:{ORDER_SERVICE}"] is None  # it was a hotspot at t0 already
    assert sum(1 for value in marked.values() if value) >= 3
    assert not any("new_since" in n.payload for n in ranking(other, other_runner, "t0"))
    # the mark does not change score or order
    scores = {n.payload["finding_key"]: (n.payload["rank"], n.payload["score"]) for n in ranking(board, runner, "head")}
    assert scores == {n.payload["finding_key"]: (n.payload["rank"], n.payload["score"])
                      for n in ranking(other, other_runner, "head")}
    other.close()
