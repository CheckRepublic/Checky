"""detector.change on the example repository: hotspot, hidden coupling and knowledge island."""

from __future__ import annotations

from checky.board.model import subject
from checky.runner.manifest import RunContext
from tests.thinkers.stage2_support import (
    BILLING_API,
    INVOICE_SERVICE,
    ORDER_EXPORT,
    ORDER_SERVICE,
    STAGE2,
    STOCK_AUDIT,
    STOCK_REPORT,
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
    assert "churn at percentile 88.8 and complexity at percentile 99.9 among production files" in note.summary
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
    note = findings(board, runner, "head", "knowledge_island")[f"knowledge_island:{ORDER_SERVICE}"]
    measures = note.payload["measures"]
    assert (measures["top_author"], measures["top_commits"], measures["commits"]) == ("Ada Arslan", 14, 16)
    assert measures["top_share"] == 0.875
    assert subject("person", "Ada Arslan") in note.subject and note.subject[0] == subject("file", ORDER_SERVICE)
    assert note.payload["title"] == "Knowledge island OrderService.java: Ada Arslan made 14 of its 16 commits"
    assert f"from 2024-06-03 through {note.valid_from[:10]} (renames are followed), and the file is a hotspot." in note.summary
    assert len(note.payload["locations"]) == 1
    assert len(findings(board, runner, "head", "knowledge_island")) == 1
    assert not findings(board, runner, "t0", "knowledge_island")


def test_an_island_on_an_ownership_note_that_does_not_follow_renames_says_so(shop, tmp_path, monkeypatch):
    # a note as history.churn wrote it before version 1.6.0: its counts are those of the current path
    build = RunContext.note

    def note(self, kind, summary, subject, payload, **fields):
        if kind == "history.ownership":
            payload = {key: value for key, value in payload.items() if key != "follows_renames"}
        return build(self, kind, summary, subject, payload, **fields)

    monkeypatch.setattr(RunContext, "note", note)
    board, runner = run_stage2(config(shop), tmp_path / "b.sqlite", only=STAGE2 - {"briefing.persona", "rank.score"})
    island = findings(board, runner, "head", "knowledge_island")[f"knowledge_island:{ORDER_SERVICE}"]
    assert "at this path (renames are not followed), and the file is a hotspot." in island.summary
    board.close()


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


def test_a_hotspot_counts_the_commits_at_an_earlier_path_and_says_so(shop, tmp_path):
    renamed = ORDER_SERVICE.replace("OrderService", "OrderServiceMoved")
    repo = clone_with_commit(shop, tmp_path / "repo", lambda git: git("mv", ORDER_SERVICE, renamed))
    board, runner = run_stage2(config(shop, path=repo), tmp_path / "b.sqlite",
                               only=STAGE2 - {"briefing.persona", "rank.score"})
    note = findings(board, runner, "head", "hotspot")[f"hotspot:{renamed}"]
    # four commits at the earlier path in the twelve months before the new head: the rename changed nothing
    assert note.payload["measures"]["commits_12m"] == 4 and note.payload["measures"]["commits_12m_earlier"] == 4
    assert note.payload["title"].startswith("Hotspot OrderServiceMoved.java: 4 commits in twelve months")
    assert note.summary.endswith("; 4 of the commits were made at an earlier path of the file (renames are followed).")
    # a file that was never renamed says nothing about renames
    plain = findings(board, runner, "t0", "hotspot")[f"hotspot:{ORDER_SERVICE}"]
    assert "commits_12m_earlier" not in plain.payload["measures"] and "renames" not in plain.summary
    board.close()


def test_a_hotspot_without_a_commit_at_an_earlier_path_in_the_twelve_months_says_nothing(shop, tmp_path):
    renamed = INVOICE_SERVICE.replace("InvoiceService", "InvoiceServiceMoved")
    repo = tmp_path / "repo"

    def move_and_edit(git):
        git("mv", INVOICE_SERVICE, renamed)
        with (repo / renamed).open("a") as out:
            out.write("// a line more\n")
        git("add", renamed)

    clone_with_commit(shop, repo, move_and_edit)
    cfg = config(shop, path=repo, ranking={"thresholds": {"hotspot_percentile": 0}})
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite", only=STAGE2 - {"briefing.persona", "rank.score"})
    # the two commits at the earlier path are older than twelve months: the count of the hotspot is the rename alone
    row = board.attachment(one(board, runner, "history.churn", "head"))["files"][renamed]
    assert (row["commits"], row["commits_12m"], row["commits_12m_earlier"]) == (3, 1, 0)
    assert row["earlier_paths"] == [INVOICE_SERVICE]
    note = findings(board, runner, "head", "hotspot")[f"hotspot:{renamed}"]
    assert note.payload["measures"]["commits_12m"] == 1 and "commits_12m_earlier" not in note.payload["measures"]
    assert "earlier path" not in note.summary and "renames" not in note.summary
    board.close()


def test_an_island_follows_a_rename_and_needs_a_year_of_history(shop, tmp_path):
    renamed = ORDER_SERVICE.replace("OrderService", "OrderServiceMoved")
    repo = clone_with_commit(shop, tmp_path / "repo", lambda git: git("mv", ORDER_SERVICE, renamed))
    cfg = config(shop, path=repo, ranking={"thresholds": {
        "hotspot_percentile": 0, "knowledge_island_min_commits": 1, "knowledge_island_top_share": 0.8,
    }})
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite")
    owners = board.attachment(one(board, runner, "history.ownership", "head"))["files"]
    islands = findings(board, runner, "head", "knowledge_island")
    # Dan moved the file a month before head and changed nothing: the file keeps its authors and its age
    assert (owners[renamed]["top_author"], owners[renamed]["top_commits"], owners[renamed]["commits"]) == (
        "Ada Arslan", 14, 16)
    assert owners[renamed]["first_change"] == "2024-06-03T09:00:00Z"
    assert "from 2024-06-03 through 2026-10-20 (renames are followed)" in islands[f"knowledge_island:{renamed}"].summary
    # a file with three months of history is no island, although one author made its only commit
    assert f"hotspot:{STOCK_REPORT}" in findings(board, runner, "head", "hotspot")
    assert owners[STOCK_REPORT]["top_share"] == 1.0 and owners[STOCK_REPORT]["first_change"] == "2026-07-06T10:00:00Z"
    assert f"knowledge_island:{STOCK_REPORT}" not in islands
    board.close()
