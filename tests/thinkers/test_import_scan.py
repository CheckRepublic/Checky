from checky.board.model import subject
from checky.board.store import Board
from checky.runner.manifest import Thinker
from checky.thinkers.feed_scan import MAX_FINDINGS, FeedScan
from checky.thinkers.import_scan import ImportScan
from tests.thinkers.test_feed_scan import report, revision, with_sarif
from tests.thinkers.test_test_map import INVOICE, ORDER, FixtureSnapshots, run


class FixtureScan(Thinker):
    id, type, level, frame = "stub.scan", "feeder", 0, "repo"
    produces = ("scan.finding",)

    def run(self, ctx):
        earlier, head = ctx.snapshot_frames()
        rows = (
            ("Semgrep", "Check-input", "warning", INVOICE, 8, None, None, head),
            ("Semgrep", "Check-input", "error", INVOICE, 10, None, None, head),
            ("Semgrep", "Unverified", "note", INVOICE, 10000, None, None, head),
            ("Trivy", "", "critical", "missing.lock", 3, "sample", "CVE-fixture", head),
            ("Semgrep", "Lower", "note", ORDER, 1, None, None, head),
            ("Semgrep", "Stale", "critical", INVOICE, 1, None, None, earlier),
        )
        for tool, rule, severity, path, line, package, advisory, frame in rows:
            usable = path != "missing.lock" and line != 10000
            ctx.emit(ctx.note("scan.finding", f"{tool} reported {rule or advisory}.",
                              [subject("file", path)] if usable else [subject("repo", ctx.repo.name)],
                              {"tool": tool, "rule_id": rule, "severity": severity, "message": "Fixture result",
                               "path": path if usable else "", "line": line if usable else None,
                               "revision": frame.commit, "package": package, "advisory": advisory},
                              valid_from=frame.date,
                              locator={"commit": frame.commit, "path": path, "start": line, "end": line} if usable else None))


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
    assert semgrep.payload["measures"] == {"severity": "error", "occurrences": 2}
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
    assert any("Dropped 2 candidates" in line for line in log)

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


def test_same_report_at_a_new_head_explains_why_head_was_not_analysed(shop_config, board, tmp_path):
    old = revision(shop_config, "HEAD^")
    file = report(tmp_path, commit=old)
    cfg = with_sarif(shop_config, file)
    snapshots = shop_config.snapshots[-1:]
    previous = cfg.model_copy(update={"snapshots": [snapshots[0].model_copy(update={"commit": old})], "compare": []})
    run(previous, board, FixtureSnapshots(), FeedScan(), ImportScan())
    assert any(n.payload.get("scan_revision") == old for n in board.notes("finding.candidate"))
    run(cfg, board, FixtureSnapshots(), FeedScan(), ImportScan())
    finding, = board.notes("finding.candidate")
    assert finding.payload["analysis_status"] == "not_analysed"
    assert f"scan of {old}, not of head" in finding.summary
    assert f"scan of {old}, not of head" in finding.payload["reason"]
    assert all(n.payload["revision"] == old and (n.locator or {}).get("commit", old) == old
               for n in board.notes("scan.finding"))


def test_unknown_revision_imports_but_never_links_code(shop_config, board, tmp_path):
    file = report(tmp_path)
    cfg = with_sarif(shop_config, file)
    run(cfg, board, FixtureSnapshots(), FeedScan(), ImportScan())
    scans = board.notes("scan.finding")
    findings = board.notes("finding.candidate")
    assert len(scans) == len(findings) == 3
    assert all("revision of the scan unknown" in n.summary and n.locator is None for n in scans)
    assert all("revision of the scan unknown" in n.summary and n.payload["locations"] == []
               and n.subject == [subject("repo", cfg.name)] for n in findings)
    file.with_suffix(".sarif.commit").write_text(revision(shop_config))
    run(cfg, board, FixtureSnapshots(), FeedScan(), ImportScan())
    assert any(n.payload["locations"] for n in board.notes("finding.candidate"))


def test_old_errors_do_not_fill_the_scan_cap_before_a_head_warning(shop_config, board, tmp_path):
    head = revision(shop_config)
    prior = report(tmp_path, {"runs": [{"results": [
        {"ruleId": f"old-{index}", "level": "error"} for index in range(MAX_FINDINGS)
    ]}]}, commit=revision(shop_config, "HEAD^"), name="prior.sarif")
    current = report(tmp_path, {"runs": [{"results": [
        {"ruleId": "at-head", "level": "warning"},
    ]}]}, commit=head[:12], name="current.sarif")
    cfg = with_sarif(shop_config, prior, current)
    run(cfg, board, FixtureSnapshots(), FeedScan(), ImportScan())
    assert len(board.notes("scan.finding")) == MAX_FINDINGS
    finding, = board.notes("finding.candidate")
    assert finding.finding_key == "scanner:unknown|at-head|shop"
    assert finding.payload["scan_revision"] == head
    evidence, = board.outgoing(finding.id, "evidence")
    assert board.get(evidence.dst).payload["rule_id"] == "at-head"
