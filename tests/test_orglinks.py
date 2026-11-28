"""The org join: edges between repos from their code.boundary attachments."""

from __future__ import annotations

from checky.config import RepoConfig
from checky.export import frames_from_board
from checky.orglinks import link_repos
from checky.thinkers.boundary_scan import _use, java_package_and_type
from fixtures.build_fixture import STOREFRONT_JAVA, storefront_config_dict
from tests.conftest import run_pipeline

EDGE_FIELDS = {"src", "dst", "kind", "weight", "files", "exact", "package", "test_only", "packages", "consumer_note",
               "provider_note", "consumer_commit", "provider_commit", "samples"}


def java(*refs: tuple[str, int, str, str], tests: tuple[str, ...] = ()) -> dict:
    """requires.java of a consumer from (file, line, import name, type) references, as boundary.scan builds it."""
    by_package: dict[str, list] = {}
    for file, line, name, type_ in refs:
        package = name[:-2] if type_ == "*" else java_package_and_type(name)[0]
        by_package.setdefault(package, []).append((file, line, name, type_))
    return {p: _use(r, set(tests), java=True) for p, r in sorted(by_package.items())}


def repo(name: str, provides_java: dict | None = None, requires_java: dict | None = None, npm: list | None = None,
         maven: list | None = None, requires_npm: dict | None = None, declared: list | None = None) -> dict:
    return {"note_id": f"n_{name}", "commit": f"{name}-sha",
            "attachment": {"provides": {"java": provides_java or {}, "npm": npm or [], "maven": maven or []},
                           "requires": {"java": requires_java or {}, "npm": requires_npm or {},
                                        "declared": declared or []}}}


def test_exact_and_package_references():
    result = link_repos({
        "lib": repo("lib", {"a.b": ["T"]}),
        "app": repo("app", requires_java=java(("X.java", 3, "a.b.T", "T"), ("X.java", 4, "a.b.U", "U"),
                                              ("Y.java", 2, "a.b.*", "*"))),
    })
    edge, = result["edges"]
    assert set(edge) == EDGE_FIELDS
    assert (edge["src"], edge["dst"], edge["kind"]) == ("app", "lib", "java_import")
    assert (edge["weight"], edge["exact"], edge["package"], edge["files"]) == (3, 1, 2, 2)
    assert edge["packages"] == ["a.b"] and edge["test_only"] is False
    assert (edge["consumer_note"], edge["provider_note"]) == ("n_app", "n_lib")
    assert (edge["consumer_commit"], edge["provider_commit"]) == ("app-sha", "lib-sha")
    assert edge["samples"] == [{"file": "X.java", "line": 3, "name": "a.b.T"}, {"file": "X.java", "line": 4, "name": "a.b.U"},
                               {"file": "Y.java", "line": 2, "name": "a.b.*"}]
    assert (result["ambiguous"], result["unmatched_declared"]) == (0, 0)


def test_several_providers_link_only_by_a_type_one_of_them_declares():
    result = link_repos({
        "one": repo("one", {"x.y": ["Only", "Both"]}),
        "two": repo("two", {"x.y": ["Both"]}),
        "app": repo("app", requires_java=java(("A.java", 1, "x.y.Only", "Only"), ("A.java", 2, "x.y.Both", "Both"),
                                              ("B.java", 1, "x.y.*", "*"), ("B.java", 2, "x.y.None", "None"))),
    })
    edge, = result["edges"]
    assert (edge["dst"], edge["weight"], edge["exact"], edge["package"], edge["files"]) == ("one", 1, 1, 0, 1)
    assert edge["samples"] == [{"file": "A.java", "line": 1, "name": "x.y.Only"}]
    assert result["ambiguous"] == 3  # Both, the wildcard and None: no edge for them


def test_an_edge_of_later_types_still_has_samples():
    # six references of A come first, and the edge to the provider of B is made of B alone
    result = link_repos({
        "one": repo("one", {"x.y": ["A"]}),
        "two": repo("two", {"x.y": ["B"]}),
        "app": repo("app", requires_java=java(*[(f"A{i}.java", 1, "x.y.A", "A") for i in range(6)],
                                              ("Z.java", 4, "x.y.B", "B"))),
    })
    assert [(e["dst"], e["weight"], e["samples"]) for e in result["edges"]] == [
        ("one", 6, [{"file": f"A{i}.java", "line": 1, "name": "x.y.A"} for i in range(5)]),
        ("two", 1, [{"file": "Z.java", "line": 4, "name": "x.y.B"}])]


def test_imports_of_the_members_of_a_type_link_by_that_type():
    # as boundary.scan records `import x.y.Outer.*;` and `import static x.y.Util.max;`: package x.y, the type
    result = link_repos({
        "one": repo("one", {"x.y": ["Outer"]}),
        "two": repo("two", {"x.y": ["Util"]}),
        "app": repo("app", requires_java=java(("A.java", 3, "x.y.Outer.*", "Outer"), ("A.java", 4, "x.y.Util.max", "Util"))),
    })
    assert [(e["dst"], e["exact"], e["packages"], e["samples"][0]["name"]) for e in result["edges"]] == [
        ("one", 1, ["x.y"], "x.y.Outer.*"), ("two", 1, ["x.y"], "x.y.Util.max")]
    assert result["ambiguous"] == 0


def test_ignored_packages_and_names_are_never_linked():
    boundaries = {
        "lib": repo("lib", {"a.b": ["T"], "a.b.c": ["T"], "a.bc": ["T"]}, npm=[{"name": "@acme/ui", "path": "p", "line": 1}]),
        "app": repo("app", requires_java=java(("X.java", 1, "a.b.T", "T"), ("X.java", 2, "a.b.c.T", "T"),
                                              ("X.java", 3, "a.bc.T", "T")),
                    requires_npm={"@acme/ui": _use([("x.ts", 1, "@acme/ui", "")], set(), java=False)}),
    }
    edge, = link_repos(boundaries, ["a.b", "@acme"])["edges"]
    assert edge["packages"] == ["a.bc"]  # a.b and a.b.c are below the ignored prefix, a.bc is not
    assert len(link_repos(boundaries, [])["edges"]) == 2


def test_a_repo_never_links_to_itself():
    result = link_repos({"app": repo("app", {"a.b": ["T"]}, requires_java=java(("X.java", 1, "a.b.T", "T")),
                                     maven=[{"coordinate": "g:app", "path": "pom.xml", "line": 3}],
                                     declared=[{"ecosystem": "maven", "name": "g:app", "file": "m/pom.xml", "line": 5}])})
    assert result == {"edges": [], "ambiguous": 0, "unmatched_declared": 0}


def test_test_only_when_every_referencing_file_is_test_code():
    lib = repo("lib", {"a.b": ["T"], "c.d": ["T"]})
    only_tests = link_repos({"lib": lib, "app": repo("app", requires_java=java(
        ("XTest.java", 1, "a.b.T", "T"), tests=("XTest.java",)))})
    assert only_tests["edges"][0]["test_only"] is True
    mixed = link_repos({"lib": lib, "app": repo("app", requires_java=java(
        ("XTest.java", 1, "a.b.T", "T"), ("X.java", 1, "c.d.T", "T"), tests=("XTest.java",)))})
    assert mixed["edges"][0]["test_only"] is False


def test_npm_and_maven_kinds():
    ui = _use([("b.ts", 9, "@acme/ui/button", ""), ("a.ts", 2, "@acme/ui", "")], {"b.ts"}, java=False)
    result = link_repos({
        "lib": repo("lib", npm=[{"name": "@acme/ui", "path": "package.json", "line": 2, "private": False},
                                {"name": "lib-root", "path": "x/package.json", "line": 2, "private": True}],
                    maven=[{"coordinate": "com.acme:lib", "path": "pom.xml", "line": 7}]),
        "app": repo("app", requires_npm={"@acme/ui": ui}, declared=[
            {"ecosystem": "maven", "name": "com.acme:lib", "file": "pom.xml", "line": 12, "scope": "test"},
            {"ecosystem": "maven", "name": "com.acme:gone", "file": "pom.xml", "line": 16, "scope": "compile"},
            {"ecosystem": "maven", "name": "org.junit:junit", "file": "pom.xml", "line": 20, "scope": "test"},
            {"ecosystem": "npm", "name": "@acme/ui", "file": "package.json", "line": 5, "scope": "dependencies"},
            {"ecosystem": "npm", "name": "@acme/missing", "file": "package.json", "line": 6, "scope": "dependencies"},
            {"ecosystem": "npm", "name": "lib-root", "file": "package.json", "line": 7, "scope": "dependencies"},
        ]),
    })
    by_kind = {e["kind"]: e for e in result["edges"]}
    assert [e["kind"] for e in result["edges"]] == ["maven_dependency", "npm_dependency", "npm_import"]
    imp = by_kind["npm_import"]
    assert (imp["weight"], imp["exact"], imp["files"], imp["packages"], imp["test_only"]) == (2, 2, 2, ["@acme/ui"], False)
    assert [s["file"] for s in imp["samples"]] == ["a.ts", "b.ts"]
    mvn = by_kind["maven_dependency"]
    assert (mvn["weight"], mvn["packages"], mvn["test_only"]) == (1, ["com.acme:lib"], True)
    assert mvn["samples"] == [{"file": "pom.xml", "line": 12, "name": "com.acme:lib"}]
    assert by_kind["npm_dependency"]["test_only"] is False
    # com.acme:gone and @acme/missing look like the org's own; junit is a library, lib-root is private
    assert result["unmatched_declared"] == 2


def test_two_providers_of_one_npm_name_draw_no_edge():
    npm = [{"name": "dup", "path": "package.json", "line": 2, "private": False}]
    result = link_repos({"a": repo("a", npm=npm), "b": repo("b", npm=npm), "app": repo("app", requires_npm={
        "dup": _use([("x.ts", 1, "dup", "")], set(), java=False)})})
    assert result == {"edges": [], "ambiguous": 1, "unmatched_declared": 0}


def test_edges_and_samples_are_sorted_and_capped_whatever_the_input_order():
    refs = [(f"F{i}.java", 10 - i, "a.b.T", "T") for i in range(7)]
    boundaries = {
        "zeta": repo("zeta", requires_java=java(*refs)),
        "lib": repo("lib", {"a.b": ["T"]}),
        "alpha": repo("alpha", requires_java=java(*reversed(refs))),
    }
    result = link_repos(boundaries)
    assert [(e["src"], e["dst"]) for e in result["edges"]] == [("alpha", "lib"), ("zeta", "lib")]
    samples = result["edges"][0]["samples"]
    assert [s["file"] for s in samples] == ["F0.java", "F1.java", "F2.java", "F3.java", "F4.java"]
    assert link_repos(dict(reversed(boundaries.items()))) == result


def last_key_boundary(board) -> dict:
    """The code.boundary note of the last key snapshot of a board, as the org export reads it."""
    snapshots = sorted((f for f in frames_from_board(board) if f.type == "snapshot" and f.key_frame),
                       key=lambda f: f.date or "")
    note, = board.notes("code.boundary", frames=[snapshots[-1].key])
    return {"note_id": note.id, "commit": note.payload["commit"], "attachment": board.attachment(note)}


def test_storefront_uses_the_shop(shop_board, storefront, tmp_path):
    cfg = RepoConfig.model_validate(storefront_config_dict(storefront["repo"], storefront["cache"]))
    board, runner = run_pipeline(cfg, tmp_path / "storefront.sqlite",
                                 only={"feed.git", "feed.config", "parse.treesitter", "boundary.scan"})
    shop = last_key_boundary(shop_board[0])
    front = last_key_boundary(board)
    result = link_repos({"shop": shop, "storefront": front})
    edge, = result["edges"]
    assert (edge["src"], edge["dst"], edge["kind"]) == ("storefront", "shop", "java_import")
    assert (edge["weight"], edge["exact"], edge["package"], edge["files"], edge["test_only"]) == (4, 3, 1, 3, False)
    assert edge["packages"] == ["com.example.shop.billing.api", "com.example.shop.orders.api",
                                "com.example.shop.orders.domain"]
    assert edge["samples"][0] == {"file": f"{STOREFRONT_JAVA}/cart/Cart.java", "line": 3,
                                  "name": "com.example.shop.orders.api.OrderApi"}
    head = next(f for f in runner.frames if f.label == "head")
    assert edge["consumer_commit"] == head.commit == front["commit"]
    assert edge["provider_commit"] == shop["commit"] and edge["provider_note"] == shop["note_id"]
    # storefront declares com.example:shop, which no repo provides: the shop has no pom.xml
    assert result["unmatched_declared"] == 1 and result["ambiguous"] == 0
    board.close()
