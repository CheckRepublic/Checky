from checky.board.model import subject
from checky.board.store import Board
from checky.runner.manifest import Thinker, needs
from checky.thinkers.detector_untested import DetectorUntested
from checky.thinkers.evidence_spans import EvidenceSpans
from checky.thinkers.test_map import TestMap
from tests.fixtures.build_fixture import JAVA, TEST
from tests.thinkers.test_test_map import (
    INVOICE,
    ORDER,
    FixtureGraph,
    FixtureSnapshots,
    FixtureSymbols,
    run,
    shop_with_files,
)

TAX = f"{JAVA}/billing/service/TaxCalculator.java"
EXPORT = f"{JAVA}/orders/service/OrderExport.java"


class HotspotMetrics(Thinker):
    id = "stub.hotspots"
    level = 2
    consumes = needs("code.symbols")
    produces = ("metric.value",)

    def run(self, ctx):
        symbols = ctx.one("code.symbols")
        files = ctx.attachment(symbols)["files"]
        scores = {ORDER: 1, INVOICE: 0.95, TAX: 0.8, EXPORT: 0.8}
        tables = {
            "file.hotspot": {path: scores.get(path, 0.1) for path in files},
            "file.churn_12m": {path: 2 for path in files},
            "file.complexity": {path: max(1, data["complexity"]) for path, data in files.items()},
        }
        for metric, values in tables.items():
            rows = {path: value for path, value in values.items() if ctx.repo.role_of(path) == "production"}
            ctx.emit(ctx.note("metric.value", f"File metric {metric}.", [subject("repo", ctx.repo.name)],
                              {"metric": metric, "scope": "file_table", "value": len(rows)},
                              attachment={"rows": rows}), sources=[symbols])


def _thinkers():
    return (FixtureSnapshots(), FixtureSymbols(), FixtureGraph(), TestMap(), HotspotMetrics(), DetectorUntested())


def test_percentile_name_only_and_function_evidence(shop_config, board, tmp_path):
    named = f"{TEST}/billing/service/InvoiceServiceTest.java"
    cfg = shop_with_files(shop_config, tmp_path / "repo", {named: "class InvoiceServiceTest {}\n"})
    runner = run(cfg, board, *_thinkers())
    for frame in runner.frames[1:3]:
        finding, = board.notes("finding.candidate", frames=[frame.key])
        assert finding.finding_key == f"untested_hotspot:{INVOICE}"
        assert finding.subject == [subject("file", INVOICE), subject("module", "billing")]
        assert finding.payload["title"] == "Hotspot without a direct test reference: InvoiceService.java"
        measures = finding.payload["measures"]
        assert measures["hotspot"] == 0.95
        assert measures["referenced_by_name"] == (frame.label == "head")
        assert measures["churn_12m"] == 2
        assert measures["complexity"] > 1
        symbols, = board.notes("code.symbols", frames=[frame.key])
        _, discount = board.attachment(symbols)["files"][INVOICE]["functions"]
        assert finding.payload["locations"] == [{"path": INVOICE, "start": discount["start"], "end": discount["end"],
                                                 "role": "most complex function"}]
        links = board.outgoing(finding.id, "evidence")
        assert {r.selector for r in links} == {INVOICE}
        assert {board.get(r.dst).kind for r in links} == {"code.test_map", "metric.value"}

    replay = Board(tmp_path / "replay.sqlite")
    try:
        run(cfg, replay, *_thinkers())
        assert [n.id for n in board.notes("finding.candidate")] == [n.id for n in replay.notes("finding.candidate")]
    finally:
        replay.close()


def test_percentile_includes_ties_and_cap_keeps_highest(shop_config, board):
    shop_config.ranking["thresholds"]["hotspot_percentile"] = 0.8
    shop_config.limits["max_candidates_per_detector"] = 2
    log = []
    runner = run(shop_config, board, *_thinkers(), EvidenceSpans(), log=log.append)
    for frame in runner.frames[1:3]:
        notes = board.notes("finding.candidate", frames=[frame.key])
        assert {n.finding_key for n in notes} == {f"untested_hotspot:{p}" for p in (INVOICE, TAX)}
        finding = next(n for n in notes if n.payload["files"] == [TAX])
        assert finding.payload["locations"] == [{"path": TAX, "start": 1, "end": 8, "role": ""}]
        relation, = [r for r in board.outgoing(finding.id, "evidence") if board.get(r.dst).kind == "code.span"]
        span = board.get(relation.dst)
        assert span.locator["commit"] == frame.commit
        assert span.payload["start"] == 1 and span.payload["end"] == 8
    assert [line for line in log if "Dropped" in line] == [
        "  detector.untested: Dropped 1 candidates beyond the limit of 2.",
        "  detector.untested: Dropped 1 candidates beyond the limit of 2.",
    ]


def test_percentile_uses_all_rows_before_filtering_references(shop_config, board):
    shop_config.ranking["thresholds"]["hotspot_percentile"] = 1
    run(shop_config, board, *_thinkers())
    assert board.notes("finding.candidate") == []
