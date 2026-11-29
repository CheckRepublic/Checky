"""``checky demo-step`` and ``checky demo-reset``: a demo that steps through the real history of its clone."""

from __future__ import annotations

import json
import os
import subprocess

import pytest
import yaml
from typer.testing import CliRunner

from checky.cli import app
from fixtures.build_fixture import build_fixture, fixture_config_dict


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(repo, n):
    file = next(repo.rglob("OrderService.java"))
    file.write_text(file.read_text(encoding="utf-8") + f"\n// line {n}\n", encoding="utf-8")
    date = f"2026-11-2{n}T10:00:00+0000"
    subprocess.run(["git", "-C", str(repo), "commit", "-qam", f"Step {n}"], check=True,
                   env={**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date})


@pytest.fixture()
def demo(tmp_path, monkeypatch):
    """The example repository with three more commits, and a demo of it two commits behind main."""
    repo = build_fixture(tmp_path)
    for n in (1, 2, 3):
        commit(repo, n)
    git(repo, "branch", "demo", "main~2")
    data = fixture_config_dict(repo, tmp_path / "github-cache")
    data["name"], data["default_ref"], data["demo_upstream"] = "shop-demo", "demo", "main"
    data["snapshots"] = [{**s, "ref": "demo"} if s.get("ref") == "main" else s for s in data["snapshots"]]
    repo_file = tmp_path / "shop-demo.yaml"
    repo_file.write_text(yaml.safe_dump(data), encoding="utf-8")
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    return {"repo": repo, "file": repo_file, "data": data, "results": tmp_path / "results", "tmp": tmp_path}


def invoke(*args):
    return CliRunner().invoke(app, [*args, "--llm", "fake"])


def test_a_step_moves_the_demo_one_commit_and_runs_a_round(demo):
    before = git(demo["repo"], "rev-parse", "demo")
    result = invoke("demo-step", str(demo["file"]), "--results", str(demo["results"]))
    assert result.exit_code == 0, result.output
    assert git(demo["repo"], "rev-parse", "demo") == git(demo["repo"], "rev-parse", "main~1")
    assert git(demo["repo"], "rev-parse", "demo~1") == before
    assert "Step 2" in result.output and "1 more commits until main" in result.output
    manifest = json.loads((demo["results"] / "shop-demo" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["demo"] is True and [r["source"] for r in manifest["rounds"]] == ["demo"]
    head = next(s for s in manifest["snapshots"] if s["label"] == "head")
    assert head["commit"] == git(demo["repo"], "rev-parse", "demo")
    # one more step reaches main, and a third has nothing to take
    assert invoke("demo-step", str(demo["file"]), "--results", str(demo["results"])).exit_code == 0
    last = invoke("demo-step", str(demo["file"]), "--results", str(demo["results"]))
    assert last.exit_code == 1 and "at main already" in last.output


def test_a_reset_puts_the_demo_back(demo):
    result = invoke("demo-reset", str(demo["file"]), "--behind", "3", "--results", str(demo["results"]))
    assert result.exit_code == 0, result.output
    assert git(demo["repo"], "rev-parse", "demo") == git(demo["repo"], "rev-parse", "main~3")
    assert (demo["results"] / "shop-demo" / "manifest.json").exists()


def test_a_repo_that_is_no_demo_or_has_no_branch_is_refused(demo):
    plain = demo["tmp"] / "shop.yaml"
    plain.write_text(yaml.safe_dump({**demo["data"], "name": "shop", "default_ref": "main", "demo_upstream": None}),
                     encoding="utf-8")
    result = invoke("demo-step", str(plain))
    assert result.exit_code == 1 and "is no demo" in result.output
    git(demo["repo"], "branch", "-D", "demo")
    result = invoke("demo-reset", str(demo["file"]))
    assert result.exit_code == 1 and "has no branch demo" in result.output
