"""Compare real Java route annotations and OpenAPI operations across two commits."""

from __future__ import annotations

import subprocess

from checky.config import RepoConfig
from checky.thinkers.api_surface import ApiSurface
from checky.thinkers.drift_diff import Side, api_items
from checky.thinkers.feed_docs import FeedDocs
from checky.thinkers.feed_git import FeedGit
from fixtures.build_fixture import JAVA, fixture_config_dict
from tests.conftest import run_pipeline

PATH = f"{JAVA}/orders/web/OrderRoutes.java"
BEFORE = """package com.example.shop.orders.web;
import com.example.shop.orders.config.Constants;

@RequestMapping("/")
class OrderRoutes {
    static final String OLD_NAME = "/orders";
    static final String REPORT = "/reports";

    @GetMapping(OLD_NAME) void orders() {}
    @GetMapping(REPORT + "/today") void report() {}
    @GetMapping(Constants.PATH) void shipping() {}
    @GetMapping(ExtraPaths.PATH) void history() {}
    @GetMapping("/cache") void cache() {}
    @GetMapping(computedPath()) void archive() {}
}

@RequestMapping(path = "/system", method = RequestMethod.GET)
class SystemRoutes {
    @RequestMapping("/status") void status() {}
    @RequestMapping(path = "/override", method = {RequestMethod.PATCH, RequestMethod.HEAD}) void override() {}
    @PatchMapping("/shortcut") void shortcut() {}
}

class ExtraPaths {
    static final String PATH = "/history";
}

@RequestMapping("/exact/")
class ExactRoute {
    @GetMapping void exact() {}
}
"""
AFTER = (BEFORE.replace("OLD_NAME", "NEW_NAME").replace('"/reports"', '"/sales"')
         .replace('"/cache"', 'CACHE_PATH').replace('computedPath()', '"/archive"')
         .replace("RequestMethod.GET", "RequestMethod.POST"))


def test_java_constants_root_paths_and_unresolved_drift(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    def write(path, content):
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        git("add", "--", path)

    git("init", "-qb", "main")
    git("config", "user.name", "fixture")
    git("config", "user.email", "fixture@example.org")
    git("config", "commit.gpgsign", "false")
    write(PATH, BEFORE)
    write(f"{JAVA}/orders/config/Constants.java", """package com.example.shop.orders.config;
public class Constants {
    public static final String BASE = "/shipping";
    public static final String PATH = BASE + "/status";
}
""")
    git("commit", "-qm", "Write the first API")
    before = git("rev-parse", "HEAD")
    write(PATH, AFTER)
    write("docs/openapi.yaml", """openapi: 3.1.0
shared: &shared
  get: { operationId: imported }
paths:
  /updates:
    post: { operationId: update }
  /imported:
    <<: *shared
""")
    git("commit", "-qm", "Rename a constant and update the API")
    config = fixture_config_dict(repo, tmp_path / "cache")
    config["snapshots"][0] = {"label": "t0", "commit": before}
    board, runner = run_pipeline(RepoConfig.model_validate(config), tmp_path / "api.sqlite",
                                 thinkers=[FeedGit(), FeedDocs(), ApiSurface()])
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == []
    frames = {f.label: f.key for f in runner.frames}
    old, = board.notes("api.surface", frames=[frames["t0"]])
    new, = board.notes("api.surface", frames=[frames["head"]])
    rows = board.attachment(old)["endpoints"]
    assert {e["path"] for e in rows if not e.get("unresolved_path")} == {
        "/orders", "/reports/today", "/shipping/status", "/history", "/cache", "/exact/", "/system/status", "/system/override", "/system/shortcut"}
    assert {e["method"] for e in rows if e["path"] == "/system/override"} == {"GET", "PATCH", "HEAD"}
    assert {e["method"] for e in rows if e["path"] == "/system/shortcut"} == {"GET", "PATCH"}
    items = api_items(board, Side(api=old), Side(api=new), "Between t0 and head")
    by_title = {i["title"]: i for i in items}
    assert set(by_title) == {
        "Endpoint path not resolved", "Endpoint path changed: GET /reports/today to /sales/today",
        "New endpoint: POST /updates", "New endpoint: GET /imported",
        "Endpoint removed: GET /system/status", "New endpoint: POST /system/status",
        "Endpoint removed: GET /system/override", "New endpoint: POST /system/override",
        "Endpoint removed: GET /system/shortcut", "New endpoint: POST /system/shortcut",
    }
    # report() kept its method and its file, only the constant behind its path changed
    renamed = by_title["Endpoint path changed: GET /reports/today to /sales/today"]
    assert renamed["type"] == "api_path_changed" and renamed["measures"]["handler"] == "report"
    assert renamed["measures"]["path_before"] == "/reports/today" and renamed["measures"]["path"] == "/sales/today"
    unknown = by_title["Endpoint path not resolved"]
    assert unknown["type"] == "api_path_unresolved"
    assert unknown["measures"] == {"count_before": 1, "count_after": 1}
    located = by_title["New endpoint: POST /updates"]
    assert located["measures"]["line"] == 6
    assert located["locations"] == [{"path": "docs/openapi.yaml", "start": 6, "end": 6, "role": "endpoint"}]
    imported = by_title["New endpoint: GET /imported"]
    assert imported["measures"]["line"] is None and "locations" not in imported
    board.close()
