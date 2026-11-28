"""feed.scan: SARIF files of third-party scanners."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import run_pipeline

SAMPLE = Path(__file__).parent.parent / "fixtures" / "sample.sarif"


def feed(cfg, tmp_path, name="b.sqlite", log=None):
    return run_pipeline(cfg, tmp_path / name, only={"feed.scan"}, log=log or (lambda _m: None))


def with_sarif(cfg, *paths):
    return cfg.model_copy(update={"sarif": [str(p) for p in paths]})


def revision(cfg, ref="HEAD"):
    return subprocess.check_output(["git", "-C", str(cfg.repo_path()), "rev-parse", ref], text=True).strip()


def report(tmp_path, doc=None, *, commit=None, name="test.sarif"):
    path = tmp_path / name
    path.write_text(json.dumps(doc if doc is not None else json.loads(SAMPLE.read_text())))
    if commit is not None:
        path.with_suffix(".sarif.commit").write_text(f"{commit}\n")
    return path


def test_findings_from_a_sarif_file(shop_config, tmp_path):
    path = report(tmp_path, commit=revision(shop_config))
    board, runner = feed(with_sarif(shop_config, path), tmp_path)
    findings = board.notes("scan.finding")
    assert len(findings) == 3  # the repeated result counts once
    assert [r["status"] for r in runner.report] == ["done"]
    by_rule = {n.payload["rule_id"]: n for n in findings}
    head = runner.frames[-1]

    cve = by_rule["CVE-2026-0001"]
    assert cve.payload["severity"] == "critical" and cve.payload["tool"] == "sample-scanner"
    assert cve.payload["package"] == "log4j@1.2.17" and cve.payload["advisory"] == "CVE-2026-0001"
    assert cve.subject == [{"type": "repo", "ref": "shop"}]
    assert cve.locator is None  # the advisory named a path absent at the scanned commit
    assert cve.payload["revision"] == head.commit
    assert cve.valid_from == head.date and cve.level == 0

    assert by_rule["S101"].payload["severity"] == "high"  # from the default level of the rule
    assert by_rule["S101"].locator == {"path": "server/src/main/java/com/example/shop/orders/service/OrderService.java",
                                       "commit": head.commit, "start": 12, "end": 14}
    assert by_rule["S101"].payload["package"] is None
    assert by_rule["S202"].payload["severity"] == "low" and by_rule["S202"].locator["start"] == 3
    assert "sample-scanner reports S202 (low) in client/app/orders/order.component.ts" in by_rule["S202"].summary


def test_absolute_paths_become_relative_to_the_repo(shop_config, shop, tmp_path):
    doc = json.loads(SAMPLE.read_text())
    for result in doc["runs"][0]["results"]:
        art = result["locations"][0]["physicalLocation"]["artifactLocation"]
        art["uri"] = f"file://{shop['repo'].resolve()}/{art['uri']}"
    file = report(tmp_path, doc, commit=revision(shop_config))
    board, _ = feed(with_sarif(shop_config, file), tmp_path)
    assert sorted(n.payload["path"] for n in board.notes("scan.finding")) == [
        "", "client/app/orders/order.component.ts",
        "server/src/main/java/com/example/shop/orders/service/OrderService.java"]


def test_cap_keeps_the_worst_and_reports_the_rest(shop_config, tmp_path):
    results = [{"ruleId": f"R{i:04d}", "level": "error" if i < 5 else "note", "message": {"text": "m"},
                "locations": [{"physicalLocation": {"artifactLocation": {"uri": f"f{i}.txt"}}}]} for i in range(2005)]
    file = tmp_path / "big.sarif"
    file.write_text(json.dumps({"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "t"}}, "results": results}]}))
    lines: list[str] = []
    board, _ = feed(with_sarif(shop_config, file), tmp_path, log=lines.append)
    kept = board.notes("scan.finding")
    assert len(kept) == 2000
    assert {f"R{i:04d}" for i in range(5)} <= {n.payload["rule_id"] for n in kept}
    assert any("2000 findings" in line and "5 dropped" in line for line in lines)
    again, _ = feed(with_sarif(shop_config, file), tmp_path, "again.sqlite")
    assert [n.id for n in again.notes("scan.finding")] == [n.id for n in kept]  # the same ones are dropped


def test_full_and_short_head_revisions_share_the_cap(shop_config, tmp_path):
    head = revision(shop_config)
    errors = [{"ruleId": f"E{i:04d}", "level": "error", "message": {"text": "error"}} for i in range(1000)]
    warning = {"ruleId": "W0001", "level": "warning", "message": {"text": "warning"}}

    def sarif(results):
        return {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "t"}}, "results": results}]}

    full = report(tmp_path, sarif(errors), commit=head, name="full.sarif")
    short = report(tmp_path, sarif([*errors, warning]), commit=head[:12], name="short.sarif")
    lines: list[str] = []
    board, _ = feed(with_sarif(shop_config, full, short), tmp_path, log=lines.append)
    kept = board.notes("scan.finding")
    assert {n.payload["rule_id"] for n in kept} == {"W0001", *(f"E{i:04d}" for i in range(1000))}
    assert len(kept) == 1001
    assert {n.payload["revision"] for n in kept} == {head}
    assert any("1001 findings" in line and "0 dropped" in line for line in lines)


def test_no_file_emits_nothing(shop_config, tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    lines: list[str] = []
    board, runner = feed(shop_config, tmp_path, log=lines.append)
    assert board.notes("scan.finding") == [] and runner.report[0]["status"] == "done"
    assert len([line for line in lines if "feed.scan" in line and "nothing to feed" in line]) == 1


def test_default_file_in_the_data_folder(shop_config, tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    (tmp_path / "data" / "sarif").mkdir(parents=True)
    shutil.copy(SAMPLE, tmp_path / "data" / "sarif" / "shop.sarif")
    board, _ = feed(shop_config, tmp_path)
    assert len(board.notes("scan.finding")) == 3


def test_a_broken_file_is_recorded(shop_config, tmp_path):
    file = tmp_path / "bad.sarif"
    file.write_text("{not json")
    board, runner = feed(with_sarif(shop_config, file), tmp_path)
    assert board.notes("scan.finding") == [] and runner.report[0]["rejected"] == 1

@pytest.mark.parametrize("mapped", [True, False])
def test_report_commit_and_source_root_win_over_the_sidecar(shop_config, tmp_path, mapped):
    doc = json.loads(SAMPLE.read_text())
    run, = doc["runs"]
    old = revision(shop_config, "HEAD^")
    entry = {"revisionId": old, "repositoryUri": "https://example.com/shop"}
    if mapped:
        entry["mappedTo"] = {"uriBaseId": "%SRCROOT%"}
    run["versionControlProvenance"] = [entry]
    run["originalUriBaseIds"] = {"%SRCROOT%": {"uri": "file:///another/scan%20checkout/"}}
    result = run["results"][1]
    run["results"] = [result]
    art = result["locations"][0]["physicalLocation"]["artifactLocation"]
    art["uri"] = art["uri"].replace("OrderService", "%4FrderService")
    art["uriBaseId"] = "%SRCROOT%"
    file = report(tmp_path, doc, commit=revision(shop_config))
    board, _ = feed(with_sarif(shop_config, file), tmp_path)
    finding, = board.notes("scan.finding")
    assert finding.payload["revision"] == old
    assert finding.locator["commit"] == old and finding.locator["path"].endswith("/OrderService.java")
    assert finding.locator["start"] == 12 and finding.locator["end"] == 14
    assert f"scan of {old}, not of head" in finding.summary


def test_invalid_range_and_unmapped_absolute_uri_stay_at_repo_level(shop_config, tmp_path):
    doc = json.loads(SAMPLE.read_text())
    run, = doc["runs"]
    run["results"] = [run["results"][1], run["results"][-1]]
    left, right = [row["locations"][0]["physicalLocation"] for row in run["results"]]
    left["region"]["endLine"] = 100000
    right["artifactLocation"]["uri"] = f"file:///foreign/{right['artifactLocation']['uri']}"
    file = report(tmp_path, doc, commit=revision(shop_config))
    board, _ = feed(with_sarif(shop_config, file), tmp_path)
    findings = board.notes("scan.finding")
    assert len(findings) == 2
    assert all(n.locator is None and n.subject == [{"type": "repo", "ref": "shop"}] for n in findings)


def test_id_only_rules_and_passing_results(shop_config, tmp_path):
    doc = json.loads(SAMPLE.read_text())
    run, = doc["runs"]
    failed = run["results"][0]
    del failed["ruleIndex"]
    run["results"] = [failed, {"ruleId": "explicit-pass", "kind": "pass", "level": "error"},
                      {"ruleId": "na", "kind": "notApplicable"}, {"ruleId": "implicit-info", "kind": "informational"},
                      {"ruleId": "explicit-info", "kind": "informational", "level": "note"}]
    file = report(tmp_path, doc)
    board, _ = feed(with_sarif(shop_config, file), tmp_path)
    assert {n.payload["rule_id"]: n.payload["severity"] for n in board.notes("scan.finding")} == {
        "CVE-2026-0001": "critical", "explicit-info": "low",
    }


def test_duplicates_choose_worst_and_break_ties_stably(shop_config, tmp_path):
    entries = [{"ruleId": "R", "properties": {"severity": severity}, "message": {"text": message}}
               for severity, message in [("low", "A"), ("high", "Z"), ("high", "B")]]
    docs = [{"runs": [{"tool": {"driver": {"name": "t"}}, "results": results}]}
            for results in [entries, entries[::-1]]]
    found = []
    for i, doc in enumerate(docs):
        file = report(tmp_path, doc, name=f"{i}.sarif")
        board, _ = feed(with_sarif(shop_config, file), tmp_path, name=f"{i}.sqlite")
        note, = board.notes("scan.finding")
        assert note.payload["severity"] == "high" and note.payload["message"] == "B"
        found.append(note.id)
    assert found[0] == found[1]
