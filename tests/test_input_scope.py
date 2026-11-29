"""What a run reads to decide whether it runs, and which notes are its input (docs/adr/0330)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any, ClassVar

import pytest

from checky.board import store
from checky.config import RepoConfig
from checky.runner.manifest import Consumes, LazyInputs, Thinker, needs, own
from checky.runner.runner import CatalogError, check_catalog
from checky.thinkers.feed_git import FeedGit
from fixtures.build_fixture import fixture_config_dict
from tests.conftest import run_pipeline

# the thinkers of a snapshot whose input is narrowed to their own snapshot and, for history.churn, its history
NARROWED = {"parse.treesitter", "history.churn", "detector.duplicates", "detector.disabled", "api.surface",
            "evidence.spans"}
PIPELINE = NARROWED | {"feed.git", "feed.config", "resolve.imports", "metric.structure", "metric.change",
                       "detector.structure", "detector.change", "rank.score"}


def clone(shop: dict, destination: Path) -> Path:
    subprocess.run(["git", "clone", "-q", str(shop["repo"]), str(destination)], check=True)
    return destination


def commit(repo: Path, message: str, author_date: str, committer_date: str) -> str:
    """One more commit on the checked out branch, with an empty change."""
    env = {**os.environ, "GIT_AUTHOR_DATE": author_date, "GIT_COMMITTER_DATE": committer_date}
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=Dan Demir", "-c", "user.email=dan@example.org",
                    "-c", "commit.gpgsign=false", "commit", "-q", "--allow-empty", "-m", message], check=True, env=env)
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], check=True, capture_output=True,
                          text=True).stdout.strip()


def config(shop: dict, repo: Path) -> RepoConfig:
    return RepoConfig.model_validate(fixture_config_dict(repo, shop["cache"]))


def test_an_idle_round_decodes_no_input_note(shop, tmp_path, monkeypatch):
    cfg = config(shop, shop["repo"])
    board, _runner = run_pipeline(cfg, tmp_path / "b.sqlite", only=PIPELINE)
    board.close()
    decoded, loaded = [], []
    row_to_note, load = store._row_to_note, LazyInputs.__getitem__

    def counting(row: Any) -> Any:
        decoded.append(row["kind"])
        return row_to_note(row)

    def loading(self: LazyInputs, kind: str) -> Any:
        loaded.append(kind)
        return load(self, kind)

    monkeypatch.setattr(store, "_row_to_note", counting)
    monkeypatch.setattr(LazyInputs, "__getitem__", loading)
    again, runner = run_pipeline(cfg, tmp_path / "b.sqlite", only=PIPELINE)
    assert runner.report == []
    # The only input a fingerprint asks for is drift.item, for rank.score, and no thinker here writes it. All
    # that is decoded is what two fingerprints look up themselves: the symbols of a snapshot for
    # detector.change and its dependency graph for rank.score.
    assert set(loaded) == {"drift.item"}
    assert sorted(decoded) == ["code.dependency_graph"] * 2 + ["code.symbols"] * 2
    again.close()


def test_a_new_head_commit_runs_only_the_new_snapshot(shop, tmp_path):
    repo = clone(shop, tmp_path / "repo")
    cfg = config(shop, repo)
    board, runner = run_pipeline(cfg, tmp_path / "b.sqlite", only=PIPELINE)
    ran = {(line["thinker"], line["frame"]) for line in runner.report}
    assert {(t, label) for t in NARROWED for label in ("t0", "head")} <= ran
    t0 = {n.id for n in board.notes() if n.frame == runner.frames[1].key}
    board.close()

    commit(repo, "One more commit", "2026-10-20T10:00:00+0000", "2026-10-20T10:00:00+0000")
    board, runner = run_pipeline(cfg, tmp_path / "b.sqlite", only=PIPELINE)
    again = {(line["thinker"], line["frame"]) for line in runner.report}
    assert {(t, "head") for t in NARROWED} <= again
    # the new head commit and its snapshot note are no input of t0: nothing of t0 runs again
    assert {(t, label) for t, label in again if label == "t0"} == set()
    assert runner.frames[1].label == "t0" and t0 <= {n.id for n in board.notes() if n.frame == runner.frames[1].key}
    board.close()


class Probe(Thinker):
    """Records what its runs see of the snapshot notes and the commit notes."""

    id, level, frame = "t.probe", 1, "snapshot"
    consumes = own("repo.snapshot") + (Consumes("git.commit", optional=True, scope="history"),)
    seen: ClassVar[dict[str, dict[str, Any]]] = {}

    def run(self, ctx: Any) -> None:
        self.seen[ctx.frame.label] = {
            "snapshots": [n.payload["commit"] for n in ctx.inputs("repo.snapshot")],
            "commits": {n.payload["sha"] for n in ctx.inputs("git.commit")},
            "one": ctx.one("repo.snapshot").payload["commit"]}


class PairProbe(Probe):
    id, frame = "t.pair_probe", "pair"
    consumes = own("repo.snapshot") + needs("git.commit")
    seen: ClassVar[dict[str, dict[str, Any]]] = {}

    def run(self, ctx: Any) -> None:
        self.seen[ctx.frame.label] = {"snapshots": sorted(n.payload["commit"] for n in ctx.inputs("repo.snapshot")),
                                      "commits": {n.payload["sha"] for n in ctx.inputs("git.commit")}}


def test_a_narrowed_run_sees_only_its_own_snapshot_and_its_history(shop, tmp_path):
    repo = clone(shop, tmp_path / "repo")
    # authored ahead of its time: after the commit date of the head that follows it, and still its ancestor
    ahead = commit(repo, "A clock that runs ahead", "2027-05-01T10:00:00+0000", "2026-10-20T10:00:00+0000")
    head = commit(repo, "The head", "2026-10-21T10:00:00+0000", "2026-10-21T10:00:00+0000")
    Probe.seen.clear()
    PairProbe.seen.clear()
    board, runner = run_pipeline(config(shop, repo), tmp_path / "b.sqlite", thinkers=[FeedGit(), Probe(), PairProbe()])
    frames = {f.label: f for f in runner.frames}
    every = {n.payload["sha"]: n.valid_from for n in board.notes("git.commit")}
    assert len(board.notes("repo.snapshot")) == 2
    for label in ("t0", "head"):
        frame = frames[label]
        assert Probe.seen[label]["snapshots"] == [frame.commit] and Probe.seen[label]["one"] == frame.commit
    assert Probe.seen["t0"]["commits"] == {sha for sha, at in every.items() if at <= frames["t0"].date}
    assert frames["head"].commit == head and every[ahead] > frames["head"].date
    assert Probe.seen["head"]["commits"] == set(every)
    # a pair sees the snapshot notes of both its snapshots, and a kind it does not narrow in full
    assert PairProbe.seen["t0..head"] == {"snapshots": sorted([frames["t0"].commit, head]), "commits": set(every)}
    board.close()


def test_a_scope_must_fit_the_frame():
    class RepoProbe(Probe):
        id, frame = "t.repo_probe", "repo"

    with pytest.raises(CatalogError, match="scope own of repo.snapshot does not fit the frame repo"):
        check_catalog([FeedGit(), RepoProbe()])

    class PairHistory(Probe):
        id, frame = "t.pair_history", "pair"

    with pytest.raises(CatalogError, match="scope history of git.commit does not fit the frame pair"):
        check_catalog([FeedGit(), PairHistory()])
