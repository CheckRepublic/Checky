"""feed.ci on the example repository and its cache."""

from __future__ import annotations

import json

from conftest import run_pipeline


def feed(cfg, tmp_path):
    return run_pipeline(cfg, tmp_path / "b.sqlite", only={"feed.ci"})


def test_runs_and_releases(shop_config, shop, tmp_path):
    board, runner = feed(shop_config, tmp_path)
    runs, events = board.notes("ci.run"), board.notes("deploy.event")
    assert len(runs) == 6 and len(events) == 3
    deployment = next(n for n in events if n.payload["type"] == "deployment")
    assert deployment.payload["environment"] == "staging" and deployment.summary.startswith("Deployment to the environment")
    events = [n for n in events if n is not deployment]
    assert [r["status"] for r in runner.report] == ["done"]

    failed = [n for n in runs if n.payload["conclusion"] == "failure"]
    assert len(failed) == 1
    run = failed[0]
    assert run.subject == [{"type": "commit", "ref": run.payload["head_sha"]}]
    assert run.locator["commit"] == run.payload["head_sha"] and run.locator["url"].endswith(f"/runs/{run.payload['run_id']}")
    assert "ended with failure" in run.summary and run.level == 0

    for event in events:
        assert event.payload["type"] == "release" and event.payload["environment"] is None
        assert "production" not in event.summary.lower()
        assert event.summary.startswith("Release ") and event.payload["name"] in event.summary
    assert sorted(n.payload["name"] for n in events) == ["1.0.0", "2.0.0"]


def test_deployment_keeps_its_environment(shop_config, shop, tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    sha = json.loads((shop["cache"] / "runs.jsonl").read_text().splitlines()[0])["head_sha"]
    rows = [{"type": "deployment", "name": "playwright-e2e-tests", "sha": sha, "environment": "playwright-e2e-tests",
             "created_at": "2026-05-01T10:00:00Z", "url": "https://api.github.com/repos/example/shop/deployments/7"},
            {"type": "deployment", "name": "", "sha": "", "created_at": "2026-05-02T10:00:00Z"},
            {"type": "other", "created_at": "2026-05-03T10:00:00Z"}]
    (cache / "deployments.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (cache / "runs.jsonl").write_text(json.dumps({"run_id": 5, "workflow": "ci", "conclusion": "", "head_sha": sha,
                                                  "created_at": "2026-05-01T09:00:00Z"}) + "\n")
    board, runner = feed(shop_config.model_copy(update={"github_cache": str(cache)}), tmp_path)
    events = {n.payload["environment"]: n for n in board.notes("deploy.event")}
    assert set(events) == {"playwright-e2e-tests", None}
    test_env = events["playwright-e2e-tests"]
    assert test_env.payload["type"] == "deployment" and "playwright-e2e-tests" in test_env.summary
    assert "production" not in test_env.summary.lower()
    assert test_env.locator == {"commit": sha, "url": "https://api.github.com/repos/example/shop/deployments/7"}
    assert events[None].subject == [{"type": "repo", "ref": "shop"}]
    assert board.notes("ci.run")[0].payload["conclusion"] == ""  # a run without result is kept
    assert runner.report[0]["rejected"] == 1  # the row of an unknown type


def test_no_cache_emits_nothing(shop_config, tmp_path):
    lines: list[str] = []
    cfg = shop_config.model_copy(update={"github_cache": str(tmp_path / "missing")})
    board, runner = run_pipeline(cfg, tmp_path / "b.sqlite", only={"feed.ci"}, log=lines.append)
    assert board.notes("ci.run") == [] and board.notes("deploy.event") == []
    assert runner.report[0]["status"] == "done"
    assert len([line for line in lines if "feed.ci" in line]) >= 1


def test_same_input_same_ids(shop_config, tmp_path):
    a, _ = run_pipeline(shop_config, tmp_path / "a.sqlite", only={"feed.ci"})
    b, _ = run_pipeline(shop_config, tmp_path / "b.sqlite", only={"feed.ci"})
    assert [n.id for n in a.notes("ci.run")] == [n.id for n in b.notes("ci.run")]
    assert [n.id for n in a.notes("deploy.event")] == [n.id for n in b.notes("deploy.event")]


def test_feed_ci_reads_what_fetch_wrote(tmp_path, shop_config):
    """The cache files of ``checky fetch`` are what feed.ci reads."""
    from checky.commands import fetch
    from thinkers.test_fetch import FakeTransport, routes

    cfg = shop_config.model_copy(update={"github_cache": str(tmp_path / "cache")})
    fetch.run_fetch(cfg, list(fetch.WHAT), "2024-01-01", FakeTransport(routes()), lambda _m: None)
    board, _ = run_pipeline(cfg, tmp_path / "b.sqlite", only={"feed.ci"})
    assert len(board.notes("ci.run")) == 2 and len(board.notes("deploy.event")) == 3
    in_progress = [n for n in board.notes("ci.run") if n.payload["run_id"] == 2][0]
    assert in_progress.payload["conclusion"] == "in_progress"
