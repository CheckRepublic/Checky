"""Shared help for the tests of the stage 2 thinkers without a model."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from checky.board.model import Note, subject
from checky.board.store import Board
from checky.config import RepoConfig
from checky.runner.manifest import Thinker, needs
from checky.runner.runner import Runner
from fixtures.build_fixture import JAVA, fixture_config_dict
from tests.conftest import run_pipeline

FEED = {"feed.git", "feed.config", "parse.treesitter", "resolve.imports"}
STAGE2 = FEED | {"history.churn", "metric.structure", "metric.change", "detector.structure", "detector.change",
                 "detector.duplicates", "evidence.spans", "rank.score", "briefing.persona"}

ORDER_SERVICE = f"{JAVA}/orders/service/OrderService.java"
ORDER_EXPORT = f"{JAVA}/orders/service/OrderExport.java"
ORDER = f"{JAVA}/orders/domain/Order.java"
INVOICE_SERVICE = f"{JAVA}/billing/service/InvoiceService.java"
INVOICE_REPORT = f"{JAVA}/billing/service/InvoiceReport.java"
BILLING_API = f"{JAVA}/billing/api/BillingApi.java"
STOCK_AUDIT = f"{JAVA}/inventory/service/StockAudit.java"
STOCK_REPORT = f"{JAVA}/inventory/service/StockReport.java"
STRINGS = f"{JAVA}/shared/util/Strings.java"


def config(shop: dict, ranking: dict[str, Any] | None = None, limits: dict[str, Any] | None = None,
           path: Path | None = None) -> RepoConfig:
    """The configuration of the example repo, with changed ranking numbers or limits."""
    data = fixture_config_dict(path or shop["repo"], shop["cache"])
    for key, values in (ranking or {}).items():
        if isinstance(values, dict):
            data["ranking"][key] = {**data["ranking"].get(key, {}), **values}
        else:
            data["ranking"][key] = values
    data["limits"] = {**data["limits"], **(limits or {})}
    return RepoConfig.model_validate(data)


def run_stage2(cfg: RepoConfig, board_file: Path, only: set[str] | None = None,
               log: Any = None) -> tuple[Board, Runner]:
    """Stage 1 and the stage 2 thinkers without a model, on a new board file."""
    return run_pipeline(cfg, board_file, only=only or STAGE2, **({"log": log} if log else {}))


def frame_key(runner: Runner, label: str) -> str:
    return next(f.key for f in runner.frames if f.label == label)


def one(board: Board, runner: Runner, kind: str, label: str) -> Note:
    """The single note of a kind in a snapshot frame."""
    note, = board.notes(kind, frames=[frame_key(runner, label)])
    return note


def metric(board: Board, runner: Runner, label: str, name: str, module: str | None = None) -> Note:
    found = [n for n in board.notes("metric.value", frames=[frame_key(runner, label)])
             if n.payload["metric"] == name and (module is None or n.subject == [subject("module", module)])]
    assert len(found) == 1, (name, module, len(found))
    return found[0]


def findings(board: Board, runner: Runner, label: str, detector: str | None = None) -> dict[str, Note]:
    """finding key -> candidate of a snapshot."""
    return {n.finding_key: n for n in board.notes("finding.candidate", frames=[frame_key(runner, label)])
            if detector is None or n.payload["detector"] == detector}


def ranking(board: Board, runner: Runner, label: str) -> list[Note]:
    return sorted(board.notes("finding.ranked", frames=[frame_key(runner, label)]), key=lambda n: n.payload["rank"])


def lines_at(shop: dict, commit: str, path: str) -> list[str]:
    text = subprocess.run(["git", "-C", str(shop["repo"]), "show", f"{commit}:{path}"], check=True,
                          capture_output=True, text=True).stdout
    return text.split("\n")


def clone_with_commit(shop: dict, destination: Path, change: Any, message: str = "Change for a test") -> Path:
    """A clone of the example repo with one more commit. ``change(git)`` stages what the commit holds."""
    subprocess.run(["git", "clone", "-q", str(shop["repo"]), str(destination)], check=True)
    env = {**os.environ, "GIT_AUTHOR_DATE": "2026-10-20T10:00:00+0000", "GIT_COMMITTER_DATE": "2026-10-20T10:00:00+0000"}

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(destination), "-c", "user.name=Dan Demir", "-c", "user.email=dan@example.org",
                        "-c", "commit.gpgsign=false", *args], check=True, env=env)

    change(git)
    git("commit", "-qm", message)
    return destination


class GraphStub(Thinker):
    """Writes a dependency graph per snapshot from a list of file edges.

    ``files`` maps a path to its module. ``edges`` holds (source, target, line, flag). The module
    part of the note is summed up from the file edges, the way resolve.imports does it.
    """

    id, type, level, stage, frame = "t.graph", "feeder", 1, 1, "snapshot"
    produces = ("module.map", "code.dependency_graph")

    def __init__(self, files: dict[str, str | None], edges: list[tuple[str, str, int, int]]):
        self.files, self.edges = files, edges

    def fingerprint(self, ctx):
        return [sorted(self.files.items()), sorted(self.edges)]

    def run(self, ctx):
        root = ctx.emit(Note(kind="module.map", summary="Module map of a test graph", subject=[subject("repo", "shop")],
                             payload={"patterns": []}, valid_from="1970-01-01T00:00:00Z"))
        paths = sorted(self.files)
        modules = sorted({module for module in self.files.values() if module})
        between: dict[tuple[str, str], list[tuple[str, str, int, int]]] = {}
        for src, dst, line, flag in sorted(self.edges):
            a, b = self.files[src], self.files[dst]
            if a and b and a != b:
                between.setdefault((a, b), []).append((src, dst, line, flag))
        payload = {
            "commit": ctx.frame.commit,
            "modules": [{"name": m, "files": sum(1 for v in self.files.values() if v == m), "loc": 100} for m in modules],
            "module_edges": [{"src": a, "dst": b, "weight": len(found),
                              "samples": [{"src_file": s, "dst_file": d, "line": line} for s, d, line, _f in found[:5]]}
                             for (a, b), found in sorted(between.items())],
            "resolution": {"rate": 1.0},
        }
        attachment = {"files": paths, "file_module": [modules.index(self.files[p]) if self.files[p] else -1 for p in paths],
                      "file_test": [0] * len(paths), "modules": modules,
                      "edges": [[paths.index(s), paths.index(d), line, flag] for s, d, line, flag in sorted(self.edges)],
                      "test_edges": []}
        ctx.emit(ctx.note("code.dependency_graph", "A test graph.", [subject("repo", ctx.repo.name)], payload,
                          attachment=attachment), sources=[root])


class DriftStub(Thinker):
    """Per pair of snapshots: one drift item, with one code location at the later snapshot."""

    id, level, stage, frame = "t.drift", 2, 3, "pair"
    consumes = needs("repo.snapshot")
    produces = ("drift.item",)

    def run(self, ctx):
        ctx.emit(ctx.note(
            "drift.item", "New usage: billing uses orders.", [subject("module", "billing"), subject("module", "orders")],
            {"type": "new_usage", "title": "New usage: billing uses orders", "from_commit": ctx.frame.commit_from,
             "to_commit": ctx.frame.commit, "direction": "neutral", "magnitude": 0.9,
             "measures": {"src": "billing", "dst": "orders", "weight_after": 2}, "modules": ["billing", "orders"],
             "graph_selectors": ["billing->orders"],
             "locations": [{"path": INVOICE_SERVICE, "start": 4, "end": 4, "role": "new import"}]}),
            sources=ctx.inputs("repo.snapshot"))
