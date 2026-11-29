"""rank.score: the order follows config/ranking.yaml, is stable, and changes when the numbers change."""

from __future__ import annotations

import pytest

from checky.board.model import subject
from checky.export import top_findings
from checky.runner.manifest import Thinker, needs
from checky.runner.runner import discover
from checky.thinkers.detector_structure import DetectorStructure
from checky.thinkers.feed_git import FeedGit
from checky.thinkers.metric_structure import MetricStructure
from checky.thinkers.rank_score import RankScore
from tests.conftest import requires, run_pipeline
from tests.thinkers.stage2_support import (
    ORDER_EXPORT,
    ORDER_SERVICE,
    STAGE2,
    DriftStub,
    GraphStub,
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
            assert set(p["factors"]) == {"severity", "reach", "activity", "confidence"} and "of" not in p
            assert note.summary.startswith(f"Rank {p['rank']} at {label}: {p['title']}")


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
    # the module cycle leads among the findings of the structure and change detectors; a rule violation
    # (a thinker of build stage 3, severity 1.0) may stand above it
    first = next(n for n in ranked if n.payload["detector"] != "rule_violation")
    assert first.payload["finding_key"] == CYCLE and first.payload["factors"]["severity"] == 0.9
    assert all(n.payload["factors"]["severity"] == 1.0 for n in ranked[:ranked.index(first)])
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


class CandidateStub(Thinker):
    id, level, stage = "t.candidate", 2, 2
    consumes = needs("repo.snapshot")
    produces = ("finding.candidate",)

    def __init__(self, *cases):
        self.cases = cases

    def fingerprint(self, ctx):  # as every writer of findings: the cap is part of the input (docs/adr/0224)
        return [self.cases, ctx.repo.limit("max_candidates_per_detector", 40)]

    def run(self, ctx):
        for label, detector, key, subjects, status in self.cases:
            if label != ctx.frame.label:
                continue
            ctx.emit(ctx.note("finding.candidate", f"Candidate {key}.", subjects,
                              {"commit": ctx.frame.commit, "detector": detector, "category": "architecture",
                               "title": key, "analysis_status": status},
                              finding_key=f"{detector}:{key}"), sources=[ctx.one("repo.snapshot")])


class ActivityStub(Thinker):
    id, level, stage = "t.activity", 2, 2
    consumes = needs("repo.snapshot")
    produces = ("metric.value",)

    def __init__(self, paths):
        self.paths = paths

    def run(self, ctx):
        modules = sorted({module for module in self.paths.values() if module})
        source = ctx.one("repo.snapshot")
        for i, module in enumerate(modules):
            ctx.emit(ctx.note("metric.value", f"Activity of module {module}.", [subject("module", module)],
                              {"metric": "module.churn_12m", "scope": "module", "value": i}), sources=[source])
        latest = sorted(self.paths)[-1]
        ctx.emit(ctx.note("metric.value", "File activity.", [subject("repo", ctx.repo.name)],
                          {"metric": "file.churn_12m", "scope": "file_table", "value": len(self.paths)},
                          attachment={"rows": {p: int(p == latest) for p in sorted(self.paths)}}), sources=[source])


def test_cycle_ranks_every_member_even_when_the_file_list_is_cut(shop_config, tmp_path):
    paths = [f"a/F{i:02}.java" for i in range(40)]
    files = dict.fromkeys(paths, "a")
    edges = [(path, paths[(i + 1) % len(paths)], 1, 0) for i, path in enumerate(paths)]
    board, runner = run_pipeline(shop_config, tmp_path / "rank.sqlite",
                                 thinkers=[FeedGit(), GraphStub(files, edges), ActivityStub(files), MetricStructure(),
                                           DetectorStructure(), RankScore()])
    candidate, = findings(board, runner, "head", "cycle.file").values()
    assert candidate.payload["members"] == paths and len(candidate.payload["files"]) == 30
    assert len(candidate.payload["locations"]) <= 5 and paths[-1] not in candidate.payload["files"]
    ranked, = [n.payload for n in ranking(board, runner, "head") if n.payload["detector"] == "cycle.file"]
    assert ranked["factors"]["activity"] == 1.0
    board.close()


def test_rule_violation_gets_module_reach_and_activity(shop_config, tmp_path):
    files = {"a/A.java": "a", "b/B.java": "b", "c/C.java": "c"}
    subjects = [subject("rule", "no-b-to-c"), subject("module", "b"), subject("module", "c")]
    cases = CandidateStub(("head", "rule_violation", "r|b|c", subjects, "analysed"))
    board, runner = run_pipeline(shop_config, tmp_path / "rank.sqlite",
                                 thinkers=[FeedGit(), GraphStub(files, [("b/B.java", "c/C.java", 1, 0)]),
                                           ActivityStub(files), MetricStructure(), cases, RankScore()])
    ranked, = ranking(board, runner, "head")
    assert ranked.subject == subjects
    assert ranked.payload["basis"] == {"reach": "module.fan_in", "activity": "module.churn_12m"}
    assert ranked.payload["score"] == 1.0 and ranked.payload["missing"] == []
    board.close()


def test_new_since_needs_an_earlier_writer_and_a_detector_count_below_the_cap(shop, tmp_path):
    subjects = [subject("repo", "shop")]
    cases = CandidateStub(
        ("t0", "rule_violation", "older-a", [subject("rule", "a")], "analysed"),
        ("t0", "rule_violation", "older-b", [subject("rule", "b")], "analysed"),
        ("head", "rule_violation", "later-c", [subject("rule", "c")], "analysed"),
        ("head", "new-type", "reported", subjects, "analysed"),
        ("t0", "missing", "unknown", subjects, "not_analysed"),
        ("head", "missing", "reported", subjects, "analysed"),
    )
    head_only = CandidateStub(("head", "scanner", "reported", subjects, "analysed"))
    head_only.id = "t.head-only"
    cfg = config(shop, limits={"max_candidates_per_detector": 2})
    thinkers = [t for t in discover() if t.id in STAGE2] + [DriftStub(), cases, head_only]
    path = tmp_path / "rank.sqlite"
    board, runner = run_pipeline(cfg, path, thinkers=thinkers)
    marked = {n.payload["finding_key"]: n.payload.get("new_since") for n in ranking(board, runner, "head")}
    assert marked["rule_violation:later-c"] is None
    assert marked["scanner:reported"] is None
    assert marked["missing:reported"] is None
    assert marked["new-type:reported"] == "t0"
    briefings = board.notes("briefing", frames=[frame_key(runner, "head")])
    assert briefings and all(n.payload["new_findings"] == sum(bool(v) for v in marked.values()) for n in briefings)
    board.close()

    cfg.limits["max_candidates_per_detector"] = 3
    board, runner = run_pipeline(cfg, path, thinkers=thinkers)
    later, = [n for n in ranking(board, runner, "head") if n.payload["finding_key"] == "rule_violation:later-c"]
    assert later.payload["new_since"] == "t0"
    board.close()


def test_adding_a_lower_rank_does_not_replace_unchanged_ranked_notes(shop_config, tmp_path):
    subjects = [subject("module", "billing")]
    main = ("head", "cycle.module", "billing", subjects, "analysed")
    low = ("head", "duplicates", "billing", subjects, "analysed")
    path = tmp_path / "rank.sqlite"
    thinkers = [t for t in discover() if t.id in STAGE2]
    board, runner = run_pipeline(shop_config, path, thinkers=[*thinkers, CandidateStub(main)])
    first = ranking(board, runner, "head")
    board.close()
    board, runner = run_pipeline(shop_config, path, thinkers=[*thinkers, CandidateStub(main, low)])
    after = ranking(board, runner, "head")
    assert len(after) == len(first) + 1
    assert after[0].id == first[0].id and after[0].payload["rank"] == first[0].payload["rank"]
    board.close()
