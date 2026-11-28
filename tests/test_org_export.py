"""The org file results/_orgs/<org>.json: its shape, the link between the two example repos, and when it is
written. The shape is the contract with dashboard/src/lib/org.ts, so every level is checked key by key."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from checky.cli import app
from checky.commands import watch
from checky.config import RepoConfig, load_org, resolve_org
from checky.orgexport import MemberOutcome, export_org
from fixtures.build_fixture import STOREFRONT_JAVA, fixture_config_dict, storefront_config_dict
from test_org_config import config_folder, write
from tests.conftest import run_pipeline

TOP = {"org", "display_name", "github", "generated_at", "content_hash", "repos", "totals", "graph"}
REPO = {"name", "display_name", "github", "source", "status", "error", "source_generated_at", "head", "findings",
        "top_findings", "metrics", "trend", "drift", "usage", "links"}
HEAD = {"label", "commit", "date", "frame"}
FINDINGS = {"ranked", "not_analysed", "by_detector", "by_category", "at_cap", "ranking_overridden"}
FINDING = {"id", "key", "rank", "score", "title", "detector", "category", "modules"}
POINT = {"label", "date", "value", "key"}
DRIFT = {"pair", "from_date", "to_date", "totals", "directions"}
USAGE = {"input_tokens", "output_tokens", "cost_usd"}
TOTALS = {"repos", "failed", "ranked", "loc", "cost_usd", "edges"}
GRAPH = {"nodes", "edges", "ambiguous", "unmatched_declared"}
EDGE = {"src", "dst", "kind", "weight", "files", "exact", "package", "test_only", "packages", "consumer_note",
        "provider_note", "consumer_commit", "provider_commit", "samples"}
INDEX_ORG = {"name", "display_name", "github", "repos"}


@pytest.fixture(scope="module")
def acme(shop, storefront, tmp_path_factory):
    """`checky org run` of an org of the two example repos, once for the module. Tests that change the results
    work on a copy of them."""
    root = tmp_path_factory.mktemp("acme")
    with pytest.MonkeyPatch.context() as mp:
        folder = config_folder(root, mp)
        mp.setenv("CHECKY_ENV_FILE", str(root / "no.env"))
        mp.setenv("CHECKY_BOARDS", str(root / "boards"))
        write(folder / "repos" / "shop.yaml", fixture_config_dict(shop["repo"], shop["cache"]))
        write(folder / "repos" / "storefront.yaml", storefront_config_dict(storefront["repo"], storefront["cache"]))
        write(folder / "orgs" / "acme.yaml", {"name": "acme", "display_name": "Acme", "github": "acme-corp",
                                              "repos": ["storefront", "shop"]})
        result = CliRunner().invoke(app, ["org", "run", "acme", "--llm", "fake", "--results", str(root / "results")])
        assert result.exit_code == 0, result.output
        yield SimpleNamespace(root=root, results=root / "results", output=result.output, folder=folder)


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def org_json(results: Path, org: str = "acme") -> dict:
    return read(results / "_orgs" / f"{org}.json")


def copy_results(acme, tmp_path) -> Path:
    out = tmp_path / "results"
    shutil.copytree(acme.results, out)
    return out


def test_the_file_has_exactly_the_shape_of_the_contract(acme):
    data = org_json(acme.results)
    assert set(data) == TOP
    assert (data["org"], data["display_name"], data["github"]) == ("acme", "Acme", "acme-corp")
    assert [r["name"] for r in data["repos"]] == ["shop", "storefront"]  # by name, not in the order of the file
    for repo in data["repos"]:
        assert set(repo) == REPO
        assert repo["status"] == "ok" and repo["error"] is None and repo["source"] == "file"
        assert set(repo["head"]) == HEAD and repo["head"]["label"] == "head"
        assert repo["head"]["frame"] == "snap:" + repo["head"]["commit"][:12]
        assert set(repo["findings"]) == FINDINGS
        assert all(set(f) == FINDING for f in repo["top_findings"])
        assert [f["rank"] for f in repo["top_findings"]] == sorted(f["rank"] for f in repo["top_findings"])
        assert len(repo["top_findings"]) == min(20, repo["findings"]["ranked"])
        assert all(set(series) == {"metric", "points"} for series in repo["trend"])
        assert all(set(point) == POINT for series in repo["trend"] for point in series["points"])
        assert set(repo["drift"]) == DRIFT and repo["drift"]["pair"] == "t0..head"
        assert set(repo["usage"]) == USAGE and set(repo["links"]) == {"depends_on", "used_by"}
        manifest = read(acme.results / repo["name"] / "manifest.json")
        assert repo["source_generated_at"] == manifest["generated_at"]
        assert repo["usage"] == {k: manifest["usage"][k] for k in USAGE}
    assert set(data["totals"]) == TOTALS
    assert set(data["graph"]) == GRAPH
    assert all(set(node) == {"repo", "loc", "findings"} for node in data["graph"]["nodes"])
    assert all(set(edge) == EDGE for edge in data["graph"]["edges"])
    assert all(set(s) == {"file", "line", "name"} for edge in data["graph"]["edges"] for s in edge["samples"])
    shop = data["repos"][0]
    assert shop["findings"]["ranking_overridden"] is True  # the example's repo file has thresholds of its own
    assert data["repos"][1]["findings"]["ranking_overridden"] is False
    assert [s["metric"] for s in shop["trend"]] == ["repo.modules", "repo.module_edges", "repo.cross_module_refs",
                                                    "repo.cycle_count", "repo.loc"]


def test_drift_is_the_manifest_count_of_the_pair_that_ends_at_head(acme):
    for repo in org_json(acme.results)["repos"]:
        manifest = read(acme.results / repo["name"] / "manifest.json")
        pair, = (p for p in manifest["pairs"] if p["to_label"] == "head")
        assert repo["drift"]["totals"] == manifest["drift_totals"][pair["frame"]]
        assert repo["drift"]["directions"] == manifest["drift_directions"][pair["frame"]]


def test_storefront_links_to_the_shop(acme):
    data = org_json(acme.results)
    edge, = data["graph"]["edges"]
    assert (edge["src"], edge["dst"], edge["kind"]) == ("storefront", "shop", "java_import")
    assert (edge["weight"], edge["exact"], edge["package"], edge["files"]) == (4, 3, 1, 3)
    assert edge["samples"][0] == {"file": f"{STOREFRONT_JAVA}/cart/Cart.java", "line": 3,
                                  "name": "com.example.shop.orders.api.OrderApi"}
    assert edge["samples"] == sorted(edge["samples"], key=lambda s: (s["file"], s["line"]))
    shop, front = data["repos"]
    assert edge["consumer_commit"] == front["head"]["commit"] and edge["provider_commit"] == shop["head"]["commit"]
    # both note ids are in the exports of their repos, so a view can link to them
    for repo, note_id in (("storefront", edge["consumer_note"]), ("shop", edge["provider_note"])):
        notes = read(acme.results / repo / "notes" / "code.boundary.json")["notes"]
        assert note_id in {n["id"] for n in notes}
    assert front["links"] == {"depends_on": 1, "used_by": 0} and shop["links"] == {"depends_on": 0, "used_by": 1}
    assert (data["graph"]["ambiguous"], data["graph"]["unmatched_declared"]) == (0, 1)


def test_totals_and_nodes_add_up_the_repos(acme):
    data = org_json(acme.results)
    repos = data["repos"]
    assert data["totals"] == {
        "repos": 2, "failed": 0, "ranked": sum(r["findings"]["ranked"] for r in repos),
        "loc": sum(r["metrics"]["repo.loc"] for r in repos), "cost_usd": 0.0, "edges": 1}
    assert data["graph"]["nodes"] == [{"repo": r["name"], "loc": r["metrics"]["repo.loc"],
                                       "findings": r["findings"]["ranked"]} for r in repos]
    assert all(isinstance(n["loc"], int) for n in data["graph"]["nodes"])


def dashboard_findings(results: Path, repo: str) -> tuple[list[dict], int]:
    """``getFindings(repo)`` of dashboard/src/lib/findings.ts over the export files: the ranked findings of the
    head snapshot in their order, and how many findings there are not analysed."""
    manifest = read(results / repo / "manifest.json")
    snapshots = [s for s in manifest["snapshots"] if s.get("key") is not False]
    head = next((s for s in snapshots if s["label"] == "head"), snapshots[-1])
    notes = {}
    for kind in ("finding.ranked", "finding.candidate"):
        for note in read(results / repo / "notes" / f"{kind}.json")["notes"]:
            notes[note["id"]] = note

    def usable(note):
        return note["current"] and not note.get("payload_omitted")

    def live(note):
        return note["status"] not in ("rejected", "superseded")

    findings, claimed = [], set()
    for note in notes.values():
        if note["kind"] == "finding.ranked" and usable(note) and live(note):
            candidate = notes.get(note["payload"].get("finding"))
            if candidate is not None and candidate["kind"] == "finding.candidate":
                claimed.add(candidate["id"])
            c = candidate["payload"] if candidate is not None and usable(candidate) else {}
            status = note["payload"].get("analysis_status", c.get("analysis_status"))
            findings.append({"id": note["id"], "frame": note["frame"], "rank": note["payload"].get("rank"),
                             "title": note["payload"].get("title") or c.get("title") or note["summary"],
                             "not_analysed": status == "not_analysed"})
    for note in notes.values():
        if note["kind"] == "finding.candidate" and usable(note) and live(note) and note["id"] not in claimed:
            findings.append({"id": note["id"], "frame": note["frame"], "rank": None, "title": "",
                             "not_analysed": note["payload"].get("analysis_status") == "not_analysed"})
    here = [f for f in findings if f["frame"] == head["frame"]]
    ranked = sorted((f for f in here if not f["not_analysed"] and f["rank"] is not None),
                    key=lambda f: (f["rank"], f["title"], f["id"]))
    return ranked, sum(f["not_analysed"] for f in here)


def test_findings_count_as_the_dashboard_counts_them(acme):
    for repo in org_json(acme.results)["repos"]:
        ranked, not_analysed = dashboard_findings(acme.results, repo["name"])
        assert repo["findings"]["ranked"] == len(ranked) > 0
        assert repo["findings"]["not_analysed"] == not_analysed
        assert [f["id"] for f in repo["top_findings"]] == [f["id"] for f in ranked[:20]]
        assert sum(repo["findings"]["by_detector"].values()) == len(ranked)
        assert sum(repo["findings"]["by_category"].values()) == len(ranked)


def test_index_lists_the_org_and_keeps_the_repos(acme, tmp_path):
    results = copy_results(acme, tmp_path)
    index = read(results / "index.json")
    assert [r["name"] for r in index["repos"]] == ["shop", "storefront"]
    org, = index["orgs"]
    assert set(org) == INDEX_ORG
    assert org == {"name": "acme", "display_name": "Acme", "github": "acme-corp", "repos": ["shop", "storefront"]}
    # a repo exported later rewrites "repos" and keeps "orgs"
    result = CliRunner().invoke(app, ["export", "shop", "--results", str(results)])
    assert result.exit_code == 0, result.output
    assert read(results / "index.json") == index


def test_a_second_run_leaves_the_file_alone(acme):
    path = acme.results / "_orgs" / "acme.json"
    before, stat = path.read_bytes(), path.stat()
    result = CliRunner().invoke(app, ["org", "run", "acme", "--llm", "fake", "--results", str(acme.results)])
    assert result.exit_code == 0, result.output
    assert path.read_bytes() == before and path.stat().st_mtime_ns == stat.st_mtime_ns


def test_org_export_writes_the_file_from_the_boards(acme, tmp_path):
    results = copy_results(acme, tmp_path)
    (results / "_orgs" / "acme.json").unlink()
    result = CliRunner().invoke(app, ["org", "export", "acme", "--results", str(results)])
    assert result.exit_code == 0, result.output
    assert "org exported to" in result.output and "runs," not in result.output  # nothing ran
    assert org_json(results)["content_hash"] == org_json(acme.results)["content_hash"]


def test_a_failed_member_has_no_numbers_and_the_others_keep_theirs(acme, tmp_path):
    results = copy_results(acme, tmp_path)
    org = load_org("acme")
    members = resolve_org(org)
    export_org(org, members, [MemberOutcome("storefront", "file", "failed", "RuntimeError: boom")], results)
    data = org_json(results)
    shop, front = data["repos"]
    assert front == {**{k: front[k] for k in ("name", "display_name", "github", "source", "source_generated_at")},
                     "status": "failed", "error": "RuntimeError: boom", "head": None,
                     "findings": {"ranked": 0, "not_analysed": 0, "by_detector": {}, "by_category": {}, "at_cap": [],
                                  "ranking_overridden": False},
                     "top_findings": [], "metrics": {}, "trend": [], "drift": None,
                     "usage": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0},
                     "links": {"depends_on": 0, "used_by": 0}}
    assert shop["status"] == "ok" and shop["findings"]["ranked"] > 0
    assert data["graph"]["edges"] == [] and shop["links"] == {"depends_on": 0, "used_by": 0}
    assert (data["totals"]["failed"], data["totals"]["repos"]) == (1, 2)
    assert data["content_hash"] != org_json(acme.results)["content_hash"]


def test_org_run_writes_the_file_also_when_a_member_fails(acme, tmp_path):
    results = copy_results(acme, tmp_path)
    write(acme.folder / "orgs" / "acme2.yaml", {"name": "acme2", "repos": [
        "shop", "storefront", {"name": "ghost", "path": str(tmp_path / "nowhere")}]})
    result = CliRunner().invoke(app, ["org", "run", "acme2", "--llm", "fake", "--results", str(results)])
    assert result.exit_code == 1, result.output
    data = org_json(results, "acme2")
    assert [(r["name"], r["status"]) for r in data["repos"]] == [("ghost", "failed"), ("shop", "ok"), ("storefront", "ok")]
    assert data["repos"][0]["error"].startswith("FileNotFoundError: no clone in")
    assert data["totals"]["edges"] == 1 and data["totals"]["failed"] == 1
    assert [o["name"] for o in read(results / "index.json")["orgs"]] == ["acme", "acme2"]


def test_a_board_without_a_boundary_note_has_no_links(acme, storefront, tmp_path, monkeypatch):
    """A board analysed before boundary.scan existed, and a member that has no board yet."""
    monkeypatch.setenv("CHECKY_BOARDS", str(tmp_path / "boards"))
    cfg = RepoConfig.model_validate(storefront_config_dict(storefront["repo"], storefront["cache"]))
    board, _runner = run_pipeline(cfg, tmp_path / "boards" / "storefront.sqlite",
                                  only={"feed.git", "feed.config", "parse.treesitter"})
    assert board.notes("code.boundary") == []
    board.close()
    org = load_org("acme")
    export_org(org, resolve_org(org), None, tmp_path / "results")
    data = org_json(tmp_path / "results")
    shop, front = data["repos"]
    assert (shop["status"], shop["head"], shop["error"]) == ("missing", None, None)
    assert front["status"] == "ok" and front["head"]["label"] == "head"
    assert front["links"] == {"depends_on": 0, "used_by": 0} and data["graph"]["edges"] == []
    assert front["source_generated_at"] is None  # no export of the repo in this results folder


def test_the_folder_of_the_org_files_must_be_a_folder(acme, tmp_path):
    (tmp_path / "elsewhere").mkdir()
    results = tmp_path / "results"
    results.mkdir()
    (results / "_orgs").symlink_to(tmp_path / "elsewhere")
    org = load_org("acme")
    with pytest.raises(ValueError, match="not a folder of this export"):
        export_org(org, resolve_org(org), None, results)
    assert list((tmp_path / "elsewhere").iterdir()) == []


def test_a_watch_round_writes_the_org_file(acme, tmp_path, monkeypatch):
    results = tmp_path / "results"
    org_file = acme.folder / "orgs" / "acme.yaml"
    original = org_file.read_text(encoding="utf-8")
    monkeypatch.setattr(watch, "fetch_clone", lambda cfg, say: None)
    monkeypatch.setattr(watch, "fetch_github", lambda cfg, say: None)
    seen = []

    def sleep(_seconds):
        path = results / "_orgs" / "acme.json"
        seen.append((path.stat().st_mtime_ns, [r["name"] for r in org_json(results)["repos"]]))
        if len(seen) == 1:  # the first round exported both repos; then storefront leaves the org
            write(org_file, {"name": "acme", "display_name": "Acme", "github": "acme-corp", "repos": ["shop"]})
        elif len(seen) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(watch, "time", SimpleNamespace(monotonic=lambda: float(len(seen)), sleep=sleep))
    try:
        result = CliRunner().invoke(app, ["watch", "--org", "acme", "--llm", "fake", "--results", str(results)])
    finally:
        org_file.write_text(original, encoding="utf-8")
    assert result.exit_code != 0  # stopped from outside
    first, second, third = seen
    assert first[1] == ["shop", "storefront"] and second[1] == ["shop"]  # a member left: written again
    assert third == second  # nothing changed in the third round: the file stays as it is
    assert org_json(results)["totals"]["edges"] == 0
