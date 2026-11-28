from checky.board.model import subject
from checky.board.store import Board
from checky.runner.manifest import Thinker
from checky.thinkers.import_scan import ImportScan
from tests.thinkers.test_test_map import INVOICE, ORDER, FixtureSnapshots, run


class FixtureScan(Thinker):
    id, type, level, frame = "stub.scan", "feeder", 0, "repo"
    produces = ("scan.finding",)

    def run(self, ctx):
        earlier, head = ctx.snapshot_frames()
        rows = (
            ("Semgrep", "Check-input", "warning", INVOICE, 8, None, None, head),
            ("Semgrep", "Check-input", "error", INVOICE, 10, None, None, head),
            ("Semgrep", "Check-input", "error", INVOICE, 10000, None, None, head),
            ("Trivy", "", "critical", "missing.lock", 3, "sample", "CVE-fixture", head),
            ("Semgrep", "Lower", "note", ORDER, 1, None, None, head),
            ("Semgrep", "Stale", "critical", INVOICE, 1, None, None, earlier),
        )
        for tool, rule, severity, path, line, package, advisory, frame in rows:
            ctx.emit(ctx.note("scan.finding", f"{tool} reported {rule or advisory}.", [subject("file", path)],
                              {"tool": tool, "rule_id": rule, "severity": severity, "message": "Fixture result",
                               "path": path, "line": line, "package": package, "advisory": advisory},
                              valid_from=frame.date, locator={"commit": frame.commit, "path": path, "start": line}))


def test_no_scanner_result_is_marked_not_analysed(shop_config, board):
    runner = run(shop_config, board, FixtureSnapshots(), ImportScan())
    finding, = board.notes("finding.candidate")
    assert finding.frame == runner.frames[2].key
    assert finding.finding_key == "scanner:not_analysed"
    assert finding.payload["title"] == "Security scan: not analysed"
    assert finding.payload["analysis_status"] == "not_analysed"
    assert finding.payload["locations"] == []
    assert finding.subject == [subject("repo", "shop")]
    assert "No scanner result was imported" in finding.summary
    relation, = board.outgoing(finding.id, "derived_from")
    assert board.get(relation.dst).payload["commit"] == runner.frames[2].commit


def test_scan_groups_caps_links_and_replaces_missing_status(shop_config, board, tmp_path):
    shop_config.limits["max_candidates_per_detector"] = 2
    run(shop_config, board, FixtureSnapshots(), ImportScan())
    log = []
    thinkers = (FixtureSnapshots(), FixtureScan(), ImportScan())
    runner = run(shop_config, board, *thinkers, log=log.append)
    notes = {n.finding_key: n for n in board.notes("finding.candidate")}
    semgrep = notes[f"scanner:Semgrep|Check-input|{INVOICE}"]
    trivy = notes["scanner:Trivy|CVE-fixture|sample"]
    assert len(notes) == 2
    assert all(n.frame == runner.frames[2].key for n in notes.values())
    assert semgrep.payload["measures"] == {"severity": "error", "occurrences": 3}
    assert semgrep.payload["locations"] == [
        {"path": INVOICE, "start": 8, "end": 8, "role": "scanner result"},
        {"path": INVOICE, "start": 10, "end": 10, "role": "scanner result"},
    ]
    assert trivy.payload["measures"] == {"severity": "critical", "occurrences": 1}
    assert trivy.payload["locations"] == []
    for n in notes.values():
        links = board.outgoing(n.id, "evidence")
        assert len(links) == n.payload["measures"]["occurrences"]
        assert all(board.get(r.dst).kind == "scan.finding" for r in links)
    assert any("Dropped 1 candidates" in line for line in log)

    replay = Board(tmp_path / "replay.sqlite")
    try:
        run(shop_config, replay, *thinkers)
        assert [n.id for n in notes.values()] == [n.id for n in replay.notes("finding.candidate")]
    finally:
        replay.close()


def test_former_head_is_no_longer_analysed(shop_config, board):
    older_only = shop_config.model_copy(update={"snapshots": shop_config.snapshots[:1]})
    run(older_only, board, FixtureSnapshots(), ImportScan())
    former, = board.notes("finding.candidate")
    run(shop_config, board, FixtureSnapshots(), ImportScan())
    newest, = board.notes("finding.candidate")
    assert newest.frame != former.frame
