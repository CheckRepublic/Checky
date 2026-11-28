import os
import subprocess
from pathlib import Path

from checky.board.model import subject
from checky.board.store import Board
from checky.llm.gateway import FakeGateway
from checky.runner.manifest import Thinker, needs
from checky.runner.runner import Runner
from checky.thinkers.test_map import TestMap
from tests.fixtures.build_fixture import JAVA, TEST

ORDER = f"{JAVA}/orders/service/OrderService.java"
ORDER_TEST = f"{TEST}/orders/OrderServiceTest.java"
INVOICE = f"{JAVA}/billing/service/InvoiceService.java"
COMPONENT = "client/app/orders/order.component.ts"
COMPONENT_TEST = "client/app/orders/order.component.spec.ts"


def run(cfg, board, *thinkers, log=lambda _: None):
    runner = Runner(cfg, board, thinkers=list(thinkers), gateway=FakeGateway(), log=log)
    report = runner.run()
    assert report
    assert all(r["status"] == "done" and not r["rejected"] for r in report), report
    return runner


def shop_with_files(cfg, destination, files):
    subprocess.run(["git", "clone", "-q", str(cfg.repo_path()), str(destination)], check=True)

    def git(*args):
        subprocess.run(["git", "-C", str(destination), *args], check=True, env={
            **os.environ, "GIT_AUTHOR_DATE": "2026-10-06T10:00:00Z", "GIT_COMMITTER_DATE": "2026-10-06T10:00:00Z",
        })

    for path, content in files.items():
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        git("add", "--", path)
    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.org", "-c", "commit.gpgsign=false",
        "commit", "-qm", "Add test inputs")
    return cfg.model_copy(update={"path": str(destination)})


class FixtureSnapshots(Thinker):
    id, type, level, frame = "stub.snapshots", "feeder", 0, "repo"
    produces = ("repo.snapshot",)

    def fingerprint(self, ctx):
        return [frame.commit for frame in ctx.snapshot_frames()]

    def run(self, ctx):
        for frame in ctx.snapshot_frames():
            files = [
                {"path": entry.path, "blob": entry.blob, "size": entry.size,
                 "language": ctx.repo.language_of(entry.path), "role": ctx.repo.role_of(entry.path),
                 "module": ctx.repo.module_of(entry.path)[0]}
                for entry in ctx.git.ls_tree(frame.commit)
            ]
            ctx.emit(ctx.note("repo.snapshot", f"Shop tree at {frame.label}.", [subject("repo", ctx.repo.name)],
                              {"label": frame.label, "commit": frame.commit, "date": frame.date, "files": len(files)},
                              locator={"commit": frame.commit}, valid_from=frame.date, attachment={"files": files}))


class FixtureSymbols(Thinker):
    id = "stub.symbols"
    consumes = needs("repo.snapshot")
    produces = ("code.symbols",)

    def run(self, ctx):
        snap = ctx.one("repo.snapshot")
        files = {}
        for file in ctx.attachment(snap)["files"]:
            path = file["path"]
            if file["role"] not in {"production", "test"} or not file["language"]:
                continue
            lines = ctx.read_file(path).splitlines()
            functions = []
            if path == INVOICE:
                for name in ("total", "discount"):
                    start = next(i for i, line in enumerate(lines) if f"int {name}(" in line)
                    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "    }")
                    complexity = 1 + sum("if (" in line or "for (" in line for line in lines[start:end])
                    functions.append({"name": name, "start": start + 1, "end": end + 1, "complexity": complexity})
            files[path] = {
                "language": file["language"], "package": "", "loc": len(lines),
                "complexity": sum(f["complexity"] for f in functions), "imports": [],
                "types": [{"name": Path(path).stem, "kind": "class", "start": 1, "end": len(lines)}],
                "functions": functions, "refs": [],
            }
        ctx.emit(ctx.note("code.symbols", "Shop file symbols.", [subject("repo", ctx.repo.name)],
                          {"commit": ctx.frame.commit, "files": len(files), "parsed": len(files)},
                          attachment={"files": files}), sources=[snap])


class FixtureGraph(Thinker):
    id = "stub.graph"
    consumes = needs("code.symbols")
    produces = ("code.dependency_graph",)

    def run(self, ctx):
        symbols = ctx.one("code.symbols")
        files = sorted(ctx.attachment(symbols)["files"])
        modules = sorted({name for path in files if (name := ctx.repo.module_of(path)[0])})
        indices = {path: i for i, path in enumerate(files)}
        test_edges = []
        for src, dst, text in ((ORDER_TEST, ORDER, "import com.example.shop.orders.service.OrderService;"),
                               (COMPONENT_TEST, COMPONENT, "from './order.component'")):
            lines = ctx.read_file(src).splitlines()
            line = next(i for i, value in enumerate(lines, 1) if text in value)
            test_edges.append([indices[src], indices[dst], line, 0])
        test_edges.append(test_edges[0].copy())
        file_module = [modules.index(name) if (name := ctx.repo.module_of(path)[0]) else -1 for path in files]
        ctx.emit(ctx.note("code.dependency_graph", "Shop file dependencies.", [subject("repo", ctx.repo.name)],
                          {"commit": ctx.frame.commit, "modules": [{"name": name} for name in modules],
                           "module_edges": []},
                          attachment={"files": files, "modules": modules, "file_module": file_module,
                                      "edges": [], "test_edges": test_edges}), sources=[symbols])


def test_direct_references_and_names_stay_separate(shop_config, board, tmp_path):
    name_only = f"{TEST}/billing/service/InvoiceServiceTests.java"
    wrong_directory = f"{TEST}/inventory/service/InvoiceServiceTest.java"
    integration_test = f"{TEST}/orders/service/OrderServiceIT.java"
    adjacent = f"{JAVA}/billing/service/TaxCalculatorTest.java"
    cfg = shop_with_files(shop_config, tmp_path / "repo", {
        name_only: "public class InvoiceServiceTests {}\n",
        wrong_directory: "public class InvoiceServiceTest {}\n",
        integration_test: "public class OrderServiceIT {}\n",
        adjacent: "public class TaxCalculatorTest {}\n",
    })
    cfg.test_patterns.append("**/*Test.java")
    thinkers = (FixtureSnapshots(), FixtureSymbols(), FixtureGraph(), TestMap())
    runner = run(cfg, board, *thinkers)
    snapshots = runner.frames[1:3]
    for frame, test_count in zip(snapshots, (2, 6), strict=True):
        note, = board.notes("code.test_map", frames=[frame.key])
        attachment = board.attachment(note)
        assert attachment["file_tests"] == {ORDER: [ORDER_TEST], COMPONENT: [COMPONENT_TEST]}
        assert note.payload["tests"] == test_count
        assert note.payload["referenced_files"] == 2
        assert note.payload["unreferenced_files"] == (15 if frame.label == "t0" else 17)
        assert "direct test reference" in note.summary
        assert attachment["by_name"][COMPONENT] == [COMPONENT_TEST]
        if frame.label == "head":
            assert attachment["by_name"][INVOICE] == [name_only]
            assert attachment["by_name"][ORDER] == [integration_test]
            assert attachment["by_name"][f"{JAVA}/billing/service/TaxCalculator.java"] == [adjacent]
        else:
            assert INVOICE not in attachment["by_name"]

    replay = Board(tmp_path / "replay.sqlite")
    try:
        run(cfg, replay, *thinkers)
        assert [n.id for n in board.notes("code.test_map")] == [n.id for n in replay.notes("code.test_map")]
    finally:
        replay.close()
