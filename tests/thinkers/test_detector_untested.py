from checky.board.model import subject
from checky.board.store import Board
from checky.runner.manifest import Thinker, needs
from checky.thinkers.api_surface import ApiSurface
from checky.thinkers.detector_untested import DetectorUntested, _over_http
from checky.thinkers.evidence_spans import EvidenceSpans
from checky.thinkers.test_map import TestMap
from tests.fixtures.build_fixture import JAVA, TEST
from tests.thinkers.test_test_map import (
    INVOICE,
    ORDER,
    RESOURCE,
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
        info = board.attachment(symbols)["files"][INVOICE]
        _, discount = info["functions"]
        # the size of the file as the hotspot states it, next to the keys that other code reads
        assert (measures["non_blank_lines"], measures["functions"], measures["highest_function_complexity"]) == (
            info["loc"], 2, discount["complexity"])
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
        # a file without a function has no most complex one
        assert finding.payload["measures"]["functions"] == 0
        assert "highest_function_complexity" not in finding.payload["measures"]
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


def test_a_hotspot_with_an_endpoint_that_a_test_calls_is_not_reported(shop_config, board, tmp_path):
    shop_config.ranking["thresholds"]["hotspot_percentile"] = 0  # every production file counts as a hotspot
    api_test = f"{TEST}/orders/web/OrderApiTest.java"
    cfg = shop_with_files(shop_config, tmp_path / "repo", {
        api_test: 'class OrderApiTest {\n    void cancels() {\n'
                  '        request.delete("/api/orders/" + order.getId(), HttpStatus.OK);\n    }\n}\n',
    })
    runner = run(cfg, board, *_thinkers(), ApiSurface())
    t0, head = runner.frames[1:3]

    # At t0 the test does not exist yet, and no other test sends a request: the controller is reported, and
    # the summary says that nothing could be compared with its endpoints.
    findings = {n.payload["files"][0]: n for n in board.notes("finding.candidate", frames=[t0.key])}
    finding = findings[RESOURCE]
    assert finding.summary == ("Hotspot without a direct test reference: OrderResource.java; no test file imports it, "
                               "and its 2 endpoints could not be checked, because no call over HTTP was read in any "
                               "test file.")
    assert finding.payload["measures"]["endpoints"] == 2
    # A file without endpoints names the one check that applies, and has no measure about endpoints.
    assert findings[INVOICE].summary == ("Hotspot without a direct test reference: InvoiceService.java; "
                                         "no test file imports it.")
    assert sorted(findings[INVOICE].payload["measures"]) == [
        "churn_12m", "complexity", "functions", "highest_function_complexity", "hotspot", "non_blank_lines",
        "referenced_by_name"]

    # At head one test calls one of the three endpoints. That is a reference, like one import.
    findings = {n.payload["files"][0] for n in board.notes("finding.candidate", frames=[head.key])}
    assert RESOURCE not in findings and ORDER not in findings
    assert INVOICE in findings


def test_the_summary_says_what_the_look_for_calls_over_http_gave():
    def count(total, compared):
        return {"total": total, "compared": compared, "called": 0}

    assert _over_http(None, True) == ""
    assert _over_http(count(2, 2), True) == ", and no call of one of its 2 endpoints over HTTP was found in a test file"
    assert _over_http(count(1, 1), True) == ", and no call of its endpoint over HTTP was found in a test file"
    assert _over_http(count(7, 3), True) == (", and no call over HTTP was found in a test file for the 3 of its 7 "
                                             "endpoints whose path could be compared")
    assert _over_http(count(7, 0), True) == (", and its 7 endpoints could not be checked, because their paths could "
                                             "not be compared")
    assert _over_http(count(1, 0), True) == (", and its endpoint could not be checked, because its path could not be "
                                             "compared")
    # The tests of the snapshot send no request in a form that is read: nothing was compared with any endpoint.
    assert _over_http(count(7, 7), False) == (", and its 7 endpoints could not be checked, because no call over HTTP "
                                              "was read in any test file")


def test_without_an_api_surface_the_finding_names_imports_only(shop_config, board):
    runner = run(shop_config, board, *_thinkers())
    for frame in runner.frames[1:3]:
        finding, = board.notes("finding.candidate", frames=[frame.key])
        assert finding.summary == ("Hotspot without a direct test reference: InvoiceService.java; "
                                   "no test file imports it.")
        assert "endpoints" not in finding.payload["measures"]
