"""feed.scan: SARIF files of third-party scanners."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from conftest import run_pipeline

SAMPLE = Path(__file__).parent.parent / "fixtures" / "sample.sarif"


def feed(cfg, tmp_path, name="b.sqlite", log=None):
    return run_pipeline(cfg, tmp_path / name, only={"feed.scan"}, log=log or (lambda _m: None))


def with_sarif(cfg, *paths):
    return cfg.model_copy(update={"sarif": [str(p) for p in paths]})


def test_findings_from_a_sarif_file(shop_config, tmp_path):
    board, runner = feed(with_sarif(shop_config, SAMPLE), tmp_path)
    findings = board.notes("scan.finding")
    assert len(findings) == 3  # the repeated result counts once
    assert [r["status"] for r in runner.report] == ["done"]
    by_rule = {n.payload["rule_id"]: n for n in findings}
    head = runner.frames[-1]

    cve = by_rule["CVE-2026-0001"]
    assert cve.payload["severity"] == "critical" and cve.payload["tool"] == "sample-scanner"
    assert cve.payload["package"] == "log4j@1.2.17" and cve.payload["advisory"] == "CVE-2026-0001"
    assert cve.subject == [{"type": "file", "ref": "server/pom.xml"}]
    assert cve.locator == {"path": "server/pom.xml", "commit": head.commit}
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
    file = tmp_path / "abs.sarif"
    file.write_text(json.dumps(doc))
    board, _ = feed(with_sarif(shop_config, file), tmp_path)
    assert sorted(n.payload["path"] for n in board.notes("scan.finding")) == [
        "client/app/orders/order.component.ts", "server/pom.xml",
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
