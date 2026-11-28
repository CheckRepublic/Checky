"""detector.change on the example repository: hotspot, hidden coupling and knowledge island."""

from __future__ import annotations

from checky.board.model import subject
from tests.thinkers.stage2_support import (
    BILLING_API,
    ORDER_EXPORT,
    ORDER_SERVICE,
    STAGE2,
    STOCK_AUDIT,
    clone_with_commit,
    config,
    findings,
    metric,
    one,
    run_stage2,
)

COUPLING = f"hidden_coupling:{STOCK_AUDIT}|{ORDER_EXPORT}"


def test_hotspot_with_its_most_complex_functions(shop_board):
    board, runner = shop_board
    note = findings(board, runner, "head", "hotspot")[f"hotspot:{ORDER_SERVICE}"]
    p = note.payload
    complexity = board.attachment(metric(board, runner, "head", "file.complexity"))["rows"][ORDER_SERVICE]
    assert p["category"] == "change_risk" and p["files"] == [ORDER_SERVICE] and p["modules"] == ["orders"]
    assert p["measures"] == {"commits_12m": 5, "complexity": complexity, "churn_percentile": 0.8889,
                             "complexity_percentile": 1.0, "hotspot": 0.8889}
    assert p["title"] == f"Hotspot OrderService.java: 5 commits in twelve months, complexity {complexity}"
    assert "its churn percentile is 89 and its complexity percentile is 100 among production files" in note.summary
    assert note.subject == [subject("file", ORDER_SERVICE), subject("module", "orders")]
    functions = board.attachment(one(board, runner, "code.symbols", "head"))["files"][ORDER_SERVICE]["functions"]
    top = sorted(functions, key=lambda f: (-f["complexity"], f["start"]))[:3]
    assert [(loc["start"], loc["end"]) for loc in p["locations"]] == [(f["start"], f["end"]) for f in top]
    assert p["locations"][0]["role"] == f"function {top[0]['name']}, complexity {top[0]['complexity']}"
    evidence = {(r.dst, r.selector) for r in board.outgoing(note.id, "evidence")}
    assert (metric(board, runner, "head", "file.hotspot").id, ORDER_SERVICE) in evidence
    assert (one(board, runner, "history.churn", "head").id, ORDER_SERVICE) in evidence
    assert f"hotspot:{ORDER_SERVICE}" in findings(board, runner, "t0", "hotspot")


def test_knowledge_island_names_the_author(shop_board):
    board, runner = shop_board
    for label, made, total, share in (("t0", 7, 8, 0.875), ("head", 14, 16, 0.875)):
        note = findings(board, runner, label, "knowledge_island")[f"knowledge_island:{ORDER_SERVICE}"]
        measures = note.payload["measures"]
        assert (measures["top_author"], measures["top_commits"], measures["commits"]) == ("Ada Arslan", made, total)
        assert measures["top_share"] == share
        assert subject("person", "Ada Arslan") in note.subject and note.subject[0] == subject("file", ORDER_SERVICE)
        assert note.payload["title"] == f"Knowledge island OrderService.java: Ada Arslan made {made} of its {total} commits"
        assert f"from 2024-01-01 through {note.valid_from[:10]}" in note.summary
        assert len(note.payload["locations"]) == 1
    assert len(findings(board, runner, "head", "knowledge_island")) == 1


def test_hidden_coupling_of_export_and_audit(shop_board):
    board, runner = shop_board
    found = findings(board, runner, "head", "hidden_coupling")
    note = found[COUPLING]
    p = note.payload
    assert p["measures"] == {"shared_commits": 13, "share": 1.0, "max_files_per_commit": 50}
    assert note.summary.endswith("counting only commits with at most 50 files.")
    assert p["files"] == [STOCK_AUDIT, ORDER_EXPORT] and p["modules"] == ["inventory", "orders"]
    assert p["locations"] == [
        {"path": STOCK_AUDIT, "start": 1, "end": 1, "role": "changes together with OrderExport.java"},
        {"path": ORDER_EXPORT, "start": 1, "end": 1, "role": "changes together with StockAudit.java"}]
    assert note.summary.startswith("Hidden coupling: StockAudit.java and OrderExport.java changed together in 13 commits")
    assert (one(board, runner, "history.cochange", "head").id, f"{STOCK_AUDIT}|{ORDER_EXPORT}") in {
        (r.dst, r.selector) for r in board.outgoing(note.id, "evidence")}
    # the export and the order service sit in one folder: not hidden
    assert not any(ORDER_EXPORT in key and ORDER_SERVICE in key for key in found)
    assert COUPLING in findings(board, runner, "t0", "hidden_coupling")


def test_a_reference_between_two_files_is_not_hidden(shop, tmp_path):
    # with one shared commit as the minimum, every pair of the first commit is in the co-change table
    cfg = config(shop, ranking={"thresholds": {"cochange_min_shared": 1}}, limits={"max_candidates_per_detector": 500})
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite", only=STAGE2 - {"briefing.persona", "rank.score"})
    found = findings(board, runner, "t0", "hidden_coupling")
    assert f"hidden_coupling:{BILLING_API}|{STOCK_AUDIT}" in found  # no import between them
    assert f"hidden_coupling:{BILLING_API}|{ORDER_SERVICE}" not in found  # OrderService imports BillingApi
    board.close()


def test_thresholds_come_from_the_ranking(shop, tmp_path):
    cfg = config(shop, ranking={"thresholds": {"knowledge_island_top_share": 0.9, "cochange_min_share": 1.1}})
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite", only=STAGE2 - {"briefing.persona", "rank.score"})
    assert not findings(board, runner, "head", "knowledge_island")
    assert not findings(board, runner, "head", "hidden_coupling")
    assert findings(board, runner, "head", "hotspot")
    board.close()


def test_each_change_finding_names_its_own_sources(shop_board):
    board, runner = shop_board
    expected = {
        "hotspot": {"history.churn", "metric.value", "code.symbols"},
        "hidden_coupling": {"history.cochange", "code.dependency_graph"},
        "knowledge_island": {"history.ownership", "metric.value", "code.symbols"},
    }
    for detector, kinds in expected.items():
        notes = findings(board, runner, "head", detector)
        assert notes
        for note in notes.values():
            assert {board.get(r.dst).kind for r in board.outgoing(note.id, "derived_from")} == kinds


def test_a_rename_does_not_make_its_author_appear_to_own_the_file(shop, tmp_path):
    renamed = ORDER_SERVICE.replace("OrderService", "OrderServiceMoved")
    repo = clone_with_commit(shop, tmp_path / "repo", lambda git: git("mv", ORDER_SERVICE, renamed))
    cfg = config(shop, path=repo, ranking={"thresholds": {
        "hotspot_percentile": 0, "knowledge_island_min_commits": 1, "knowledge_island_top_share": 0.95,
    }})
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite")
    assert f"hotspot:{renamed}" in findings(board, runner, "head", "hotspot")
    assert f"knowledge_island:{renamed}" not in findings(board, runner, "head", "knowledge_island")
    board.close()
