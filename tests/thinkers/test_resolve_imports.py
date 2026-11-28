"""resolve.imports: the planted edges of the example repository, and the resolver rules on small inputs."""

from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

from checky.config import RepoConfig
from checky.thinkers.parse_treesitter import parse_source
from checky.thinkers.resolve_imports import (
    Counts,
    Graph,
    JavaResolver,
    TypeScriptResolver,
    compiler_options,
    strip_json_comments,
)
from fixtures.build_fixture import fixture_config_dict
from tests.conftest import run_pipeline

STAGE1 = {"feed.git", "feed.config", "parse.treesitter", "resolve.imports"}
JAVA = "server/src/main/java/com/example/shop"
ORDER_SERVICE = f"{JAVA}/orders/service/OrderService.java"
INVOICE_SERVICE = f"{JAVA}/billing/service/InvoiceService.java"


@pytest.fixture(scope="module")
def graphs(shop, tmp_path_factory):
    """label -> (note, attachment, production edges, test edges) with file names instead of indexes."""
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    board, runner = run_pipeline(cfg, tmp_path_factory.mktemp("resolve") / "shop.sqlite", only=STAGE1)
    labels = {f.commit: f.label for f in runner.frames if f.type == "snapshot"}
    out = {}
    for note in board.notes("code.dependency_graph"):
        att = board.attachment(note)
        named = {kind: {(att["files"][s], att["files"][d]): (line, flag) for s, d, line, flag in att[kind]}
                 for kind in ("edges", "test_edges")}
        out[labels[note.payload["commit"]]] = (note, att, named["edges"], named["test_edges"])
    yield out
    board.close()


def test_note_and_summary(graphs):
    note, att, edges, _ = graphs["head"]
    assert note.level == 1 and note.frame.startswith("snap:") and note.subject == [{"type": "repo", "ref": "shop"}]
    assert note.summary == ("Dependency graph of shop at head: 8 modules, 11 module edges, 20 file edges, "
                            "resolution rate 100.0%")
    assert note.payload["file_edges"] == len(edges) == 20
    assert att["files"] == sorted(att["files"]) and att["modules"] == sorted(att["modules"])
    assert att["edges"] == sorted(att["edges"])
    assert len(att["file_module"]) == len(att["file_test"]) == len(att["files"])


def test_modules(graphs):
    note, att, _, _ = graphs["head"]
    modules = {m["name"]: m for m in note.payload["modules"]}
    assert sorted(modules) == ["billing", "client-billing", "client-orders", "client-shared", "inventory",
                               "notifications", "orders", "shared"]
    assert (modules["orders"]["group"], modules["orders"]["files"]) == ("server", 5)
    assert (modules["client-orders"]["group"], modules["client-orders"]["files"]) == ("client", 2)  # the spec is a test
    assert modules["orders"]["loc"] > modules["shared"]["loc"] > 0
    index = att["files"].index(ORDER_SERVICE)
    assert att["modules"][att["file_module"][index]] == "orders" and att["file_test"][index] == 0
    test = att["files"].index("server/src/test/java/com/example/shop/orders/OrderServiceTest.java")
    assert att["file_module"][test] == -1 and att["file_test"][test] == 1


def test_cycle_between_the_services_is_closed_after_the_cutoff(graphs):
    _, _, head, _ = graphs["head"]
    _, _, t0, _ = graphs["t0"]
    # both directions between the two service classes exist at head, each cited with its import line
    assert head[(ORDER_SERVICE, INVOICE_SERVICE)] == (6, 0)
    assert head[(INVOICE_SERVICE, ORDER_SERVICE)] == (4, 0)
    assert (ORDER_SERVICE, INVOICE_SERVICE) not in t0 and (INVOICE_SERVICE, ORDER_SERVICE) not in t0
    weight = {label: {(e["src"], e["dst"]): e["weight"] for e in graphs[label][0].payload["module_edges"]}
              for label in ("t0", "head")}
    # at t0 only orders uses billing, through its api: there is no module cycle yet
    assert weight["t0"][("orders", "billing")] == 1 and ("billing", "orders") not in weight["t0"]
    assert (weight["head"][("orders", "billing")], weight["head"][("billing", "orders")]) == (2, 2)
    assert ("notifications", "billing") in weight["head"] and ("notifications", "billing") not in weight["t0"]


def test_module_edge_samples_point_to_lines(graphs):
    note, _, _, _ = graphs["head"]
    edge = next(e for e in note.payload["module_edges"] if (e["src"], e["dst"]) == ("billing", "orders"))
    assert edge["samples"] == [
        {"src_file": INVOICE_SERVICE, "dst_file": f"{JAVA}/orders/domain/Order.java", "line": 3, "heuristic": False},
        {"src_file": INVOICE_SERVICE, "dst_file": ORDER_SERVICE, "line": 4, "heuristic": False},
    ]


def test_wildcard_import_and_access_inside_the_package_are_heuristic(graphs):
    _, _, head, _ = graphs["head"]
    # import com.example.shop.orders.domain.*; and the file uses the type Order
    assert head[(f"{JAVA}/inventory/service/StockService.java", f"{JAVA}/orders/domain/Order.java")] == (3, 1)
    # new TaxCalculator() without an import: same package. The line is the line of the use.
    assert head[(INVOICE_SERVICE, f"{JAVA}/billing/service/TaxCalculator.java")] == (11, 1)
    assert head[(ORDER_SERVICE, f"{JAVA}/orders/domain/Order.java")] == (3, 0)


def test_typescript_alias_index_file_and_relative_import(graphs):
    _, _, head, _ = graphs["head"]
    component = "client/app/orders/order.component.ts"
    invoice = "client/app/billing/invoice.component.ts"
    assert head[(component, "client/app/shared/index.ts")] == (1, 1)  # alias "app/shared" lands on the index file
    assert head[("client/app/shared/index.ts", "client/app/shared/api.service.ts")] == (1, 0)  # the re-export
    assert head[(component, "client/app/orders/order.model.ts")] == (2, 0)  # "./order.model"
    assert head[(invoice, "client/app/orders/order.model.ts")] == (1, 0)  # "../orders/order.model"
    assert head[(invoice, "client/app/shared/api.service.ts")] == (2, 0)  # alias with a file behind it


def test_test_edges_are_separate(graphs):
    note, _, head, test = graphs["head"]
    assert test == {
        ("client/app/orders/order.component.spec.ts", "client/app/orders/order.component.ts"): (1, 0),
        ("server/src/test/java/com/example/shop/orders/OrderServiceTest.java", ORDER_SERVICE): (3, 0),
    }
    assert not any("Test" in src or ".spec." in src for src, _ in head)
    assert note.payload["test_edges"] == 2


def test_resolution_of_the_example_is_complete(graphs):
    for label in ("t0", "head"):
        resolution = graphs[label][0].payload["resolution"]
        assert resolution["rate"] == 1.0 and resolution["unresolved"] == 0 and resolution["unresolved_examples"] == []
        assert resolution["by_language"]["java"]["rate"] == resolution["by_language"]["typescript"]["rate"] == 1.0
    head = graphs["head"][0].payload["resolution"]
    # external: the Spring wildcard import and JUnit. heuristic: one wildcard, one same-package access, one index file
    assert head["by_language"]["java"] == {"resolved": 14, "heuristic": 2, "external": 2, "excluded": 0,
                                           "unresolved": 0, "rate": 1.0}
    assert head["by_language"]["typescript"] == {"resolved": 5, "heuristic": 1, "external": 0, "excluded": 0,
                                                 "unresolved": 0, "rate": 1.0}
    assert (head["resolved"], head["heuristic"], head["external"]) == (19, 3, 2)


def test_two_runs_on_two_empty_boards_give_the_same_note_ids(shop, tmp_path):
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    ids = []
    for name in ("one", "two"):
        board, runner = run_pipeline(cfg, tmp_path / f"{name}.sqlite", only=STAGE1)
        assert all(r["status"] == "done" and r["rejected"] == 0 for r in runner.report)
        ids.append(sorted(n.id for n in board.notes()))
        board.close()
    assert ids[0] == ids[1] and len(ids[0]) == 21 + 2 + 1 + 2 + 2 + 1 + 2 + 2  # the fifth number: the two personas


def test_broken_tsconfig_is_recorded_and_the_graph_is_still_written(shop, tmp_path):
    repo = tmp_path / "shop"
    shutil.copytree(shop["repo"], repo)
    (repo / "tsconfig.json").write_text("{ this is not JSON", encoding="utf-8")
    env = {**os.environ, "GIT_AUTHOR_DATE": "2026-11-02T10:00:00+0000", "GIT_COMMITTER_DATE": "2026-11-02T10:00:00+0000"}
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-am", "Break the tsconfig (#23)"], check=True,
                   capture_output=True, env=env)
    cfg = RepoConfig.model_validate(fixture_config_dict(repo, shop["cache"]))
    board, runner = run_pipeline(cfg, tmp_path / "board.sqlite", only=STAGE1)
    runs = {(r["thinker"], r["frame"]): r for r in runner.report}
    assert runs[("resolve.imports", "head")]["status"] == "done" and runs[("resolve.imports", "head")]["rejected"] == 1
    assert runs[("resolve.imports", "t0")]["rejected"] == 0
    head = next(n for n in board.notes("code.dependency_graph") if n.frame == runner.frames[2].key)
    typescript = head.payload["resolution"]["by_language"]["typescript"]
    # without the alias "app/*" the two imports through it look like packages. The relative ones still resolve.
    assert (typescript["resolved"], typescript["heuristic"], typescript["external"]) == (4, 0, 2)
    board.close()
    with pytest.raises(ValueError):
        compiler_options("{ this is not JSON")


# ---- the resolver rules on small inputs ----

def java_files(sources: dict[str, str]) -> dict:
    return {path: {"language": "java", **parse_source("java", text.encode())} for path, text in sources.items()}


def resolve_java(sources: dict[str, str], tests: tuple[str, ...] = ()) -> tuple[dict, dict]:
    files = java_files(sources)
    role = {p: "test" if p in tests else "production" for p in files}
    module = {p: p.split("/")[0] for p in files}
    graph, counts = Graph(), Counts()
    JavaResolver(files, role, module).resolve(graph, counts)
    return graph.edges, counts.result()


def test_java_static_nested_and_unknown_imports():
    edges, result = resolve_java({
        "m1/a/Util.java": "package a;\npublic class Util { public static class Inner {} public static void f() {} }\n",
        "m2/b/User.java": ("package b;\nimport static a.Util.f;\nimport a.Util.Inner;\nimport static a.Util.*;\n"
                           "import a.Missing;\nimport org.lib.Thing;\nimport a.gen.Proto;\nclass User { Inner i; }\n"),
    })
    assert edges == {("m2/b/User.java", "m1/a/Util.java"): (0, 2)}  # one edge per pair of files, first line
    stats = result["by_language"]["java"]
    # a.Missing points into a package of the repo and stays open. org.lib and a.gen are not in the repo.
    assert (stats["resolved"], stats["unresolved"], stats["external"]) == (3, 1, 2)
    assert result["unresolved_examples"] == [{"file": "m2/b/User.java", "line": 5, "name": "a.Missing"}]
    assert result["rate"] == 0.75


def test_java_split_import_cites_the_line_of_the_type_name():
    edges, _ = resolve_java({
        "m/a/Keys.java": "package a;\npublic class Keys { public static final int LIMIT = 1; }\n",
        "m/a/deep/Name.java": "package a.deep;\npublic class Name {}\n",
        "m/b/User.java": "package b;\nimport a.deep\n    .Name;\nimport static a.Keys\n    .LIMIT;\nclass User {}\n",
    })
    assert edges == {("m/b/User.java", "m/a/deep/Name.java"): (0, 3), ("m/b/User.java", "m/a/Keys.java"): (0, 4)}


def test_java_same_type_name_in_two_files():
    sources = {
        "m1/a/Dup.java": "package a;\npublic class Dup {}\n",
        "m2/a/Dup.java": "package a;\npublic class Dup {}\n",
        "m2/b/Near.java": "package b;\nimport a.Dup;\nclass Near { Dup d; }\n",
        "m3/c/Far.java": "package c;\nimport a.Dup;\nclass Far { Dup d; }\n",
    }
    edges, result = resolve_java(sources)
    assert edges == {("m2/b/Near.java", "m2/a/Dup.java"): (0, 2)}  # the same module wins, the other case stays open
    assert result["ambiguous"] == 1 and result["unresolved"] == 1
    # with one of the two in test code, production code takes the production file
    edges, result = resolve_java(sources, tests=("m2/a/Dup.java",))
    assert edges[("m3/c/Far.java", "m1/a/Dup.java")] == (0, 2) and edges[("m2/b/Near.java", "m1/a/Dup.java")] == (0, 2)
    assert result["ambiguous"] == 0


def test_java_production_code_never_resolves_to_a_test_file():
    edges, result = resolve_java({
        "m/a/Prod.java": "package a;\nclass Prod { Helper h; Fixture f; }\n",
        "m/a/Helper.java": "package a;\nclass Helper {}\n",
        "m/a/Fixture.java": "package a;\nclass Fixture { Prod p; }\n",
    }, tests=("m/a/Fixture.java",))
    assert edges == {("m/a/Prod.java", "m/a/Helper.java"): (1, 2), ("m/a/Fixture.java", "m/a/Prod.java"): (1, 2)}
    assert result["heuristic"] == 2 and result["unresolved"] == 0


def test_java_import_of_a_test_only_type_is_open_but_not_ambiguous():
    sources = {
        "m/a/Bench.java": "package a;\nimport t.Channel;\nclass Bench { Channel c; }\n",
        "m/t/Channel.java": "package t;\npublic class Channel {}\n",
    }
    # one candidate, and it is a test file: no file is left for production code, so no choice is open
    edges, result = resolve_java(sources, tests=("m/t/Channel.java",))
    assert edges == {}
    assert (result["unresolved"], result["ambiguous"]) == (1, 0)
    # two test candidates, none left for production code: still not ambiguous
    two = {**sources, "n/t/Channel.java": "package t;\npublic class Channel {}\n"}
    edges, result = resolve_java(two, tests=("m/t/Channel.java", "n/t/Channel.java"))
    assert edges == {} and (result["unresolved"], result["ambiguous"]) == (1, 0)
    # a test file in a third module names the type as well: two files are left for it, the choice is open
    far = {**two, "o/b/Far.java": "package b;\nimport t.Channel;\nclass Far { Channel c; }\n"}
    edges, result = resolve_java(far, tests=("m/t/Channel.java", "n/t/Channel.java", "o/b/Far.java"))
    assert edges == {} and (result["unresolved"], result["ambiguous"]) == (2, 1)


def test_java_import_that_only_a_comment_uses_is_no_edge():
    target = "m1/a/Target.java"
    sources = {
        target: "package a;\npublic class Target { public void run() {} }\n",
        "m2/b/Doc.java": "package b;\nimport a.Target;\n/** See {@link Target#run()}. */\nclass Doc {}\n",
        "m2/b/Line.java": "package b;\nimport a.Target;\n// Target does the work\nclass Line {}\n",
        "m2/b/Both.java": "package b;\nimport a.Target;\n/** Wraps a {@link Target}. */\nclass Both { Target t; }\n",
        "m2/b/Dead.java": "package b;\nimport a.Target;\nclass Dead {}\n",
    }
    edges, result = resolve_java(sources)
    # a use in code keeps the edge, and so does an import that nothing names: only the comment case is dropped
    assert edges == {("m2/b/Both.java", target): (0, 2), ("m2/b/Dead.java", target): (0, 2)}
    stats = result["by_language"]["java"]
    assert (stats["resolved"], stats["comment_only"], stats["unresolved"]) == (2, 2, 0)
    assert result["comment_only"] == 2 and result["rate"] == 1.0


def test_java_wildcard_import_without_a_use_stays_open():
    edges, result = resolve_java({
        "m/a/One.java": "package a;\npublic class One {}\n",
        "m/b/Two.java": "package b;\nimport a.*;\nimport java.util.*;\nclass Two { List<String> x; }\n",
    })
    assert edges == {}
    assert (result["unresolved"], result["external"], result["heuristic"]) == (1, 1, 0)
    assert result["unresolved_examples"][0]["name"] == "a.*"


def test_tsconfig_with_comments_and_trailing_commas():
    text = '{\n  // a comment with "quotes"\n  "compilerOptions": {\n    /* block */\n    "paths": {"app/*": ["./src/app/*"],},\n    "url": "http://x/y", // not a comment inside the string\n  },\n}\n'
    assert json.loads(strip_json_comments(text)) == {"compilerOptions": {"paths": {"app/*": ["./src/app/*"]}, "url": "http://x/y"}}


def ts_files(sources: dict[str, str]) -> dict:
    return {path: {"language": "typescript", **parse_source("typescript", text.encode())} for path, text in sources.items()}


def resolve_ts(sources: dict[str, str], tsconfig: str, tree: set[str] = frozenset(), settings: dict | None = None):
    files = ts_files(sources)
    graph, counts = Graph(), Counts()
    resolver = TypeScriptResolver(files, set(files) | set(tree), settings or {"tsconfig": "tsconfig.json"},
                                  compiler_options(tsconfig))
    resolver.resolve(graph, counts)
    return graph.edges, counts.result()


def test_typescript_classes_of_imports():
    sources = {
        "src/app/a/a.ts": ("import { B } from 'app/b/b';\nimport { I } from 'app/c';\nimport x from 'lodash';\n"
                           "import { U } from '@ui/kit/button';\nimport data from './data.json';\n"
                           "import { G } from 'app/gen/api';\nimport { M } from './missing';\n"
                           "import { T } from 'app/c/index';\n"),
        "src/app/b/b.ts": "export const B = 1;\n",
        "src/app/c/index.ts": "export const I = 1;\n",
    }
    tsconfig = '{"compilerOptions": {"paths": {"app/*": ["./src/app/*"], "@ui/kit/*": ["./packages/kit/dist/*"]}}}'
    edges, result = resolve_ts(sources, tsconfig, tree={"src/app/a/data.json", "src/app/gen/api.ts"})
    assert edges == {("src/app/a/a.ts", "src/app/b/b.ts"): (0, 1), ("src/app/a/a.ts", "src/app/c/index.ts"): (0, 8)}
    stats = result["by_language"]["typescript"]
    # resolved: b and the index file named in full. heuristic: the folder that lands on its index file.
    # external: lodash. excluded: the JSON file and the generated file. unresolved: the alias into a
    # built folder and the relative import without a file.
    assert stats == {"resolved": 2, "heuristic": 1, "external": 1, "excluded": 2, "unresolved": 2, "rate": 0.6}
    assert [e["name"] for e in result["unresolved_examples"]] == ["@ui/kit/button", "./missing"]


def test_typescript_base_url_and_hand_written_alias():
    sources = {
        "web/app/a.ts": "import { B } from 'app/b';\nimport { K } from '@ui/kit/button';\nimport r from 'rxjs';\n",
        "web/app/b.ts": "export const B = 1;\n",
        "packages/kit/src/lib/button/index.ts": "export const K = 1;\n",
    }
    tsconfig = '{"compilerOptions": {"baseUrl": "./web"}}'
    settings = {"tsconfig": "tsconfig.json", "aliases": {"@ui/kit/*": "packages/kit/src/lib/*"}}
    edges, result = resolve_ts(sources, tsconfig, settings=settings)
    assert edges == {("web/app/a.ts", "web/app/b.ts"): (0, 1),
                     ("web/app/a.ts", "packages/kit/src/lib/button/index.ts"): (1, 2)}
    assert (result["resolved"], result["heuristic"], result["external"], result["unresolved"]) == (1, 1, 1, 0)


def test_an_alias_written_by_hand_gives_a_heuristic_edge():
    from checky.thinkers.resolve_imports import TypeScriptResolver

    files = {"a/use.ts": {"language": "typescript", "imports": []}, "pkg/src/api.ts": {"language": "typescript", "imports": []}}
    tree = set(files)
    by_hand = TypeScriptResolver(files, tree, {"aliases": {"@pkg/ui": "pkg/src/api.ts"}}, {})
    assert by_hand.lookup("a/use.ts", "@pkg/ui") == ("resolved", "pkg/src/api.ts", True)
    from_tsconfig = TypeScriptResolver(files, tree, {}, {"paths": {"@pkg/ui": ["pkg/src/api.ts"]}})
    assert from_tsconfig.lookup("a/use.ts", "@pkg/ui") == ("resolved", "pkg/src/api.ts", False)
