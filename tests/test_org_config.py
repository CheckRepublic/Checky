"""Org files: listed, inline and discovered members, the fallback of ``load_repo``, and reserved names."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from checky.config import (
    OrgConfig,
    OrgError,
    RepoConfig,
    SnapshotConfig,
    load_org,
    load_repo,
    org_cache_path,
    resolve_org,
)
from checky.gitrepo import GitRepo
from checky.runner.runner import resolve_frames

CONFIG = Path(__file__).resolve().parents[1] / "config"


def config_folder(tmp_path: Path, monkeypatch) -> Path:
    """A config folder of its own with the shared files of the real one, and a data folder of its own."""
    folder = tmp_path / "config"
    (folder / "repos").mkdir(parents=True)
    (folder / "orgs").mkdir()
    for name in ("personas.yaml", "ranking.yaml", "models.yaml"):
        shutil.copy(CONFIG / name, folder / name)
    monkeypatch.setenv("CHECKY_CONFIG", str(folder))
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    monkeypatch.delenv("CHECKY_REPOS", raising=False)
    return folder


def write(path: Path, data: dict) -> Path:
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def row(name, full_name=None, **kw):
    return {"name": name, "full_name": full_name or f"acme-corp/{name}", "default_branch": "main",
            "archived": False, "fork": False, "language": "Java", "pushed_at": "2026-11-01T00:00:00Z",
            "private": False, **kw}


def cache(org: str, rows: list[dict]) -> None:
    path = org_cache_path(org)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


@pytest.fixture()
def config(tmp_path, monkeypatch):
    folder = config_folder(tmp_path, monkeypatch)
    write(folder / "repos" / "shop.yaml", {
        "name": "shop", "path": "/somewhere/shop", "github": "Acme-Corp/Shop", "default_ref": "main",
        "snapshots": [{"label": "t0", "before": "2025-03-01"}, {"label": "head", "ref": "main"}]})
    return folder


ACME = {
    "name": "acme", "github": "acme-corp",
    "defaults": {"cutoff": "2025-06-01", "languages": ["java", "typescript"],
                 "source_roots": [{"path": "**/src/main/java", "language": "java"}]},
    "repos": ["shop", {"name": "billing", "github": "acme-corp/billing", "languages": ["java"]}],
}


def test_listed_and_inline_members(config):
    write(config / "orgs" / "acme.yaml", ACME)
    org = load_org("acme")
    assert org.display_name == "acme" and org.discover is None
    members = resolve_org(org)
    assert [(m.name, m.source) for m in members] == [("shop", "file"), ("billing", "inline")]
    # a listed repo file comes as load_repo reads it, the defaults of the org do not reach it
    assert members[0].cfg == load_repo(str(config / "repos" / "shop.yaml"))
    assert members[0].cfg.cutoff == "2025-03-01"
    billing = members[1].cfg
    assert billing.cutoff == "2025-06-01" and billing.languages == ["java"]  # the entry wins over the defaults
    assert billing.source_roots[0].path == "**/src/main/java"
    assert billing.repo_path() == Path(config.parent / "data" / "repos" / "billing")
    assert billing.display_name == "billing" and billing.personas  # the shared personas, as for a repo file
    assert [(s.label, s.before, s.optional) for s in billing.snapshots] == [("t0", "2025-06-01", True), ("head", None, False)]
    assert billing.compare == [["t0", "head"]]


def test_discovered_members_follow_the_filters(config):
    write(config / "orgs" / "acme.yaml", {**ACME, "discover": {"include": ["svc-*", "shop", ".github"],
                                                               "exclude": ["*-archive"], "limit": 2}})
    cache("acme", [row("svc-c"), row("svc-a"), row("svc-old-archive"), row("svc-arch", archived=True),
                   row("svc-fork", fork=True), row("svc-b"), row("other"), row("shop", "acme-corp/shop"),
                   row(".github")])
    lines: list[str] = []
    members = resolve_org(load_org("acme"), lines.append)
    # by name, at most two, and the repo the file lists already (same GitHub name in another case) only once
    assert [(m.name, m.source) for m in members] == [("shop", "file"), ("billing", "inline"),
                                                     ("svc-a", "discovered"), ("svc-b", "discovered")]
    svc = members[2].cfg
    assert svc.github == "acme-corp/svc-a" and svc.default_ref == "origin/main" and svc.cutoff == "2025-06-01"
    assert lines == ["acme: skipped the discovered repo acme-corp/.github, its name cannot be a repo name"]

    write(config / "orgs" / "acme.yaml", {**ACME, "discover": {"archived": True, "forks": True}})
    names = [m.name for m in resolve_org(load_org("acme"))]
    assert {"svc-arch", "svc-fork", "other"} <= set(names) and names.count("shop") == 1


def test_the_same_name_with_another_github_name_is_an_error(config):
    write(config / "orgs" / "acme.yaml", {**ACME, "discover": {}})
    cache("acme", [row("billing", "someone-else/billing")])
    with pytest.raises(OrgError, match="billing.*acme-corp/billing.*someone-else/billing.*discover.exclude"):
        resolve_org(load_org("acme"))
    write(config / "orgs" / "acme.yaml", {**ACME, "repos": ["shop", {"name": "shop", "github": "x/shop"}]})
    with pytest.raises(OrgError, match="listed twice"):
        resolve_org(load_org("acme"))


def test_a_listed_repo_without_a_github_name_keeps_its_name(config):
    # as config/orgs/apache.yaml with discover: kafka.yaml has a path and no github line
    write(config / "repos" / "kafka.yaml", {"name": "kafka", "path": "/somewhere/kafka",
                                            "snapshots": [{"label": "head"}]})
    write(config / "orgs" / "apache.yaml", {"name": "apache", "github": "apache", "discover": {"limit": 1},
                                            "repos": ["kafka", {"name": "lab", "path": "/x/lab"}]})
    cache("apache", [row("kafka", "apache/kafka"), row("lab", "apache/lab"), row("zookeeper", "apache/zookeeper")])
    lines: list[str] = []
    members = resolve_org(load_org("apache"), lines.append)
    # the skipped rows take no place under the limit
    assert [(m.name, m.source, m.cfg.github) for m in members] == [
        ("kafka", "file", None), ("lab", "inline", None), ("zookeeper", "discovered", "apache/zookeeper")]
    assert lines == ["apache: skipped the discovered repo apache/kafka, the listed repo kafka (file) has its name",
                     "apache: skipped the discovered repo apache/lab, the listed repo lab (inline) has its name"]
    assert load_repo("zookeeper").github == "apache/zookeeper"


def test_discovery_without_a_cache_lists_the_explicit_members(config):
    write(config / "orgs" / "acme.yaml", {**ACME, "discover": {}})
    lines: list[str] = []
    assert [m.name for m in resolve_org(load_org("acme"), lines.append)] == ["shop", "billing"]
    assert "run checky org discover" in lines[0]


def test_load_repo_finds_inline_and_discovered_members(config):
    write(config / "orgs" / "acme.yaml", {**ACME, "discover": {}})
    write(config / "orgs" / "beta.yaml", {"name": "beta", "repos": [{"name": "lab", "path": "/x/lab"}]})
    cache("acme", [row("svc-a")])
    assert load_repo("billing").github == "acme-corp/billing"
    assert load_repo("svc-a").default_ref == "origin/main"
    assert load_repo("lab").repo_path() == Path("/x/lab")
    assert load_repo("shop").cutoff == "2025-03-01"  # a repo file is read as before
    with pytest.raises(FileNotFoundError, match="nothing"):
        load_repo("nothing")
    with pytest.raises(FileNotFoundError):
        load_repo(str(config / "repos" / "billing.yaml"))  # a path is never looked up in an org


@pytest.mark.parametrize("broken, error", [
    ("name: [unclosed\n", "ParserError"),  # not YAML
    ("name: Not A Name\n", "ValidationError"),
    ("- a list\n", "ValidationError"),
    ("name: dup\nrepos: [{name: a, path: /a}, {name: a, path: /b}]\n", "OrgError"),
    ("name: gone\nrepos: [no-such-file]\n", "FileNotFoundError"),
])
def test_a_broken_org_file_leaves_load_repo_its_usual_errors(config, broken, error):
    write(config / "orgs" / "acme.yaml", ACME)
    (config / "orgs" / "broken.yaml").write_text(broken, encoding="utf-8")
    with pytest.raises(FileNotFoundError, match=rf"no repo 'typo'.*could not read broken.yaml \({error}\)"):
        load_repo("typo")
    assert load_repo("shop").cutoff == "2025-03-01"  # a repo file does not read the orgs
    assert load_repo("billing").github == "acme-corp/billing"  # nor does another org depend on the broken one


def test_a_cut_off_discovery_cache_is_an_unreadable_org(config):
    write(config / "orgs" / "acme.yaml", {**ACME, "discover": {}})
    path = org_cache_path("acme")
    path.parent.mkdir(parents=True)
    path.write_text('{"name": "svc-a", "full_na', encoding="utf-8")
    with pytest.raises(FileNotFoundError, match=r"acme.yaml \(JSONDecodeError\)"):
        load_repo("typo")


def test_defaults_cannot_set_the_fields_of_one_repo(config):
    with pytest.raises(ValidationError, match="github"):
        OrgConfig.model_validate({"name": "acme", "defaults": {"github": "a/b"}})


@pytest.mark.parametrize("name", ["api", "checky", "login", "logout", "org", "Login"])
def test_reserved_names(name):
    with pytest.raises(ValidationError, match="reserved"):
        RepoConfig.model_validate({"name": name, "path": "/x"})
    with pytest.raises(ValidationError, match="reserved"):
        OrgConfig.model_validate({"name": name})


def test_no_repo_file_uses_a_reserved_name():
    for path in sorted((CONFIG / "repos").glob("*.yaml")):
        load_repo(str(path))


def test_a_repo_younger_than_the_cutoff_has_head_only(shop_config):
    git = GitRepo(shop_config.repo_path())

    def frames(t0_before: str, optional: bool = True) -> list[str]:
        snapshots = [SnapshotConfig(label="t0", before=t0_before, optional=optional), SnapshotConfig(label="head")]
        return [f.label for f in resolve_frames(shop_config.model_copy(update={"snapshots": snapshots}), git)]

    # no t0, so no pair t0..head and no step between snapshots either
    assert frames("2000-01-01") == ["repo", "head"]
    with pytest.raises(ValueError, match="no commit before 2000-01-01"):
        frames("2000-01-01", optional=False)  # a repo file keeps the strict rule
    assert frames("2025-03-01") == ["repo", "t0", "head", "t0..head"]


def test_an_inline_member_with_a_github_name_follows_the_remote(config, tmp_path):
    write(config / "orgs" / "acme.yaml", {**ACME, "repos": [
        {"name": "billing", "github": "acme-corp/billing"}, {"name": "lab", "path": "/x/lab"},
        {"name": "pinned", "github": "acme-corp/pinned", "default_ref": "main"}]})
    refs = {m.name: m.cfg.default_ref for m in resolve_org(load_org("acme"))}
    assert refs == {"billing": "origin/HEAD", "lab": "HEAD", "pinned": "main"}
    write(config / "orgs" / "acme.yaml", {**ACME, "defaults": {"default_ref": "origin/develop"},
                                          "repos": [{"name": "billing", "github": "acme-corp/billing"}]})
    assert resolve_org(load_org("acme"))[0].cfg.default_ref == "origin/develop"  # the defaults of the org win

    # what ensure_clone makes: origin/HEAD resolves in a fresh clone and moves on `git fetch`, HEAD does not
    def git(repo: Path, *args: str) -> str:
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=a", "-c", "user.email=a@example.org", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    remote = tmp_path / "remote"
    remote.mkdir()
    git(remote, "init", "-q", "-b", "trunk")
    git(remote, "commit", "-q", "--allow-empty", "-m", "one")
    subprocess.run(["git", "clone", "-q", str(remote), str(tmp_path / "clone")], check=True)
    clone = GitRepo(tmp_path / "clone")
    first = clone.rev_parse("origin/HEAD")
    assert first == git(remote, "rev-parse", "HEAD")
    git(remote, "commit", "-q", "--allow-empty", "-m", "two")
    clone.fetch()
    assert clone.rev_parse("origin/HEAD") == git(remote, "rev-parse", "HEAD") != first
    assert clone.rev_parse("HEAD") == first
    clone.close()
