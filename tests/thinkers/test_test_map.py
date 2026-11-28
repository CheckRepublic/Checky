import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

from checky.board.model import subject
from checky.board.store import Board
from checky.llm.gateway import FakeGateway
from checky.runner.manifest import Thinker, needs
from checky.runner.runner import Runner
from checky.thinkers.api_surface import ApiSurface
from checky.thinkers.test_map import TestMap, _http_callers, http_calls
from tests.fixtures.build_fixture import JAVA, TEST

ORDER = f"{JAVA}/orders/service/OrderService.java"
ORDER_TEST = f"{TEST}/orders/OrderServiceTest.java"
INVOICE = f"{JAVA}/billing/service/InvoiceService.java"
COMPONENT = "client/app/orders/order.component.ts"
COMPONENT_TEST = "client/app/orders/order.component.spec.ts"
RESOURCE = f"{JAVA}/orders/web/OrderResource.java"
NOTES = f"{JAVA}/orders/web/OrderNoteResource.java"
# A second controller below the same prefix as OrderResource, which has GET and DELETE /api/orders/{id}
# and POST /api/orders at head.
NOTE_RESOURCE = """package com.example.shop.orders.web;

@RestController
@RequestMapping("/api/orders")
public class OrderNoteResource {
    @GetMapping("/{id}/notes") public String notes() { return "notes"; }
    @GetMapping("/latest") public String latest() { return "latest"; }
}
"""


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


def _paths(java: str) -> set[str]:
    source = f"class OrderApiTest {{\n{java}\n}}\n".encode()
    return {f"{verb} /" + "/".join(part or "{}" for part in path) for verb, path in http_calls(source)}


def test_http_calls_read_the_forms_a_test_builds_a_path_in():
    assert _paths("""
        private static final String BASE = "/api/orders/";

        private String itemsUrl(long id) {
            return "/api/orders/" + id + "/items";
        }

        void calls(long id) {
            request.get("/api/orders/" + order.getId() + "/notes", HttpStatus.OK, String.class);
            request.delete("/api/orders/" + id + "?force=" + force, HttpStatus.OK);
            mockMvc.perform(post("/api/orders/{id}/cancel", id));
            request.put(String.format("/api/orders/%d/items/%s", id, name), item, HttpStatus.OK);
            request.patchWithResponseBody("/api/orders/%d".formatted(id), order, Order.class, HttpStatus.OK);
            String url = "/api/orders/" + id;
            request.getList(url + "/lines", HttpStatus.OK, String.class);
            request.get(BASE + id + "/state", HttpStatus.OK, String.class);
            request.postWithResponseBody(this.itemsUrl(id), item, Item.class, HttpStatus.CREATED);
            request.performMvcRequest(MockMvcRequestBuilders.multipart(HttpMethod.PUT, "/api/orders/" + id + "/file"));
            mockMvc.perform(multipart("/api/orders/upload"));
            mockMvc.perform(request(RequestMethod.DELETE, "/api/orders/{id}/file", id));
            // A variable of the method is read inside a lambda. The parameter of the lambda is open.
            String parts = "/api/orders/" + id + "/parts";
            names.forEach(part -> request.delete(parts + "/" + part, HttpStatus.OK));
        }
    """) == {
        "GET /api/orders/{}/notes", "DELETE /api/orders/{}", "POST /api/orders/{}/cancel",
        "PUT /api/orders/{}/items/{}", "PATCH /api/orders/{}", "GET /api/orders/{}/lines",
        "GET /api/orders/{}/state", "POST /api/orders/{}/items", "PUT /api/orders/{}/file",
        "POST /api/orders/upload", "DELETE /api/orders/{}/file", "DELETE /api/orders/{}/parts/{}",
    }


def test_http_calls_leave_out_what_the_file_does_not_state():
    assert _paths("""
        private String url = "/api/orders/field";
        private String later = "/api/orders/field";
        private String base = "/api/orders";

        @BeforeEach
        void init() {
            base = "/api/invoices";
        }

        void other() {
            String url = "/api/orders/other";
        }

        void shadows(List<String> urls, boolean flag, long id) {
            urls.forEach(url -> request.get(url, HttpStatus.OK, String.class));  // a parameter of a lambda
            for (String url : urls) {
                request.get(url, HttpStatus.OK, String.class);                   // a loop variable
            }
            if (flag) {
                String scoped = "/api/orders/scoped";
            }
            request.get(scoped, HttpStatus.OK, String.class);                    // declared in a block that has ended
            String later;
            later = urls.get(0);
            request.get(later, HttpStatus.OK, String.class);                     // a local without a value, not the field
            String path = "/api/orders";
            path += "/" + id + "/items";
            request.get(path, HttpStatus.OK, String.class);                      // assigned again
            request.get(base + "/" + id, HttpStatus.OK, String.class);           // a field that set-up assigns
            request.get("/api/orders//items", HttpStatus.OK, String.class);      // an empty segment
        }

        void calls(String url, URI created, String first, String second) {
            request.get(url, HttpStatus.OK, String.class);                       // a parameter, not the field
            request.get(String.valueOf(created), HttpStatus.OK, String.class);   // from the answer of a request
            request.get("/api/orders/" + first + second, HttpStatus.OK, String.class);  // may hide a slash
            request.get(Paths.ORDERS + "/latest", HttpStatus.OK, String.class);  // a constant of another file
            request.get(\"\"\"
                /api/orders/latest\"\"\", HttpStatus.OK, String.class);
            describe("/api/orders/latest");                                      // no HTTP verb
            getter("/api/orders/latest");
            headers.put("Location", "/api/orders/latest");                       // the path is not the first argument
        }
    """) == set()


def test_http_callers_compare_verb_and_template_of_every_endpoint():
    endpoints = [
        {"method": "GET", "path": "/api/orders/{id}"},
        {"method": "GET", "path": "/api/orders/{id}"},  # differs in its request parameters only
        {"method": "DELETE", "path": "/api/orders/{id}"},
        {"method": "ANY", "path": "/api/ping"},
        {"method": "GET", "path": "/api/orders/{id}/state", "unresolved_path": True},
        {"method": "GET", "path": "/{name}"},  # no fixed word
    ]
    sources = {
        "OrderApiTest.java": b"""class OrderApiTest {
            void calls(long id, String name) {
                mockMvc.perform(request(RequestMethod.GET, "/api/orders/" + id));
                request.post("/api/ping", null, HttpStatus.OK);
                request.get("/api/orders/" + id + "/state", HttpStatus.OK, String.class);
                request.get("/" + name, HttpStatus.OK, String.class);
            }
        }""",
        "DeepTest.java": ("class DeepTest { void calls() { request.delete(" + "(" * 2000 + '"/api/orders/1"'
                          + ")" * 2000 + "); } }").encode(),
        "order.spec.ts": b'http.get("/api/orders/1")',
    }
    logs = []
    ctx = SimpleNamespace(git=SimpleNamespace(read=lambda commit, path: sources[path]),
                          frame=SimpleNamespace(commit="head"), log=logs.append)
    assert _http_callers(ctx, endpoints, sorted(sources)) == {
        0: {"OrderApiTest.java"}, 1: {"OrderApiTest.java"}, 3: {"OrderApiTest.java"}}
    assert len(logs) == 1 and logs[0].startswith("DeepTest.java: ")

    # Without an endpoint that can be compared no test file is read.
    ctx.git.read = None
    assert _http_callers(ctx, endpoints[4:], sorted(sources)) == {}


def test_a_call_over_http_is_a_reference_of_its_own_kind(shop_config, board, tmp_path):
    by_id = f"{TEST}/orders/web/OrderApiTest.java"
    latest = f"{TEST}/orders/web/LatestOrderTest.java"
    near = f"{TEST}/orders/web/NearMissTest.java"
    cfg = shop_with_files(shop_config, tmp_path / "repo", {
        NOTES: NOTE_RESOURCE,
        by_id: 'class OrderApiTest {\n    void reads() {\n'
               '        request.get("/api/orders/" + order.getId(), HttpStatus.OK, Order.class);\n    }\n}\n',
        # The fixed word wins over the path variable of GET /api/orders/{id}, as in the web framework.
        latest: 'class LatestOrderTest {\n    void reads() {\n'
                '        request.get("/api/orders/latest", HttpStatus.OK, String.class);\n    }\n}\n',
        # Below the same prefix, but no endpoint has this template with this verb.
        near: 'class NearMissTest {\n    void calls() {\n'
              '        request.get("/api/orders", HttpStatus.OK, Order.class);\n'
              '        request.get("/api/orders/" + id + "/items", HttpStatus.OK, String.class);\n'
              '        request.put("/api/orders/" + id, order, HttpStatus.OK);\n'
              '        request.post("/api/orders/" + id + "/notes", note, HttpStatus.OK);\n    }\n}\n',
    })
    thinkers = (FixtureSnapshots(), FixtureSymbols(), FixtureGraph(), ApiSurface(), TestMap())
    runner = run(cfg, board, *thinkers)
    t0, head = runner.frames[1:3]

    note, = board.notes("code.test_map", frames=[head.key])
    attachment = board.attachment(note)
    assert attachment["file_tests"] == {ORDER: [ORDER_TEST], COMPONENT: [COMPONENT_TEST]}
    assert attachment["http_tests"] == {NOTES: [latest], RESOURCE: [by_id]}
    assert attachment["endpoints"] == {NOTES: {"total": 2, "compared": 2, "called": 1},
                                       RESOURCE: {"total": 3, "compared": 3, "called": 1}}
    assert note.payload["referenced_files"] == 4
    assert note.payload["imported_files"] == 2
    assert note.payload["http_called_files"] == 2
    assert note.payload["unreferenced_files"] == 16
    assert note.summary == ("4 production files have a direct test reference: a test file imports 2 of them, "
                            "and for 2 of them a call of an endpoint over HTTP was read in a test file.")
    surface, = board.notes("api.surface", frames=[head.key])
    assert surface.id in {r.dst for r in board.outgoing(note.id, "derived_from")}

    # The tests were added after t0: the endpoints are known there, and no test calls them.
    note, = board.notes("code.test_map", frames=[t0.key])
    attachment = board.attachment(note)
    assert attachment["http_tests"] == {}
    assert attachment["endpoints"] == {RESOURCE: {"total": 2, "compared": 2, "called": 0}}
    assert note.payload["referenced_files"] == note.payload["imported_files"] == 2
    assert note.payload["http_called_files"] == 0

    replay = Board(tmp_path / "replay.sqlite")
    try:
        run(cfg, replay, *thinkers)
        assert [n.id for n in board.notes("code.test_map")] == [n.id for n in replay.notes("code.test_map")]
    finally:
        replay.close()


def test_without_an_api_surface_only_imports_are_looked_at(shop_config, board):
    runner = run(shop_config, board, FixtureSnapshots(), FixtureSymbols(), FixtureGraph(), TestMap())
    for frame in runner.frames[1:3]:
        note, = board.notes("code.test_map", frames=[frame.key])
        assert set(board.attachment(note)) == {"file_tests", "by_name"}
        assert note.payload["referenced_files"] == note.payload["imported_files"] == 2
        assert note.payload["http_called_files"] is None
        assert note.summary == "2 production files have a direct test reference."


def test_endpoints_of_a_specification_file_are_not_counted(shop_board):
    board, runner = shop_board
    head = runner.frames[2]
    surface, = board.notes("api.surface", frames=[head.key])
    assert "docs/openapi.yaml" in {endpoint["file"] for endpoint in board.attachment(surface)["endpoints"]}
    note, = board.notes("code.test_map", frames=[head.key])
    assert set(board.attachment(note)["endpoints"]) == {RESOURCE}
