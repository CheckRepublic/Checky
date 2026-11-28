"""parse.treesitter: symbols of single files, and of the example repository."""

from __future__ import annotations

import pytest

from checky.config import RepoConfig
from checky.thinkers import parse_treesitter
from checky.thinkers.parse_treesitter import parse_source
from fixtures.build_fixture import fixture_config_dict
from tests.conftest import run_pipeline

STAGE1 = {"feed.git", "feed.config", "parse.treesitter", "resolve.imports"}
ORDER_SERVICE = "server/src/main/java/com/example/shop/orders/service/OrderService.java"

JAVA = b"""package a.b.c;

import java.util.List;
import static a.b.Util.clean;
import a.b.d.*;
import static a.b.K.*;

@Service
public class Foo extends Base {
    enum Kind { A, B }

    static class Inner {
        void deep() { if (true) { } }
    }

    Foo() { }

    public int run(int v, List<Bar> bars) {
        if (v > 0 && v < 3 || v == 9) { return Helper.go(v); }
        for (Bar bar : bars) { }
        try { v++; } catch (Exception e) { v--; }
        Runnable r = new Runnable() {
            public void run() { while (true) { } }
        };
        int z = v > 1 ? Other.CONST : 3;
        switch (v) { case 1: break; case 2: break; default: break; }
        a.b.e.Qualified q = null;
        Outer.Nested n = null;
        bars.forEach(Printer::print);
        // Comment mentions Ghost
        String s = "Phantom";
        return z;
    }
}
"""

TYPESCRIPT = b"""import { A } from 'app/shared';
import type { B } from './b';
export * from './x';
const lazy = () => import('./lazy.component');

export class Foo {
  field = (a: number) => (a > 1 ? 1 : 2);
  load(id: string): number {
    if (id.length > 3 && id) { return 1; }
    return id.length ?? 0;
  }
}
export interface Shape { x: string }
export type Alias = string;
function top(a: number) { while (a) { a--; } }
"""


def test_java_file():
    s = parse_source("java", JAVA)
    assert s["package"] == "a.b.c" and s["syntax_error"] is False
    assert s["loc"] == len([line for line in JAVA.splitlines() if line.strip()])
    assert s["imports"] == [
        {"name": "java.util.List", "line": 3, "static": False, "wildcard": False},
        {"name": "a.b.Util.clean", "line": 4, "static": True, "wildcard": False},
        {"name": "a.b.d", "line": 5, "static": False, "wildcard": True},
        {"name": "a.b.K", "line": 6, "static": True, "wildcard": True},
    ]
    assert [(t["name"], t["qualified"], t["kind"], t["start"]) for t in s["types"]] == [
        ("Foo", "Foo", "class", 8), ("Kind", "Foo.Kind", "enum", 10), ("Inner", "Foo.Inner", "class", 12)]
    assert s["types"][0]["end"] == 34
    functions = {(f["name"], f["start"]): f["complexity"] for f in s["functions"]}
    # run: 1 + if + && + || + for + catch + ternary + 2 cases. The while belongs to the inner run().
    assert functions == {("deep", 13): 2, ("Foo", 16): 1, ("run", 18): 9, ("run", 23): 2}
    assert s["complexity"] == len(s["functions"]) + 10
    refs = {r["name"]: r["line"] for r in s["refs"]}
    assert refs == {"Service": 8, "Base": 9, "List": 18, "Bar": 18, "Helper": 19, "Exception": 21, "Runnable": 22,
                    "Other": 25, "Outer": 28, "Printer": 29, "String": 31}
    assert "Qualified" not in refs and "Nested" not in refs  # the tail of a qualified name names no type of its own
    assert "Ghost" not in refs and "Phantom" not in refs  # comments and strings are not code


def test_java_import_that_only_a_comment_names_is_marked():
    source = ("package b;\nimport a.Linked;\nimport a.Used;\nimport a.Dead;\nimport a.lower;\n"
              "import static a.Keys.Linked;\nimport a.*;\n"
              "/** See {@link Linked#run()}, {@link Used} and lower. */\nclass Doc { Used u; }\n")
    marked = {(i["name"], i["static"]) for i in parse_source("java", source.encode())["imports"] if i.get("comment_only")}
    # not marked: a name that code uses, a dead import, a lower-case name, a static import and a wildcard
    assert marked == {("a.Linked", False)}
    # an annotation nested in the imported type is a use in code
    nested = "package b;\nimport a.Outer;\n/** {@link Outer} */\nclass C { @Outer.Marker int x; @Outer.Named(1) int y; }\n"
    assert not any(i.get("comment_only") for i in parse_source("java", nested.encode())["imports"])
    # code that writes the type with its full name uses it: the refs do not hold the tail of a qualified name
    full = "package b;\nimport a.Linked;\n/** {@link Linked} */\nclass C { a.Linked x; Object y = new a . Linked(); }\n"
    assert not any(i.get("comment_only") for i in parse_source("java", full.encode())["imports"])
    # another type of the same simple name, written in full, is no use of the import
    other = "package b;\nimport a.Linked;\n/** {@link Linked} */\nclass C { c.Linked x; String s = \"Linked\"; }\n"
    assert [i.get("comment_only") for i in parse_source("java", other.encode())["imports"]] == [True]
    # a syntax error may hide a use, so nothing is marked
    broken = parse_source("java", (source + "class {").encode())
    assert broken["syntax_error"] and not any(i.get("comment_only") for i in broken["imports"])


def test_typescript_file():
    s = parse_source("typescript", TYPESCRIPT)
    assert s["package"] == "" and s["refs"] == []
    assert [(i["name"], i["line"], i["kind"]) for i in s["imports"]] == [
        ("app/shared", 1, "import"), ("./b", 2, "import"), ("./x", 3, "export"), ("./lazy.component", 4, "dynamic")]
    assert [(t["name"], t["kind"]) for t in s["types"]] == [("Foo", "class"), ("Shape", "interface"), ("Alias", "type")]
    assert {f["name"]: f["complexity"] for f in s["functions"]} == {"lazy": 1, "field": 2, "load": 4, "top": 2}
    assert parse_source("tsx", b"export const View = () => <div>{items.length ? <b/> : null}</div>;\n")["functions"] == [
        {"name": "View", "start": 1, "end": 1, "complexity": 2}]


def test_split_java_import_carries_the_line_of_each_segment():
    source = b"package p;\nimport a.very.long.pkg\n    .Name;\nimport static a.b.Keys\n    .LIMIT;\nimport a.b.Short;\nclass C {}\n"
    imports = parse_source("java", source)["imports"]
    assert [(i["name"], i["line"], i.get("lines")) for i in imports] == [
        ("a.very.long.pkg.Name", 2, [2, 2, 2, 2, 3]), ("a.b.Keys.LIMIT", 4, [4, 4, 4, 5]), ("a.b.Short", 6, None)]


def test_broken_file_is_still_read():
    s = parse_source("java", b"package p;\nimport p.q.R;\nclass Broken { void a( { if (x) { } }\n")
    assert s["syntax_error"] is True
    assert s["package"] == "p" and [i["name"] for i in s["imports"]] == ["p.q.R"]


@pytest.fixture(scope="module")
def stage1(shop, tmp_path_factory):
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    board, runner = run_pipeline(cfg, tmp_path_factory.mktemp("parse") / "shop.sqlite", only=STAGE1)
    yield board, runner
    board.close()


def symbols_by_label(board, runner) -> dict:
    frames = {f.commit: f.label for f in runner.frames if f.type == "snapshot"}
    return {frames[n.payload["commit"]]: n for n in board.notes("code.symbols")}


def test_one_note_per_snapshot(stage1):
    board, runner = stage1
    notes = symbols_by_label(board, runner)
    assert set(notes) == {"t0", "head"}
    head = notes["head"]
    assert head.level == 1 and head.frame.startswith("snap:")
    assert (head.payload["files"], head.payload["parsed"], head.payload["failed"]) == (21, 21, 0)
    assert head.payload["by_language"]["java"]["files"] == 15 and head.payload["by_language"]["typescript"]["files"] == 6
    assert head.payload["by_role"]["test"]["files"] == 2 and head.payload["syntax_errors"] == 0
    assert notes["t0"].payload["parsed"] == 19
    # derived from its own snapshot only, although the run sees both snapshot notes
    snapshot = next(n for n in board.notes("repo.snapshot") if n.payload["label"] == "head")
    assert [r.dst for r in board.outgoing(head.id, "derived_from")] == [snapshot.id]
    files = board.attachment(head)["files"]
    assert "README.md" not in files and "client/app/orders/order.component.spec.ts" in files


def test_order_service_functions_and_complexity(stage1):
    board, runner = stage1
    notes = symbols_by_label(board, runner)
    head = board.attachment(notes["head"])["files"][ORDER_SERVICE]
    t0 = board.attachment(notes["t0"])["files"][ORDER_SERVICE]
    assert head["language"] == "java" and head["package"] == "com.example.shop.orders.service"
    assert [f["name"] for f in t0["functions"]] == [f"price{i}" for i in range(9)] + ["place"]
    assert [f["name"] for f in head["functions"]] == [f"price{i}" for i in range(17)] + ["place"]
    # a pricing method with n branches: 1 + n * (if + &&) + for + if
    complexity = {f["name"]: f["complexity"] for f in head["functions"]}
    assert [complexity[f"price{i}"] for i in range(4)] == [9, 11, 13, 15] and complexity["place"] == 1
    assert head["complexity"] == sum(complexity.values()) > t0["complexity"]
    assert head["loc"] > t0["loc"]
    assert head["types"] == [{"name": "OrderService", "qualified": "OrderService", "kind": "class",
                              "start": 8, "end": head["types"][0]["end"]}]
    assert [(i["name"].rsplit(".", 1)[-1], i["line"]) for i in head["imports"]] == [
        ("Order", 3), ("BillingApi", 4), ("Strings", 5), ("InvoiceService", 6)]
    assert {"name": "InvoiceService", "line": 11} in head["refs"]


def test_typescript_component(stage1):
    board, runner = stage1
    files = board.attachment(symbols_by_label(board, runner)["head"])["files"]
    component = files["client/app/orders/order.component.ts"]
    assert component["language"] == "typescript"
    assert [(i["name"], i["line"]) for i in component["imports"]] == [("app/shared", 1), ("./order.model", 2)]
    assert {f["name"]: f["complexity"] for f in component["functions"]} == {"constructor": 1, "load": 2}
    assert [i["kind"] for i in files["client/app/shared/index.ts"]["imports"]] == ["export"]


def test_shared_blobs_are_parsed_once_and_the_pool_gives_the_same_result(shop, tmp_path, monkeypatch):
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    calls = []
    original = parse_treesitter.parse_source

    def counting(grammar, data):
        calls.append(grammar)
        return original(grammar, data)

    monkeypatch.setattr(parse_treesitter, "parse_source", counting)
    monkeypatch.setattr(parse_treesitter, "_CACHE", {})
    board, _ = run_pipeline(cfg, tmp_path / "inline.sqlite", only={"feed.git", "parse.treesitter"})
    inline = {n.id for n in board.notes("code.symbols")}
    blobs = set()
    files = 0
    for snapshot in board.notes("repo.snapshot"):
        for f in board.attachment(snapshot)["files"]:
            if f["language"] and f["role"] in ("production", "test"):
                blobs.add(f["blob"])
                files += 1
    assert len(calls) == len(blobs) < files
    board.close()

    monkeypatch.setattr(parse_treesitter, "parse_source", original)
    monkeypatch.setattr(parse_treesitter, "_CACHE", {})
    monkeypatch.setattr(parse_treesitter, "POOL_MIN_BLOBS", 1)
    monkeypatch.setattr(parse_treesitter, "CHUNK", 5)
    board, _ = run_pipeline(cfg, tmp_path / "pool.sqlite", only={"feed.git", "parse.treesitter"})
    assert {n.id for n in board.notes("code.symbols")} == inline
    board.close()


def test_a_type_parameter_is_not_a_reference():
    source = b"package a.b;\n\npublic class Box<Item> {\n    Item value;\n    Other other;\n}\n"
    refs = {r["name"] for r in parse_source("java", source)["refs"]}
    assert "Item" not in refs and "Other" in refs
    # a method type parameter hides the name only inside that method
    scoped = b"package a.b;\n\npublic class Box {\n    Item concrete;\n    <Item> void consume(Item p) {}\n}\n"
    found = {r["name"]: r["line"] for r in parse_source("java", scoped)["refs"]}
    assert found.get("Item") == 4
