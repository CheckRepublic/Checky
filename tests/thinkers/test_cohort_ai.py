import pytest

from checky.board.model import subject
from checky.board.store import Board
from checky.config import SnapshotConfig
from checky.llm.gateway import FakeGateway
from checky.runner.manifest import Thinker, needs
from checky.runner.runner import Runner
from checky.thinkers.api_surface import ApiSurface
from checky.thinkers.cohort_ai import CohortAi
from checky.thinkers.detector_untested import DetectorUntested
from checky.thinkers.feed_pull_review import FeedPullReview
from checky.thinkers.import_scan import ImportScan
from checky.thinkers.review_depth import ReviewDepth
from checky.thinkers.signal_ai_marker import SignalAiMarker
from checky.thinkers.test_map import TestMap
from tests.thinkers.test_api_surface_routes import FixtureSpec
from tests.thinkers.test_detector_untested import HotspotMetrics
from tests.thinkers.test_signal_ai_marker import FixtureCommits
from tests.thinkers.test_test_map import FixtureGraph, FixtureSnapshots, FixtureSymbols, run


class StructureMetrics(Thinker):
    id = "stub.structure"
    level = 2
    consumes = needs("code.symbols")
    produces = ("metric.value",)

    def run(self, ctx):
        symbols = ctx.one("code.symbols")
        files = [data for path, data in ctx.attachment(symbols)["files"].items()
                 if ctx.repo.role_of(path) == "production"]
        later = ctx.frame.label == "head"
        values = {
            "repo.files": len(files), "repo.loc": sum(data["loc"] for data in files),
            "repo.modules": 8, "repo.module_edges": 8 if later else 7,
            "repo.cross_module_refs": 13 if later else 11, "repo.cycle_count": int(later),
        }
        for metric, value in values.items():
            ctx.emit(ctx.note("metric.value", f"Shop {metric}.", [subject("repo", ctx.repo.name)],
                              {"metric": metric, "scope": "repo", "value": value,
                               "details": {"commit": ctx.frame.commit}}), sources=[symbols])


class FixtureChanges(Thinker):
    id, frame = "stub.changes", "repo"
    consumes = needs("git.commit")
    produces = ("change",)

    def run(self, ctx):
        for note in ctx.inputs("git.commit"):
            item = note.payload
            sha, pr = item["sha"], item["pr_number"]
            change_id = f"pr:{pr}" if pr is not None else f"commit:{sha[:12]}"
            self._emit(ctx, [note], pr, item["author_date"], change_id)

    def _emit(self, ctx, commits, pr, date, change_id):
        paths = {f["path"] for commit in commits for f in commit.payload["files"]}
        modules = sorted({module for path in paths if (module := ctx.repo.module_of(path)[0])})
        ctx.emit(ctx.note("change", f"Shop change {change_id}.", [subject("repo", ctx.repo.name)],
                          {"change_id": change_id, "title": change_id, "pr_number": pr, "merged_at": date,
                           "files": len(paths), "modules": modules, "commits": [n.payload["sha"] for n in commits]},
                          valid_from=date), sources=commits)


def test_reports_shop_periods_cohorts_and_metric_sources(shop_config, board, tmp_path):
    thinkers = (FixtureSnapshots(), FixtureSymbols(), FixtureGraph(), FixtureSpec(), FixtureCommits(), FixtureChanges(),
                HotspotMetrics(), StructureMetrics(), TestMap(), ApiSurface(), DetectorUntested(), ImportScan(),
                SignalAiMarker(), CohortAi())
    runner = run(shop_config, board, *thinkers)
    note, = board.notes("cohort.report")
    assert note.frame == runner.frames[-1].key
    assert note.subject == [subject("repo", "shop")]
    assert note.payload["cutoff"] == "2025-03-01"
    assert note.payload["window_from"] == "2024-01-01"
    assert note.payload["window_to"] == "2026-10-05T10:00:00Z"
    before, after = (note.payload["periods"][period] for period in ("before", "after"))
    assert before["changes"] == 8
    assert after["changes"] == 13
    assert before["changes_per_month"] == pytest.approx(8 * (365.2425 / 12) / 425)
    assert after["changes_per_month"] == pytest.approx(13 * (365.2425 / 12) / (583 + 10 / 24))
    assert before["median_files_per_change"] == after["median_files_per_change"] == 3
    assert before["share_multi_module"] == 5 / 8
    assert after["share_multi_module"] == 9 / 13
    assert before["metrics"]["repo.files"] == 17
    assert after["metrics"]["repo.files"] == 19
    assert before["metrics"]["repo.cycle_count"] == 0
    assert after["metrics"]["repo.cycle_count"] == 1
    assert after["per_1000_files"]["repo.cross_module_refs"] == 13 * 1000 / 19
    assert before["findings_by_detector"] == {"untested_hotspot": 1, "scanner": None}
    assert after["findings_by_detector"] == {"untested_hotspot": 1, "scanner": None}
    assert before["detectors_analysed"] == after["detectors_analysed"] == ["untested_hotspot"]
    assert before["detectors_not_analysed"] == []
    assert after["detectors_not_analysed"] == ["scanner"]

    marked, unmarked, same_period = (note.payload["cohorts"][key]
                                     for key in ("marked", "unmarked", "unmarked_same_period"))
    assert marked == {"n": 4, "share": 4 / 13, "median_files_per_change": 3, "share_multi_module": 1,
                      "share_hotspot": 3 / 4, "rework_share": 0, "rework_eligible": 4,
                      "first_change": "2025-06-16T10:00:00Z", "last_change": "2026-07-06T10:00:00Z"}
    assert unmarked == {"n": 9, "share": 9 / 13, "median_files_per_change": 3, "share_multi_module": 5 / 9,
                        "share_hotspot": 6 / 9, "rework_share": 0, "rework_eligible": 8,
                        "first_change": "2025-04-07T10:00:00Z", "last_change": "2026-10-05T10:00:00Z"}
    assert same_period == {"n": 4, "share": 4 / 13, "median_files_per_change": 3, "share_multi_module": 1,
                           "share_hotspot": 1, "rework_share": 0, "rework_eligible": 4,
                           "first_change": "2025-08-04T10:00:00Z", "last_change": "2026-06-01T10:00:00Z"}
    assert any("not adjusted for time" in text for text in note.payload["caveats"])
    assert "4 changes" in note.summary and "9 had no visible marker" in note.summary
    # no review notes: the report has the keys and the text of before
    assert set(note.payload["cohorts"]) == {"marked", "unmarked", "unmarked_same_period"} and "review" not in note.payload
    assert note.summary == "After the cutoff, 4 changes had a visible AI marker and 9 had no visible marker."
    assert len(note.payload["caveats"]) == 8
    assert any("fewer than 30" in text for text in note.payload["caveats"])
    sources = [board.get(r.dst) for r in board.outgoing(note.id, "derived_from")]
    assert len(sources) == 12
    assert all(s.kind == "metric.value" and s.payload["scope"] == "repo" for s in sources)
    assert {s.frame for s in sources} == {runner.frames[1].key, runner.frames[2].key}

    replay = Board(tmp_path / "replay.sqlite")
    try:
        run(shop_config, replay, *reversed(thinkers))
        for kind in ("code.test_map", "api.surface", "finding.candidate", "change.ai_signal", "cohort.report"):
            assert [n.id for n in board.notes(kind)] == [n.id for n in replay.notes(kind)]
    finally:
        replay.close()


def test_review_cohorts_and_quarters(shop_config, board):
    """Thinly reviewed against reviewed changes after the cutoff, on the base of changes with a review record."""
    run(shop_config, board, FixtureSnapshots(), FixtureSymbols(), FixtureCommits(), FixtureChanges(), HotspotMetrics(),
        StructureMetrics(), FeedPullReview(), ReviewDepth(), CohortAi())
    note, = board.notes("cohort.report")
    cohorts, review = note.payload["cohorts"], note.payload["review"]
    assert cohorts["thin_review"] == {"n": 5, "base": 12, "share": 5 / 12, "median_files_per_change": 3,
                                      "share_multi_module": 1, "share_hotspot": 1, "rework_share": 0,
                                      "rework_eligible": 5, "first_change": "2025-06-16T10:00:00Z",
                                      "last_change": "2026-04-06T10:00:00Z"}
    assert cohorts["reviewed"]["n"] == 7 and cohorts["reviewed"]["base"] == 12
    assert cohorts["reviewed"]["first_change"] == "2025-04-07T10:00:00Z"
    assert cohorts["reviewed"]["last_change"] == "2026-10-05T10:00:00Z"
    assert cohorts["marked"]["n"] + cohorts["unmarked"]["n"] == 13  # the marker groups are unchanged
    # #20 is not in the cache: it has no record and is in neither review group
    assert review["coverage"] == {"changes": 13, "pull_request_changes": 13, "with_record": 12, "bot_pull_requests": 0,
                                  "base": 12, "share_with_record": 12 / 13}
    assert review["rule"] == {"min_lines": 20, "max_approvals": 1, "max_comments_per_100_lines": 0.25}

    quarters = {q["quarter"]: q for q in review["quarters"]}
    assert list(quarters)[0] == "2024-Q1" and list(quarters)[-1] == "2026-Q4" and len(quarters) == 12
    assert quarters["2025-Q2"] == {
        "quarter": "2025-Q2", "from": "2025-04-01T00:00:00Z", "to": "2025-07-01T00:00:00Z", "partial": False,
        "changes": 3, "with_record": 3, "bot_pull_requests": 0, "merged_pull_requests": 3, "changed_lines": 75,
        "review_comments": 9, "review_comments_per_100_lines": 12, "median_minutes_to_merge": 90,
        "share_thin": 1 / 3, "share_self_merged": 0, "share_without_approval": 0}
    q3 = quarters["2026-Q3"]
    assert (q3["changes"], q3["with_record"], q3["changed_lines"], q3["share_self_merged"]) == (3, 2, 211, 0.5)
    last = quarters["2026-Q4"]
    assert last["partial"] and last["to"] == "2026-10-05T10:00:00Z" and last["merged_pull_requests"] == 1
    assert quarters["2024-Q1"]["merged_pull_requests"] == 0 and quarters["2024-Q1"]["share_thin"] is None

    caveats = note.payload["caveats"]
    assert "Review measures describe the review activity GitHub recorded, not what caused it and not its quality." in caveats
    assert any(c.startswith("Inline review comments are not the only form of review") for c in caveats)
    assert any(c.startswith("12 of the 13 changes after the cutoff have a review record.") for c in caveats)
    assert "The last quarter ends at the later snapshot and is partial." in caveats
    assert note.summary.endswith(" 5 of the 12 changes with a review record were thinly reviewed.")


def test_detector_coverage_changes_when_the_writer_finishes_without_findings(shop_config, board):
    class KnowledgeIslands(Thinker):
        id = "stub.detector"
        level = 2
        consumes = needs("repo.snapshot")
        produces = ("finding.candidate",)
        fail_at_head = True

        def run(self, ctx):
            if ctx.frame.label == "head":
                if self.fail_at_head:
                    raise ValueError("missing ownership")
                return
            snapshot = ctx.one("repo.snapshot")
            ctx.emit(ctx.note(
                "finding.candidate", "Shop knowledge island.", [subject("repo", ctx.repo.name)],
                {"detector": "knowledge_island", "category": "change_risk", "title": "Shop knowledge island"},
                finding_key="knowledge_island:shop",
            ), sources=[snapshot])

    detector = KnowledgeIslands()
    thinkers = [FixtureSnapshots(), FixtureSymbols(), StructureMetrics(), detector, CohortAi()]
    runner = Runner(shop_config, board, thinkers=thinkers, gateway=FakeGateway(), log=lambda _: None)
    failed = [r for r in runner.run() if r["status"] != "done"]
    assert [(r["thinker"], r["frame"]) for r in failed] == [(detector.id, "head")]
    report, = board.notes("cohort.report")
    before, after = (report.payload["periods"][key] for key in ("before", "after"))
    assert before["findings_by_detector"] == {"knowledge_island": 1}
    assert after["findings_by_detector"] == {"knowledge_island": None}
    assert after["detectors_analysed"] == after["detectors_not_analysed"] == []

    detector.fail_at_head = False
    run(shop_config, board, *thinkers)
    updated, = board.notes("cohort.report")
    after = updated.payload["periods"]["after"]
    assert after["findings_by_detector"] == {"knowledge_island": 0}
    assert after["detectors_analysed"] == ["knowledge_island"]
    assert after["detectors_not_analysed"] == []


def test_pr_link_and_rework_at_cutoff_and_fourteen_days(shop_config, board):
    class ScheduledChanges(FixtureChanges):
        def run(self, ctx):
            commits = sorted(ctx.inputs("git.commit"), key=lambda n: n.payload["author_date"])[1:7]
            dates = ("2025-02-28", "2025-03-01T00:00:00Z", "2025-02-28T19:00:00-05:00", "2025-03-15",
                     "2025-03-30", "2025-03-30")
            for number, (date, commit) in enumerate(zip(dates, commits, strict=True), 500):
                self._emit(ctx, [commit], number, date, f"pr:{number}")
            self._emit(ctx, commits[:1], 506, "2026-11-01", "pr:506")

    class Pull(Thinker):
        id, type, level, frame = "stub.scheduled_pull", "feeder", 0, "repo"
        produces = ("github.pull_request",)

        def run(self, ctx):
            ctx.emit(ctx.note("github.pull_request", "Shop PR 501.", [subject("pr", "501")],
                              {"number": 501, "title": "Shop PR 501", "body": "Generated by Copilot"},
                              locator={"url": "https://github.com/example/shop/pull/501"}))

    run(shop_config, board, FixtureSnapshots(), FixtureSymbols(), StructureMetrics(), FixtureCommits(),
        ScheduledChanges(), Pull(), SignalAiMarker(), CohortAi())
    note, = board.notes("cohort.report")
    assert note.payload["periods"]["before"]["changes"] == 1
    assert note.payload["periods"]["after"]["changes"] == 5
    assert note.payload["cohorts"]["marked"]["n"] == 1
    assert note.payload["cohorts"]["marked"]["rework_share"] == 1
    assert note.payload["cohorts"]["unmarked"]["n"] == 4
    assert note.payload["cohorts"]["unmarked"]["rework_share"] == 1 / 4
    assert note.payload["cohorts"]["marked"]["share_hotspot"] is None


def test_a_snapshot_without_metrics_gives_a_period_without_metrics_and_a_line_in_the_log(shop_config, board):
    class HeadOnly(StructureMetrics):
        def run(self, ctx):
            if ctx.frame.label == "head":
                super().run(ctx)

    lines: list[str] = []
    run(shop_config, board, FixtureSnapshots(), FixtureSymbols(), HeadOnly(), FixtureCommits(), FixtureChanges(),
        CohortAi(), log=lines.append)
    note, = board.notes("cohort.report")
    before, after = (note.payload["periods"][period] for period in ("before", "after"))
    assert before["changes"] == 8 and set(before["metrics"].values()) == {None}
    assert set(before["per_1000_files"].values()) == {None} and after["metrics"]["repo.files"] == 19
    assert "The snapshot t0 has no repo metrics, so its period states none." in note.payload["caveats"]
    assert any("cohort.ai:" in line and "the snapshot t0 has no repo metrics" in line for line in lines)
    assert len(board.outgoing(note.id, "derived_from")) == 6  # the metrics of head only


def test_empty_change_groups_still_report_snapshot_metrics(shop_config, board):
    run(shop_config, board, FixtureSnapshots(), FixtureSymbols(), StructureMetrics(), CohortAi())
    note, = board.notes("cohort.report")
    assert note.payload["periods"]["after"]["changes_per_month"] == 0
    assert note.payload["cohorts"]["marked"]["n"] == note.payload["cohorts"]["unmarked"]["n"] == 0
    assert note.payload["cohorts"]["marked"]["rework_share"] is None
    assert note.payload["cohorts"]["marked"]["rework_eligible"] == 0
    assert note.payload["cohorts"]["unmarked"]["share"] is None
    assert note.payload["cohorts"]["unmarked"]["first_change"] is None
    assert "unmarked_same_period" not in note.payload["cohorts"]


def test_recent_changes_can_rework_an_eligible_change(shop_config, board):
    class ScheduledChanges(FixtureChanges):
        def run(self, ctx):
            commit = ctx.inputs("git.commit")[0]
            for number, date in enumerate(("2026-09-21T10:00:00Z", "2026-10-05T10:00:00Z"), 700):
                self._emit(ctx, [commit], number, date, f"pr:{number}")

    run(shop_config, board, FixtureSnapshots(), FixtureSymbols(), StructureMetrics(), FixtureCommits(),
        ScheduledChanges(), CohortAi())
    report, = board.notes("cohort.report")
    unmarked = report.payload["cohorts"]["unmarked"]
    assert unmarked["n"] == 2
    assert unmarked["rework_eligible"] == 1
    assert unmarked["rework_share"] == 1


def test_only_the_pair_that_spans_the_cutoff_reports(shop_config, board):
    cfg = shop_config.model_copy(update={
        "snapshots": [*shop_config.snapshots, SnapshotConfig(label="recent", before="2026-10-01")],
        "compare": [["t0", "head"], ["recent", "head"]],
    })
    lines: list[str] = []
    runner = run(cfg, board, FixtureSnapshots(), FixtureSymbols(), StructureMetrics(), CohortAi(), log=lines.append)
    report, = board.notes("cohort.report")
    assert report.frame == next(frame.key for frame in runner.frames if frame.label == "t0..head")
    assert any("recent..head: snapshots do not span the cutoff, no report" in line for line in lines)


def test_a_detector_without_any_finding_at_both_snapshots_counts_as_checked(shop_config, board):
    class Duplicates(Thinker):  # finishes at every snapshot and finds nothing
        id = "detector.duplicates"
        level = 2
        consumes = needs("repo.snapshot")
        produces = ("finding.candidate",)

        def run(self, ctx):
            return

    run(shop_config, board, FixtureSnapshots(), FixtureSymbols(), StructureMetrics(), Duplicates(), CohortAi())
    report, = board.notes("cohort.report")
    for period in ("before", "after"):
        assert report.payload["periods"][period]["findings_by_detector"] == {"duplicates": 0}
        assert report.payload["periods"][period]["detectors_analysed"] == ["duplicates"]


def test_the_detector_table_names_what_the_detectors_write():
    """Every detector name a thinker writes is in the table of cohort.ai, under that thinker."""
    import re
    from pathlib import Path

    from checky.thinkers.cohort_ai import DETECTORS

    files = {"detector.structure": "detector_structure.py", "detector.change": "detector_change.py",
             "detector.disabled": "detector_disabled.py",
             "detector.duplicates": "detector_duplicates.py", "detector.rules": "detector_rules.py",
             "detector.review": "detector_review.py",
             "detector.untested": "detector_untested.py", "import.scan": "import_scan.py"}
    folder = Path(__file__).parents[2] / "src" / "checky" / "thinkers"
    for thinker, name in files.items():
        source = (folder / name).read_text()
        written = set(re.findall(r'Draft\("([\w.]+)"', source)) | set(re.findall(r'"detector": "([\w.]+)"', source))
        assert written == set(DETECTORS[thinker]), thinker
    assert set(files) == set(DETECTORS)
