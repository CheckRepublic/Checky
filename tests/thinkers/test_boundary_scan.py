"""boundary.scan: external imports, declared dependencies and provided packages of a snapshot."""

from __future__ import annotations

import json

import pytest

from checky.config import RepoConfig
from checky.thinkers.boundary_scan import (
    _use,
    java_package_and_type,
    npm_package,
    read_package_json,
    read_pom,
)
from fixtures.build_fixture import (
    STOREFRONT_JAVA,
    STOREFRONT_TEST,
    fixture_config_dict,
    storefront_config_dict,
)
from tests.conftest import run_pipeline
from tests.thinkers.test_test_map import shop_with_files

STAGE1 = {"feed.git", "feed.config", "parse.treesitter", "resolve.imports", "boundary.scan"}
CART = f"{STOREFRONT_JAVA}/cart/Cart.java"
CHECKOUT = f"{STOREFRONT_JAVA}/checkout/Checkout.java"
CART_TEST = f"{STOREFRONT_TEST}/cart/CartTest.java"


def head_boundary(board, runner):
    head = next(f for f in runner.frames if f.label == "head")
    note, = board.notes("code.boundary", frames=[head.key])
    return note, board.attachment(note)


@pytest.fixture(scope="module")
def shop_scan(shop, tmp_path_factory):
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    board, runner = run_pipeline(cfg, tmp_path_factory.mktemp("boundary") / "shop.sqlite", only=STAGE1)
    yield board, runner
    board.close()


@pytest.fixture(scope="module")
def storefront_scan(storefront, tmp_path_factory):
    cfg = RepoConfig.model_validate(storefront_config_dict(storefront["repo"], storefront["cache"]))
    board, runner = run_pipeline(cfg, tmp_path_factory.mktemp("boundary") / "storefront.sqlite", only=STAGE1)
    yield board, runner
    board.close()


def test_shop_requires_only_libraries_and_provides_its_production_packages(shop_scan):
    board, runner = shop_scan
    assert [(r["status"], r["rejected"]) for r in runner.report if r["thinker"] == "boundary.scan"] == [("done", 0)] * 2
    note, att = head_boundary(*shop_scan)
    assert note.level == 1 and note.subject == [{"type": "repo", "ref": "shop"}]
    assert sorted(att["requires"]["java"]) == ["org.junit.jupiter.api", "org.springframework.web.bind.annotation"]
    spring = att["requires"]["java"]["org.springframework.web.bind.annotation"]
    assert spring["types"] == {"*": 1} and spring["samples"][0]["name"] == "org.springframework.web.bind.annotation.*"
    junit = att["requires"]["java"]["org.junit.jupiter.api"]
    assert junit["types"] == {"Test": 1} and junit["test_files"] == [
        "server/src/test/java/com/example/shop/orders/OrderServiceTest.java"]
    assert junit["samples"] == [{"file": "server/src/test/java/com/example/shop/orders/OrderServiceTest.java",
                                 "line": 4, "name": "org.junit.jupiter.api.Test", "test": True, "type": "Test"}]
    # the TypeScript imports all resolve inside the repo
    assert att["requires"]["npm"] == {} and att["requires"]["declared"] == []
    java = att["provides"]["java"]
    assert java["com.example.shop.orders.api"] == ["OrderApi"]
    assert java["com.example.shop.billing.service"] == ["InvoiceReport", "InvoiceService", "TaxCalculator"]
    assert "com.example.shop.orders" not in java  # the package of the test only
    assert att["provides"]["npm"] == [] and att["provides"]["maven"] == []
    assert note.payload["counts"]["java_external_refs"] == 2
    assert [t["name"] for t in note.payload["top_external"]] == sorted(att["requires"]["java"])


def test_external_means_what_the_resolver_calls_external(shop_scan, storefront_scan):
    for board, runner in (shop_scan, storefront_scan):
        note, _att = head_boundary(board, runner)
        graph, = [g for g in board.notes("code.dependency_graph") if g.frame == note.frame]
        resolution = graph.payload["resolution"]["by_language"]
        assert note.payload["counts"]["java_external_refs"] == resolution["java"]["external"]
        npm = resolution.get("typescript", {}).get("external", 0)
        counts = note.payload["counts"]
        assert counts["npm_external_refs"] + counts["npm_not_packages"] == npm


def test_storefront_requires_the_shop_and_declares_it(storefront_scan):
    note, att = head_boundary(*storefront_scan)
    java = att["requires"]["java"]
    assert sorted(java) == ["com.example.shop.billing.api", "com.example.shop.orders.api",
                            "com.example.shop.orders.domain", "com.google.common.collect", "org.junit.jupiter.api"]
    orders = java["com.example.shop.orders.api"]
    assert (orders["refs"], orders["files"], orders["types"]) == (2, 2, {"OrderApi": 2})
    assert [(s["file"], s["line"]) for s in orders["samples"]] == [(CART, 3), (CHECKOUT, 3)]
    assert java["com.example.shop.billing.api"]["types"] == {"*": 1}
    assert java["com.example.shop.orders.domain"]["test_files"] == [CART_TEST]
    assert "com.example.storefront.cart" not in java  # Checkout imports Cart inside the repo
    assert att["provides"]["maven"] == [{"coordinate": "com.example:storefront", "path": "pom.xml", "line": 9}]
    # the ${project.groupId} dependency is skipped and counted
    assert att["requires"]["declared"] == [
        {"ecosystem": "maven", "name": "com.example:shop", "file": "pom.xml", "line": 11, "scope": "compile"},
        {"ecosystem": "maven", "name": "org.junit.jupiter:junit-jupiter", "file": "pom.xml", "line": 20, "scope": "test"},
    ]
    assert note.payload["counts"]["placeholders_skipped"] == 1
    assert note.payload["commit"] == next(f.commit for f in storefront_scan[1].frames if f.label == "head")


def test_the_same_input_gives_the_same_note(storefront, storefront_scan, tmp_path):
    cfg = RepoConfig.model_validate(storefront_config_dict(storefront["repo"], storefront["cache"]))
    board, runner = run_pipeline(cfg, tmp_path / "again.sqlite", only=STAGE1)
    again, att = head_boundary(board, runner)
    first, first_att = head_boundary(*storefront_scan)
    assert again.id == first.id and again.attachment_hash == first.attachment_hash
    assert json.dumps(att, sort_keys=False) == json.dumps(first_att, sort_keys=False)
    board.close()


def test_npm_and_maven_manifests_and_typescript_imports(shop_config, tmp_path):
    cfg = shop_with_files(shop_config, tmp_path / "repo", {
        "client/package.json": json.dumps({"name": "@example/shop-client", "dependencies": {"rxjs": "^7"},
                                           "devDependencies": {"@example/ui-kit": "1"}}, indent=2) + "\n",
        "package.json": '{\n  "name": "shop-root",\n  "private": true\n}\n',
        "client/app/orders/order.list.ts": (
            "import { map } from 'rxjs/operators';\nimport { Component } from '@angular/core';\n"
            "import { readFileSync } from 'node:fs';\nimport { Order } from './order.model';\n"
            "import { ApiService } from 'app/shared';\n\nexport const list = (o: Order) => [o];\n"),
        "server/pom.xml": (
            "<project>\n  <parent><groupId>com.example</groupId><artifactId>parent</artifactId></parent>\n"
            "  <artifactId>shop-server</artifactId>\n  <dependencies>\n"
            "    <dependency><groupId>${spring.group}</groupId><artifactId>spring-web</artifactId></dependency>\n"
            "  </dependencies>\n  <dependencyManagement><dependencies>\n"
            "    <dependency><groupId>com.example</groupId><artifactId>bom-only</artifactId></dependency>\n"
            "  </dependencies></dependencyManagement>\n  <build><plugins><plugin><dependencies>\n"
            "    <dependency><groupId>com.example</groupId><artifactId>plugin-only</artifactId></dependency>\n"
            "  </dependencies></plugin></plugins></build>\n  <profiles><profile><dependencies>\n"
            "    <dependency><groupId>com.example</groupId><artifactId>in-profile</artifactId></dependency>\n"
            "  </dependencies></profile></profiles>\n</project>\n"),
        "server/src/test/resources/pom.xml": "<project><artifactId>not xml",  # test input: never read
        "broken/package.json": "{not json",
    })
    board, runner = run_pipeline(cfg, tmp_path / "board.sqlite", only=STAGE1)
    note, att = head_boundary(board, runner)
    assert att["requires"]["npm"]["rxjs"]["samples"] == [
        {"file": "client/app/orders/order.list.ts", "line": 1, "name": "rxjs/operators", "test": False}]
    assert sorted(att["requires"]["npm"]) == ["@angular/core", "rxjs"]  # node: built-ins and repo paths are not
    assert att["provides"]["npm"] == [
        {"name": "@example/shop-client", "path": "client/package.json", "line": 2, "private": False},
        {"name": "shop-root", "path": "package.json", "line": 2, "private": True}]
    assert att["provides"]["maven"] == [{"coordinate": "com.example:shop-server", "path": "server/pom.xml", "line": 3}]
    assert att["requires"]["declared"] == [
        {"ecosystem": "maven", "name": "com.example:in-profile", "file": "server/pom.xml", "line": 14, "scope": "compile"},
        {"ecosystem": "npm", "name": "@example/ui-kit", "file": "client/package.json", "line": 7,
         "scope": "devDependencies"},
        {"ecosystem": "npm", "name": "rxjs", "file": "client/package.json", "line": 4, "scope": "dependencies"},
    ]
    counts = note.payload["counts"]
    assert (counts["placeholders_skipped"], counts["manifests_unreadable"]) == (1, 1)
    run, = [r for r in runner.report if r["thinker"] == "boundary.scan" and r["frame"] == "head"]
    assert run["status"] == "done" and run["rejected"] == 1
    board.close()


def test_pom_without_any_group_and_with_a_placeholder_coordinate():
    assert read_pom(b"<project><artifactId>a</artifactId></project>")["coordinate"] is None
    found = read_pom(b"<project><groupId>g</groupId><artifactId>${name}</artifactId></project>")
    assert (found["coordinate"], found["placeholders"]) == (None, 1)
    own = read_pom(b"<project><parent><groupId>p</groupId></parent><groupId>g</groupId>"
                   b"<artifactId>a</artifactId></project>")
    assert own["coordinate"] == "g:a"  # the project's own groupId wins over the parent's
    latin = read_pom('<?xml version="1.0" encoding="ISO-8859-1"?>\n<project><groupId>grü</groupId>'
                     '<artifactId>a</artifactId></project>'.encode("latin-1"))
    assert latin["coordinate"] == "grü:a" and latin["line"] == 2


def test_package_json_without_name_and_not_an_object():
    assert read_package_json('{"dependencies": {"a": "1"}}')["name"] is None
    with pytest.raises(ValueError):
        read_package_json("[1]")


def test_names_of_packages():
    assert java_package_and_type("org.junit.Assert.assertEquals") == ("org.junit", "Assert")
    assert java_package_and_type("a.b.Outer.Inner") == ("a.b", "Outer")
    assert java_package_and_type("foo.bar") == ("foo", "bar")
    assert npm_package("@scope/name/deep/path") == "@scope/name"
    assert npm_package("lodash/fp") == "lodash"


def test_samples_are_sorted_by_file_and_line_and_capped():
    refs = [(f"f{i % 3}.java", 10 - i, f"a.b.T{i}", f"T{i % 2}") for i in range(8)]
    use = _use(refs, {"f1.java"}, java=True)
    assert use["refs"] == 8 and use["files"] == 3 and use["test_files"] == ["f1.java"]
    assert [(s["file"], s["line"]) for s in use["samples"]] == [
        ("f0.java", 4), ("f0.java", 7), ("f0.java", 10), ("f1.java", 3), ("f1.java", 6)]
    assert use["types"] == {"T0": 4, "T1": 4}
    assert use["type_files"] == {"T0": ["f0.java", "f1.java", "f2.java"], "T1": ["f0.java", "f1.java", "f2.java"]}


def test_imports_of_the_members_of_a_type_land_in_its_package(shop_config, tmp_path):
    uses = "server/src/main/java/com/example/shop/orders/Uses.java"
    cfg = shop_with_files(shop_config, tmp_path / "repo", {uses: (
        "package com.example.shop.orders;\n\nimport com.foo.Outer.*;\nimport static com.foo.Util.max;\n"
        "import static com.foo.Util.*;\nimport com.bar.*;\nimport com.baz.Holder.Inner;\n\n"
        "public class Uses {}\n")})
    board, runner = run_pipeline(cfg, tmp_path / "board.sqlite", only=STAGE1)
    _note, att = head_boundary(board, runner)
    java = att["requires"]["java"]
    assert "com.foo.Outer" not in java and "com.foo.Util" not in java
    assert java["com.foo"]["types"] == {"Outer": 1, "Util": 2}
    assert [(s["line"], s["name"], s["type"]) for s in java["com.foo"]["samples"]] == [
        (3, "com.foo.Outer.*", "Outer"), (4, "com.foo.Util.max", "Util"), (5, "com.foo.Util.*", "Util")]
    assert java["com.bar"]["types"] == {"*": 1}  # a wildcard of a package still names no type
    assert java["com.baz"]["types"] == {"Holder": 1}
    board.close()


def test_typescript_path_aliases_are_no_npm_packages(shop_config, tmp_path):
    cfg = shop_with_files(shop_config, tmp_path / "repo", {"client/app/orders/aliased.ts": (
        "import { a } from '@/x/y';\nimport { b } from '~/a';\nimport { c } from '#internal/x';\n"
        "import { d } from 'lodash/fp';\nimport { e } from '@acme/ui/button';\nimport { f } from 'Upper';\n"
        "import { g } from '_private';\n\nexport const all = [a, b, c, d, e, f, g];\n")})
    board, runner = run_pipeline(cfg, tmp_path / "board.sqlite", only=STAGE1)
    note, att = head_boundary(board, runner)
    assert sorted(att["requires"]["npm"]) == ["@acme/ui", "lodash"]
    assert {t["name"] for t in note.payload["top_external"] if t["ecosystem"] == "npm"} == {"@acme/ui", "lodash"}
    counts = note.payload["counts"]
    assert (counts["npm_external_refs"], counts["npm_not_packages"]) == (2, 5)
    graph, = [g for g in board.notes("code.dependency_graph") if g.frame == note.frame]
    assert counts["npm_external_refs"] + counts["npm_not_packages"] == \
        graph.payload["resolution"]["by_language"]["typescript"]["external"]
    board.close()


def test_npm_names():
    assert [npm_package(s) for s in ("@/x/y", "~/a", "#internal/x", "@scope", "Upper", ".hidden", "_x")] == [None] * 7
    assert [npm_package(s) for s in ("@types/node", "lodash.merge/x", "3d-view", "@a/b/c")] == [
        "@types/node", "lodash.merge", "3d-view", "@a/b"]


def test_every_type_keeps_a_sample():
    refs = [(f"A{i}.java", 1, "x.y.A", "A") for i in range(6)] + [("Z.java", 9, "x.y.B", "B"), ("Z.java", 10, "x.y.B", "B")]
    use = _use(refs, set(), java=True)
    assert [(s["file"], s["type"]) for s in use["samples"]] == [
        ("A0.java", "A"), ("A1.java", "A"), ("A2.java", "A"), ("A3.java", "A"), ("A4.java", "A"), ("Z.java", "B")]
