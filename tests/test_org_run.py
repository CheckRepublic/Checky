"""``checky org run``: every member runs as a repo of its own, and one that fails stops none of the others."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from checky.cli import app
from checky.commands import org as org_command
from checky.commands import watch
from checky.config import load_repo
from fixtures.build_fixture import fixture_config_dict
from test_org_config import config_folder, write


@pytest.fixture()
def acme(shop, tmp_path, monkeypatch):
    """An org of the example as a repo file, the example again under another name with the snapshots of the
    org, so its t0 lies before the first commit, and a repo that has no clone and no GitHub name."""
    folder = config_folder(tmp_path, monkeypatch)
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    monkeypatch.setenv("CHECKY_BOARDS", str(tmp_path / "boards"))
    shop_dict = fixture_config_dict(shop["repo"], shop["cache"])
    write(folder / "repos" / "shop.yaml", shop_dict)
    young = {k: v for k, v in shop_dict.items() if k not in ("snapshots", "display_name")}
    write(folder / "orgs" / "acme.yaml", {"name": "acme", "display_name": "Acme", "repos": [
        "shop", {**young, "name": "young-shop", "github": "example/young-shop", "cutoff": "2000-01-01"},
        {"name": "ghost", "path": str(tmp_path / "nowhere")}]})
    return tmp_path


def manifest(results, repo):
    return json.loads((results / repo / "manifest.json").read_text(encoding="utf-8"))


def test_a_failing_member_stops_none_of_the_others(acme):
    results = acme / "results"
    result = CliRunner().invoke(app, ["org", "run", "acme", "--llm", "fake", "--results", str(results)])
    assert result.exit_code == 1, result.output
    assert "acme: 2 ok, 1 failed, 0 missing" in result.output
    assert "ghost: FileNotFoundError: no clone in" in result.output
    assert manifest(results, "shop")["repo"] == "shop"
    young = manifest(results, "young-shop")
    assert young["repo"] == "young-shop"
    assert [s["label"] for s in young["snapshots"]] == ["head"]  # the repo is younger than its cutoff
    assert (acme / "boards" / "shop.sqlite").exists() and (acme / "boards" / "young-shop.sqlite").exists()
    assert not (acme / "boards" / "ghost.sqlite").exists()
    # an inline member is a repo for every other command too
    assert load_repo("young-shop").github == "example/young-shop"
    # the org file is written after the members, with the one that failed
    org = json.loads((results / "_orgs" / "acme.json").read_text(encoding="utf-8"))
    assert [(r["name"], r["source"], r["status"]) for r in org["repos"]] == [
        ("ghost", "inline", "failed"), ("shop", "file", "ok"), ("young-shop", "inline", "ok")]
    assert org["repos"][1]["head"]["label"] == "head" and org["totals"]["failed"] == 1


def test_without_clone_a_missing_member_is_left_out(acme):
    write(acme / "config" / "orgs" / "lone.yaml", {"name": "lone", "repos": [{"name": "ghost", "path": "/no/where"}]})
    result = CliRunner().invoke(app, ["org", "run", "lone", "--llm", "fake", "--no-clone",
                                      "--results", str(acme / "results")])
    assert result.exit_code == 0, result.output
    assert "lone: 0 ok, 0 failed, 1 missing" in result.output
    org = json.loads((acme / "results" / "_orgs" / "lone.json").read_text(encoding="utf-8"))
    assert [(r["name"], r["status"], r["error"]) for r in org["repos"]] == [("ghost", "missing", None)]
    listed = CliRunner().invoke(app, ["org", "list", "acme"])
    assert listed.exit_code == 0
    assert [line.split()[:3] for line in listed.output.splitlines()[1:]] == [
        ["shop", "file", "clone"], ["young-shop", "inline", "clone"], ["ghost", "inline", "no"]]


@pytest.mark.parametrize("flag, fetched", [([], []), (["--fetch"], ["shop"])])
def test_org_run_fetches_the_clones_only_when_asked(acme, monkeypatch, flag, fetched):
    write(acme / "config" / "orgs" / "two.yaml", {"name": "two", "repos": [
        "shop", {"name": "ghost", "path": str(acme / "nowhere")}]})
    calls = []
    monkeypatch.setattr(org_command, "fetch_clone", lambda cfg, say: calls.append(cfg.name))
    result = CliRunner().invoke(app, ["org", "run", "two", "--llm", "fake", "--only", "feed.git", *flag,
                                      "--results", str(acme / "results")])
    assert "two: 1 ok, 1 failed, 0 missing" in result.output, result.output
    assert calls == fetched  # a member without a clone fails before its fetch


def test_an_unknown_org_is_a_clear_error(acme):
    result = CliRunner().invoke(app, ["org", "run", "nobody", "--llm", "fake"])
    assert result.exit_code == 2 and "cannot read the org nobody" in result.output


def test_watch_reads_the_members_of_an_org_every_round(acme, monkeypatch):
    org_file = acme / "config" / "orgs" / "acme.yaml"
    write(org_file, {"name": "acme", "repos": ["shop"]})
    monkeypatch.setattr(watch, "fetch_clone", lambda cfg, say: None)
    monkeypatch.setattr(watch, "fetch_github", lambda cfg, say: None)
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 1:  # a member joins between two rounds, without a restart
            write(org_file, {"name": "acme", "repos": ["shop", {"name": "ghost", "path": str(acme / "nowhere")}]})
        else:
            raise KeyboardInterrupt

    monkeypatch.setattr(watch, "time", SimpleNamespace(monotonic=lambda: float(len(sleeps)), sleep=sleep))
    result = CliRunner().invoke(app, ["watch", "--org", "acme", "--llm", "fake", "--results", str(acme / "results")])
    assert result.exit_code != 0  # stopped from outside
    assert result.output.count("exported to") == 1  # the second round of shop has no new input
    assert result.output.count("ghost: round failed") == 1
    assert (acme / "results" / "shop" / "manifest.json").exists()
    # the second round changed the members, so the org file names the new one as failed
    org = json.loads((acme / "results" / "_orgs" / "acme.json").read_text(encoding="utf-8"))
    assert [(r["name"], r["status"]) for r in org["repos"]] == [("ghost", "failed"), ("shop", "ok")]


def test_watch_needs_a_repo_or_an_org(acme):
    assert CliRunner().invoke(app, ["watch", "--llm", "fake"]).exit_code == 2
