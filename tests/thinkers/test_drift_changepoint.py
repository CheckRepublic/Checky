"""drift.changepoint on a hand-built series of steps, and on the example repository."""

from __future__ import annotations

import pytest

from checky.board.model import subject
from checky.board.store import Board
from checky.config import RepoConfig
from checky.runner.manifest import Thinker
from checky.thinkers.drift_changepoint import DriftChangepoint, days_between, pick, step_score
from fixtures.build_fixture import fixture_config_dict
from tests.conftest import run_pipeline

from .model_stubs import root_note, sources_of
from .test_drift_diff import thinkers as drift_thinkers

# pair label -> (type, magnitude, modules). "metric:<name>" is a metric_delta on that metric.
SERIES = {
    "2025-01..t0": [("new_usage", 0.10, ["orders"])],
    "t0..2025-07": [("new_usage", 0.9, ["billing", "orders"]), ("cycle_added", 0.5, ["billing", "orders"]),
                    ("metric:repo.loc", 0.8, []),  # growth is no restructuring
                    ("hotspot_emerging", 0.9, ["orders"]),  # neither is a hotspot
                    ("api_path_unresolved", 0.5, ["orders"]),  # unresolved paths are coverage
                    ("edge_weight", 0.001, ["shared"])],  # below the floor
    "2025-07..2025-10": [("edge_weight", 0.10, ["inventory"])],
    "2025-10..2026-01": [("edge_weight", 0.12, ["inventory"])],
    "2026-01..2026-04": [("api_added", 0.5, ["orders"])],
    "2026-04..2026-07": [("edge_removed", 0.11, ["inventory", "shared"])],
    "2026-07..2026-10": [("new_usage", 0.6, ["notifications", "billing"]), ("metric:repo.module_edges", 0.1, [])],
    "2026-10..head": [("new_usage", 0.15, ["shared"])],
    "t0..head": [("new_usage", 1.0, ["billing", "orders"])],  # a comparison, not a step
}


class Steps(Thinker):
    """Hand-built drift items per pair, as drift.diff would write them."""

    id, type, level, stage, frame, detail = "drift.diff", "feeder", 2, 3, "pair", "all"
    produces = ("module.map", "drift.item")

    def __init__(self, series, failed=()):
        self.series = series
        self.failed = failed

    def fingerprint(self, ctx):
        return [self.series.get(ctx.frame.label), ctx.frame.label in self.failed]

    def run(self, ctx):
        if ctx.frame.label in self.failed:
            raise ValueError("comparison did not finish")
        root = ctx.emit(root_note())
        for index, (kind, magnitude, modules) in enumerate(self.series.get(ctx.frame.label, [])):
            metric = kind.partition(":")[2]
            payload = {"type": "metric_delta" if metric else kind, "title": f"Item {index} of {ctx.frame.label}",
                       "from_commit": ctx.frame.commit_from, "to_commit": ctx.frame.commit, "magnitude": magnitude,
                       "measures": {"metric": metric} if metric else {}, "modules": modules}
            subjects = [subject("module", m) for m in modules] or [subject("repo", ctx.repo.name)]
            ctx.emit(ctx.note("drift.item", f"Item {index} of {ctx.frame.label}.", subjects, payload), sources=[root])


class GraphPresence(Thinker):
    id, type, level, stage, frame, detail = "stub.graph_presence", "feeder", 1, 1, "snapshot", "all"
    produces = ("module.map", "code.dependency_graph")

    def __init__(self, measured):
        self.measured = measured

    def fingerprint(self, ctx):
        return self.measured is None or ctx.frame.label in self.measured

    def run(self, ctx):
        if self.fingerprint(ctx):
            root = ctx.emit(root_note())
            ctx.emit(ctx.note("code.dependency_graph", "Empty dependency graph.", [subject("repo", ctx.repo.name)],
                              {"commit": ctx.frame.commit, "modules": [], "module_edges": []}), sources=[root])


def quarterly(shop, **thresholds) -> RepoConfig:
    data = fixture_config_dict(shop["repo"], shop["cache"])
    data["quarterly_since"] = "2025-01-01"
    data["ranking"]["thresholds"].update(thresholds)
    return RepoConfig.model_validate(data)


def run(cfg, path, series, measured=None, failed=(), **kwargs) -> tuple[Board, object]:
    board, runner = run_pipeline(cfg, path, thinkers=[GraphPresence(measured), Steps(series, failed), DriftChangepoint()],
                                 **kwargs)
    assert [r["frame"] for r in runner.report if r["status"] != "done" or r["rejected"]] == list(failed)
    return board, runner


def by_score(board: Board):
    return sorted(board.notes("drift.changepoint"), key=lambda n: -n.payload["score"])


def test_changepoints_of_a_hand_built_series(shop, tmp_path):
    board, runner = run(quarterly(shop), tmp_path / "board.sqlite", SERIES)
    frames = {f.label: f for f in runner.frames}
    steps = [f for f in runner.frames if f.type == "pair" and f.label != "t0..head"]
    assert len(steps) == 8
    days = {f.label: days_between(f.date_from, f.date) for f in steps}
    assert round(days["t0..2025-07"]) == 126 and round(days["2026-10..head"]) == 28

    first, second = by_score(board)  # 2026-10..head is third, but below twice the median
    step = frames["t0..2025-07"]
    p = first.payload
    assert (p["window_from"], p["window_to"]) == (step.date_from, step.date) == ("2025-02-10T10:00:00Z", "2025-06-16T10:00:00Z")
    assert (p["from_commit"], p["to_commit"]) == (step.commit_from, step.commit)
    assert p["score"] == round(1.4 * 90 / 126, 6) == 1.0  # the two graph items, per quarter
    assert p["modules"] == ["billing", "orders"]
    items = board.get_many(p["items"])
    assert sorted(n.payload["magnitude"] for n in items) == [0.5, 0.9] and {n.frame for n in items} == {step.key}
    assert p["items"][0] == next(n.id for n in items if n.payload["magnitude"] == 0.9)  # largest first
    assert p["title"] == "Large restructuring between t0 and 2025-07: 2 differences in the module graph, most in billing, orders"
    middle = (0.10 * 90 / days["2025-01..t0"] + 0.10) / 2  # the fourth and fifth of eight scores
    assert p["median_score"] == pytest.approx(middle, abs=1e-6) and p["steps"] == 8
    assert first.summary == (
        "Between t0 (2025-02-10) and 2025-07 (2025-06-16) the module graph changed more than in other periods: score "
        f"1.000 per quarter against a median of {middle:.3f} over 8 steps, 2 differences in the module graph, most in "
        "billing, orders.")
    assert first.subject == [subject("repo", "shop"), subject("module", "billing"), subject("module", "orders")]
    assert (first.frame, first.level, first.valid_from) == ("repo", 2, step.date)
    assert sources_of(board, first) == set(p["items"])

    assert second.payload["label_from"] == "2026-07" and second.payload["score"] == round(0.7 * 90 / days["2026-07..2026-10"], 6)
    board.close()


def test_a_short_step_is_not_scaled_up_and_the_limits_come_from_the_configuration(shop, tmp_path):
    series = {**SERIES, "2026-10..head": [("new_usage", 0.3, ["shared"])]}
    board, _ = run(quarterly(shop), tmp_path / "three.sqlite", series)
    third = by_score(board)[2]
    assert third.payload["label_to"] == "head" and third.payload["score"] == 0.3  # 28 days count as they are
    board.close()

    board, _ = run(quarterly(shop, changepoint_top=1), tmp_path / "top.sqlite", series)
    assert [n.payload["label_from"] for n in by_score(board)] == ["t0"]
    board.close()

    board, _ = run(quarterly(shop, changepoint_min_factor=8), tmp_path / "factor.sqlite", series)
    assert [n.payload["label_from"] for n in by_score(board)] == ["t0"]
    board.close()

    # with a floor of 0.2 only three steps have a score, the median is zero and every score above zero is far from it
    board, _ = run(quarterly(shop, drift_light_min_magnitude=0.2), tmp_path / "floor.sqlite", series)
    assert [n.payload["label_from"] for n in by_score(board)] == ["t0", "2026-07", "2026-10"]
    board.close()


@pytest.mark.parametrize("clean_step", [False, True])
def test_only_measured_steps_enter_the_changepoint_baseline(shop, tmp_path, clean_step):
    measured = {"2025-01", "t0", "2026-01", "2026-04"}
    if clean_step:
        measured.add("2025-07")
    lines = []
    series = {"2025-01..t0": [("cycle_merged", 0.0025, ["orders"])],
              "2026-01..2026-04": [("cycle_split", 0.003, ["billing"])]}
    board, _ = run(quarterly(shop, changepoint_min_steps=2), tmp_path / "sparse.sqlite", series, measured, log=lines.append)
    assert board.notes("drift.changepoint") == []
    steps = 3 if clean_step else 2
    median = "0.0023" if clean_step else "0.0026"
    reported = [line.strip() for line in lines if "steps," in line]
    assert reported == [f"drift.changepoint: {steps} steps, 0 changepoints, median score {median}"]
    board.close()


def test_with_few_snapshots_the_key_comparison_is_the_changepoint(shop_config, tmp_path):
    board, runner = run(shop_config, tmp_path / "one.sqlite", {"t0..head": SERIES["t0..2025-07"]})
    (changepoint,) = board.notes("drift.changepoint")
    pair = next(f for f in runner.frames if f.type == "pair")
    days = days_between(pair.date_from, pair.date)
    assert changepoint.payload["score"] == round(1.4 * 90 / days, 6) and changepoint.payload["median_score"] is None
    assert changepoint.summary.startswith("Between t0 (2025-02-10) and head (2026-10-05) the module graph changed with a "
                                          "score of 0.209 per quarter; there are too few snapshots to compare periods")
    board.close()

    board, _ = run(shop_config, tmp_path / "none.sqlite", {"t0..head": [("hotspot_emerging", 0.9, ["orders"])]})
    assert board.notes("drift.changepoint") == []
    board.close()


def test_score_and_pick():
    scores = {"a": 0.1, "b": 1.0, "c": 0.1, "d": 0.4, "e": 0.19}
    assert pick(scores, 2, 3) == ["b", "d"]  # median 0.19: e is third, but not twice the median
    assert pick(scores, 1, 3) == ["b", "d", "e"] and pick(scores, 2, 1) == ["b"]
    assert pick({"a": 0.0, "b": 0.0, "c": 0.0}, 2, 3) == []
    assert pick({"a": 0.5, "b": 0.5, "c": 0.5, "d": 0.5}, 1, 2) == ["a", "b"]  # ties by key
    assert days_between("2025-01-01T00:00:00Z", "2025-01-02T12:00:00Z") == 1.5
    assert step_score([], 100) == 0.0


def test_the_example_repository_has_one_changepoint_with_the_new_cycle(shop, tmp_path):
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    board, _ = run_pipeline(cfg, tmp_path / "a.sqlite", thinkers=[*drift_thinkers(), DriftChangepoint()])
    (changepoint,) = board.notes("drift.changepoint")
    titles = [n.payload["title"] for n in board.get_many(changepoint.payload["items"])]
    assert "New module cycle between billing and orders" in titles and "New usage: billing uses orders" in titles
    assert not [t for t in titles if t.startswith(("Lines of code", "New endpoint", "Emerging hotspot"))]
    assert changepoint.payload["modules"][:2] == ["billing", "orders"]
    again, _ = run_pipeline(cfg, tmp_path / "b.sqlite", thinkers=[DriftChangepoint(), *reversed(drift_thinkers())])
    assert [n.id for n in again.notes("drift.changepoint")] == [changepoint.id]
    board.close()
    again.close()


def test_a_retried_empty_comparison_changes_the_baseline_without_new_items(shop, tmp_path):
    cfg = quarterly(shop, changepoint_min_steps=2)
    path = tmp_path / "retried.sqlite"
    scores = {"2026-10..head": [("new_usage", 0.2, ["orders"])],
              "2026-01..2026-04": [("new_usage", 0.3, ["billing"])]}
    measured = {"t0", "2025-07", "2026-01", "2026-04", "2026-10", "head"}
    failed = ["t0..2025-07"]
    lines = []
    board, _ = run(cfg, path, scores, measured, failed, log=lines.append)
    before = {n.id for n in board.notes("drift.item")}
    assert any("2 steps, 0 changepoints, median score 0.2500" in line for line in lines), lines
    board.close()

    lines.clear()
    board, _ = run(cfg, path, scores, measured, log=lines.append)
    assert {n.id for n in board.notes("drift.item")} == before
    assert any("3 steps, 0 changepoints, median score 0.2000" in line for line in lines), lines
    board.close()


def test_snapshots_counted_back_from_the_head_are_no_steps(shop, tmp_path):
    plain, _ = run(quarterly(shop), tmp_path / "plain.sqlite", SERIES)
    data = quarterly(shop).model_dump()
    data["snapshots"] += [{"label": "d30", "days_before_head": 30}, {"label": "prev", "days_before_head": 0}]
    data["daily_light"] = 13
    data["compare"] = [["t0", "head"], ["d30", "head"], ["prev", "head"]]
    # "d30" lies between two quarter starts. "prev" is the commit of the quarter start 2026-10 in the example, so
    # the step from there to the head is the declared comparison and carries its label
    series = {**SERIES, "d30..head": [("new_usage", 0.9, ["shared"])], "prev..head": SERIES["2026-10..head"]}
    board, runner = run(RepoConfig.model_validate(data), tmp_path / "relative.sqlite", series)
    assert [(f.label, f.key_frame) for f in runner.frames if f.type == "snapshot" and f.relative] == [
        ("d30", True), ("prev", True)]
    assert "2026-10..head" not in {f.label for f in runner.frames}
    # the same steps, the same median, the same changepoints: the notes are equal
    assert [n.id for n in by_score(board)] == [n.id for n in by_score(plain)]
    assert {n.payload["steps"] for n in board.notes("drift.changepoint")} == {8}
    plain.close()
    board.close()

    # with too few snapshots for steps, the comparison with a relative snapshot is not the one changepoint
    data = fixture_config_dict(shop["repo"], shop["cache"])
    data["snapshots"] += [{"label": "prev", "days_before_head": 0}]
    data["compare"] = [["t0", "head"], ["prev", "head"]]
    few = {"t0..head": [("new_usage", 0.2, ["orders"])], "prev..head": [("new_usage", 0.9, ["shared"])]}
    board, _ = run(RepoConfig.model_validate(data), tmp_path / "few.sqlite", few)
    assert [(n.payload["label_from"], n.payload["steps"]) for n in board.notes("drift.changepoint")] == [("t0", 1)]
    board.close()
