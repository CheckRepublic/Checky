"""detector.disabled: what counts as switched off, and the findings on the example repo with a few more commits."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from checky.board.model import subject
from checky.board.store import Board
from checky.config import RepoConfig
from checky.gitrepo import GitRepo
from checky.runner.runner import Runner
from checky.thinkers.detector_disabled import DetectorDisabled, _date, switched_off
from tests.conftest import run_pipeline
from tests.fixtures.build_fixture import PKG, TEST, fixture_config_dict, java
from tests.thinkers.stage2_support import STAGE2, findings, frame_key, ranking
from tests.thinkers.test_test_map import FixtureSnapshots

ORDER_TEST = f"{TEST}/orders/OrderServiceTest.java"
TAX_TEST = f"{TEST}/billing/TaxCalculatorTest.java"
SPEC = "client/app/orders/order.component.spec.ts"
IMPORTS = [f"{PKG}.orders.service.OrderService", "org.junit.jupiter.api.Test"]
PLACES = '    @Test\n    void places() {\n        new OrderService().place("a");\n    }\n\n'
CANCEL = '        new OrderService().place("b");\n'
FIRST, SECOND, THIRD = "2026-10-10", "2026-10-17", "2026-10-24"


def test_java_markers_count_tests_and_carry_the_text_of_the_annotation():
    found = switched_off("java", b"""
class A {
  @Test void runs() { run(); }
  @Disabled("flaky, " + "see #12") @Test void b() { run(); }
  // TODO enable again
  @Disabled
  @Test
  void c() { assumeTrue(false); }
  @Test
  @Ignore // works alone
  void d() { run(); }
  @DisabledOnOs(OS.WINDOWS) @Test void onOneSystem() { run(); }
  @EnabledIfSystemProperty(named = "x", matches = "y") @Test void underACondition() { run(); }
  @Tag("slow") @Flaky("KAFKA-1") @Test void quarantined() { run(); }
  // @Disabled
  @Test void commentedOut() { run(); }
  @Disabled private void helper(String prefix) { run(); }
  @Disabled void _withoutTheAnnotation() { helper("x"); }
  @Disabled("the wrapped stream cannot seek") @Override @Test public void inherited() { run(); }
  @Disabled @Test void withoutAStatement() { /* later */ }
  @Disabled @BeforeEach void setUp() { run(); }
  @Nested @org.junit.Ignore class N {
    @ParameterizedTest void g() {}
    @Disabled @Test void h() { run(); }
    @RepeatedTest(3) void i() {}
    void helper() {}
  }
}
@Disabled("inherits its tests") class B extends Base { void helper() {} }
@Ignore class C { @Ignore @Test void only() { run(); } }
""")
    assert [(m["line"], m["end"], m["marker"], m["name"], m["group"], m["tests"], m["text"]) for m in found] == [
        (4, 4, "@Disabled", "b", False, 1, "flaky, see #12"),
        (6, 8, "@Disabled", "c", False, 1, "TODO enable again"),
        (10, 11, "@Ignore", "d", False, 1, "works alone"),
        (18, 18, "@Disabled", "_withoutTheAnnotation", False, 1, ""),  # its @Test gave way to the marker
        (22, 22, "@Ignore", "N", True, 2, ""),  # g and i: h carries its own marker
        (24, 24, "@Disabled", "N.h", False, 1, ""),  # a test in a nested class carries the name of that class
        (29, 29, "@Disabled", "B", True, 1, "inherits its tests"),  # no test method in the file: counts as one
        (30, 30, "@Ignore", "only", False, 1, ""),  # the class around it switches off nothing more and is left out
    ]
    assert switched_off("java", b"class A { @Test void a() { assumeTrue(false); } }") == []


def test_the_text_next_to_a_java_marker_comes_from_the_comments_at_the_head_of_the_test():
    found = switched_off("java", b'''
class A {
  int limit = 1; // set once
  @Disabled
  @Test void bare() { run(); }

  // ignore cause the id is immutable
  @Test
  @Disabled
  void above() { run(); }

  /*
   * Ignore this test now because it could be
   * a premature optimization
   */
  @Disabled
  @Test
  void block() { run(); }

  @Disabled
  @Test
  //call the tests of the other classes
  //can be ignored when all tests run
  public void between() { run(); }

  /**
   * Checks the upgrade of one directory.
   */
  @Disabled
  @Test void documented() { run(); }

  /**
   * Compares the speed of two ways to choose a node.
   *
   * The test prints numbers and asserts nothing. So it is disabled for now,
   * anyone who wants the numbers can enable it.
   */
  @Disabled
  @Test void measured() { run(); }

  // @Test
  @Ignore
  public void commentedOut() { run(); }

  // a remark that stands by itself

  @Disabled
  @Test void behindAGap() { run(); }

  // the comment loses against the annotation
  @Disabled("""
      waits for the new store""") @Test void textBlock() { run(); }
}
''')
    assert [(m["start"], m["line"], m["end"], m["name"], m["text"]) for m in found] == [
        (4, 4, 5, "bare", ""),  # the comment above stands behind other code
        # the lines shown start at the comment, the marker line stays the one Git is asked about
        (7, 9, 10, "above", "ignore cause the id is immutable"),
        (12, 16, 18, "block", "Ignore this test now because it could be a premature optimization"),
        (20, 20, 24, "between", "call the tests of the other classes can be ignored when all tests run"),
        (29, 29, 30, "documented", ""),  # a Javadoc block says what the test does
        # only its paragraph that speaks of the switch is taken, and the lines shown stay at the marker
        (38, 38, 39, "measured", "The test prints numbers and asserts nothing. So it is disabled for now, "
                                 "anyone who wants the numbers can enable it."),
        (41, 42, 43, "commentedOut", ""),  # an annotation that is commented out is no text
        (47, 47, 48, "behindAGap", ""),
        (51, 51, 52, "textBlock", "waits for the new store"),
    ]


def test_typescript_markers_count_tests_and_leave_conditions_out():
    found = switched_off("typescript", b"""
describe('x', () => {
  it('a', () => { expect(1).toBe(1); });
  // flaky on CI, see #77
  it.skip('b', () => { expect(1).toBe(1); });
  xit(`c`, () => {});
  it.skip.each([1, 2])('d %i', (n) => {});
  test('e', async () => { test.skip(); });
  test('f', async () => { test.skip(isCI, 'only on CI'); });
  it.skipIf(isCI)('g', () => {});
  it.todo('later');
  test.fixme('h', () => {});
});
describe.skip('y', () => { it('g', () => {}); test.each([1])('h', () => {}); xtest('i', () => {}); });
xdescribe('z', () => { for (const c of cases) { run(c); } });
/* the editor is rebuilt,
   see #80 */
test.describe.skip('editor', () => { test('opens', async () => {}); test('saves', async () => {}); });
""")
    assert [(m["start"], m["line"], m["marker"], m["name"], m["tests"], m["text"]) for m in found] == [
        (4, 5, "it.skip", "b", 1, "flaky on CI, see #77"),
        (6, 6, "xit", "c", 1, ""),
        (7, 7, "it.skip", "d %i", 1, ""),
        (14, 14, "describe.skip", "y", 2, ""),  # g and h: i carries its own marker
        (14, 14, "xtest", "i", 1, ""),
        (15, 15, "xdescribe", "z", 1, ""),  # no test found inside: counts as one
        (16, 18, "test.describe.skip", "editor", 2, "the editor is rebuilt, see #80"),  # the group form of Playwright
    ]


def commit(repo: Path, day: str, files: dict[str, str], message: str) -> str:
    for path, content in files.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(content, encoding="utf-8")
    git = ["git", "-C", str(repo), "-c", "user.name=Dan Demir", "-c", "user.email=dan@example.org",
           "-c", "commit.gpgsign=false"]
    env = {**os.environ, "GIT_AUTHOR_DATE": f"{day}T10:00:00+0000", "GIT_COMMITTER_DATE": f"{day}T10:00:00+0000"}
    subprocess.run([*git, "add", "-A"], check=True, env=env)
    subprocess.run([*git, "commit", "-qm", message], check=True, env=env)
    return subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture(scope="module")
def switched(shop, tmp_path_factory) -> dict:
    """The example repo with more commits. The first switches off a test in a file that exists, in a spec and
    in a new file. One adds a base class with a marker. The next only rewrites a marker and switches off one more
    test. The last moves a file."""
    repo = tmp_path_factory.mktemp("switched") / "shop"
    subprocess.run(["git", "clone", "-q", str(shop["repo"]), str(repo)], check=True)
    spec = (repo / SPEC).read_text(encoding="utf-8")
    first = commit(repo, FIRST, {
        ORDER_TEST: java("orders", "OrderServiceTest", [*IMPORTS, "org.junit.Ignore"],
                         PLACES + "    @Ignore\n    @Test\n    void cancels() {\n" + CANCEL + "    }"),
        TAX_TEST: java("billing", "TaxCalculatorTest", ["org.junit.jupiter.api.Disabled", "org.junit.jupiter.api.Test"],
                       "    @Test\n    void rounds() {\n    }\n\n    @Test\n    void adds() {\n    }",
                       annotations="@Disabled\n"),
        SPEC: spec.replace("});\n", "  // flaky on CI\n  it.skip('saves', () => expect(OrderComponent).toBeTruthy());\n});\n"),
    }, "Switch three tests off")
    # a base class that is kept from running by itself: its subclass runs the test, so nothing is switched off
    commit(repo, FIRST, {
        f"{TEST}/inventory/StockContractTest.java": java(
            "inventory", "StockContractTest", ["org.junit.jupiter.api.Disabled", "org.junit.jupiter.api.Test"],
            "    @Test\n    void reserves() {\n    }", annotations="@Disabled\n"),
        f"{TEST}/inventory/FastStockTest.java": "package com.example.shop.inventory;\n\n"
                                                 "class FastStockTest extends StockContractTest {\n}\n",
    }, "Add a contract test for stocks")
    second = commit(repo, SECOND, {
        ORDER_TEST: java("orders", "OrderServiceTest", [*IMPORTS, "org.junit.jupiter.api.Disabled"],
                         PLACES + '    @Test\n    @Disabled("waits for the cancel endpoint, see #21")\n'
                                  "    void cancels() {\n" + CANCEL + "    }\n\n"
                                  "    @Disabled\n    @Test\n    void refunds() {\n" + CANCEL + "    }"),
    }, "Move the order test to JUnit 5")
    moved = f"{TEST}/billing/tax/TaxCalculatorTest.java"
    (repo / moved).parent.mkdir(parents=True)
    (repo / TAX_TEST).rename(repo / moved)
    commit(repo, THIRD, {}, "Move the tax test")
    return {"repo": repo, "cache": shop["cache"], "first": first, "second": second, "moved": moved}


def config(switched: dict, test_modules: bool = True, **limits) -> RepoConfig:
    data = fixture_config_dict(switched["repo"], switched["cache"])
    if test_modules:  # test files belong to the module they test, as in the three analysed repositories
        data["modules"].append({"pattern": "server/src/test/java/com/example/shop/{module}/**", "group": "server"})
    data["snapshots"].insert(1, {"label": "first", "commit": switched["first"]})
    data["limits"] = {**data["limits"], **limits}
    return RepoConfig.model_validate(data)


def run(cfg: RepoConfig, board_file: Path):
    return run_pipeline(cfg, board_file, only=STAGE2 | {"detector.disabled"})


def test_one_finding_per_module_dated_by_the_commit_that_switched_the_test_off(switched, tmp_path):
    board, runner = run(config(switched), tmp_path / "board.sqlite")
    try:
        assert findings(board, runner, "t0", "disabled_tests") == {}
        head = findings(board, runner, "head", "disabled_tests")
        assert sorted(head) == ["disabled_tests:billing", "disabled_tests:client-orders", "disabled_tests:orders"]

        orders = head["disabled_tests:orders"]
        assert orders.subject == [subject("module", "orders"), subject("file", ORDER_TEST)]
        assert orders.payload["category"] == "testing"
        # the second commit turned @Ignore into @Disabled on another line: the test is off since the first
        assert orders.payload["title"] == f"2 tests switched off in orders, the oldest since {FIRST}"
        assert orders.summary == (f"{orders.payload['title']}. They are in 1 test file. 1 of them has no text next "
                                  f"to the marker.")
        assert orders.payload["measures"] == {
            "tests": 2, "markers": 2, "test_files": 1, "without_text": 1,
            "oldest_since": f"{FIRST}T10:00:00Z", "oldest_is_lower_bound": False}
        assert orders.payload["locations"] == [
            {"path": ORDER_TEST, "start": 14, "end": 15,
             "role": f"cancels: switched off since {FIRST} ({switched['first'][:10]}), next to the marker: "
                     f"waits for the cancel endpoint, see #21"},
            # the day is the one in UTC: the hash lets a reader look the commit up
            {"path": ORDER_TEST, "start": 19, "end": 21,
             "role": f"refunds: switched off since {SECOND} ({switched['second'][:10]}), no text next to the marker"},
        ]
        assert [(t["name"], t["marker"], t["since"][:10], t["commit"], t["at_least"])
                for t in orders.payload["details"]["tests"]] == [
            ("cancels", "@Disabled", FIRST, switched["first"], False),
            ("refunds", "@Disabled", SECOND, switched["second"], False)]
        assert orders.payload["action"].endswith("Start with the oldest, cancels in OrderServiceTest.java.")
        # the code shown starts at the marker and ends at the line that names the test
        spans = sorted(board.get(r.dst).payload["text"] for r in board.outgoing(orders.id, "evidence"))
        assert spans == ["    @Disabled\n    @Test\n    void refunds() {",
                         '    @Disabled("waits for the cancel endpoint, see #21")\n    void cancels() {']

        # a class counts with its tests, and Git follows the file the third commit moved
        billing = head["disabled_tests:billing"]
        assert billing.payload["title"] == f"2 tests switched off in billing, the oldest since {FIRST}"
        assert billing.payload["measures"]["markers"] == 1 and billing.payload["files"] == [switched["moved"]]
        assert billing.summary.endswith("They are in 1 test file. None has a text next to the marker.")
        assert billing.payload["locations"][0]["role"] == (
            f"TaxCalculatorTest (2 tests): switched off since {FIRST} ({switched['first'][:10]}), "
            f"no text next to the marker")

        client = head["disabled_tests:client-orders"]
        assert client.payload["title"] == f"1 test switched off in client-orders, since {FIRST}"
        assert client.summary.endswith("It has a text next to the marker.")
        # the lines shown start at the comment above the marker
        assert client.payload["locations"] == [
            {"path": SPEC, "start": 5, "end": 6,
             "role": f"saves: switched off since {FIRST} ({switched['first'][:10]}), next to the marker: flaky on CI"}]

        # one more disabled test in the module changes the finding and not its key
        before = findings(board, runner, "first", "disabled_tests")["disabled_tests:orders"]
        assert before.payload["title"] == f"1 test switched off in orders, since {FIRST}"
        assert before.payload["details"]["tests"][0]["marker"] == "@Ignore" and before.id != orders.id

        # ranked by the module tables of the module the tests belong to, with the lowest named severity
        ranked = {n.payload["finding_key"]: n.payload for n in ranking(board, runner, "head")}
        for key in head:
            assert ranked[key]["factors"]["severity"] == 0.3 and ranked[key]["missing"] == []
            assert ranked[key]["basis"] == {"reach": "module.fan_in", "activity": "module.churn_12m"}

        again, _ = run(config(switched), tmp_path / "again.sqlite")
        try:
            assert [n.id for n in again.notes("finding.candidate")] == [n.id for n in board.notes("finding.candidate")]
        finally:
            again.close()
    finally:
        board.close()


def test_test_files_outside_every_module_share_one_finding_without_reach(switched, tmp_path):
    board, runner = run(config(switched, test_modules=False), tmp_path / "board.sqlite")
    try:
        head = findings(board, runner, "head", "disabled_tests")
        assert sorted(head) == ["disabled_tests:(no module)", "disabled_tests:client-orders"]
        outside = head["disabled_tests:(no module)"]
        assert outside.payload["title"] == f"4 tests switched off in test files outside every module, the oldest since {FIRST}"
        assert outside.subject == [subject("file", switched["moved"]), subject("file", ORDER_TEST)]
        assert outside.payload["modules"] == [] and outside.payload["measures"]["test_files"] == 2
        ranked = next(n.payload for n in ranking(board, runner, "head") if n.payload["finding_key"] == outside.finding_key)
        assert ranked["missing"] == ["activity", "reach"] and ranked["factors"]["severity"] == 0.3
    finally:
        board.close()


def test_a_date_is_a_lower_bound_when_a_large_commit_brings_the_file(switched, tmp_path):
    # the first commit changed three files: with a limit of two, a file without an earlier version may have moved
    board, runner = run(config(switched, cochange_max_files=2), tmp_path / "board.sqlite")
    try:
        head = findings(board, runner, "head", "disabled_tests")
        billing = head["disabled_tests:billing"]
        assert billing.payload["title"] == f"2 tests switched off in billing, the oldest at least since {FIRST}"
        assert billing.payload["measures"]["oldest_is_lower_bound"] is True
        assert billing.payload["locations"][0]["role"].startswith("TaxCalculatorTest (2 tests): switched off at least since")
        # the order test existed before that commit: its date stays exact
        assert head["disabled_tests:orders"].payload["measures"]["oldest_is_lower_bound"] is False
    finally:
        board.close()


def test_a_date_is_a_lower_bound_where_the_history_of_the_clone_is_cut(switched, tmp_path):
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "2", f"file://{switched['repo']}", str(shallow)], check=True)
    git = GitRepo(shallow)
    try:
        head = git.rev_parse("HEAD")
        # the clone holds the second and the third commit: what the second one holds may be older than its history
        lines = git.blame(head, switched["moved"], [6])
        assert lines[6]["boundary"] is True and lines[6]["previous"] is None
        assert git.roots(head) == [switched["second"]]
    finally:
        git.close()
    full = GitRepo(switched["repo"])
    try:
        root, = full.roots(full.rev_parse("HEAD"))
        # the first commit of a complete history is no cut: the line is as old as Git says
        first = full.blame(root, "README.md", [1])[1]
        assert first == {"sha": root, "path": "README.md", "line": 1, "previous": None, "boundary": False,
                         "author_ts": first["author_ts"]}
    finally:
        full.close()

    data = fixture_config_dict(shallow, switched["cache"])
    data["snapshots"] = [{"label": "head", "ref": "main"}]
    data["compare"] = []
    board = Board(tmp_path / "board.sqlite")
    try:
        runner = Runner(RepoConfig.model_validate(data), board, thinkers=[FixtureSnapshots(), DetectorDisabled()],
                        log=lambda _m: None)
        assert all(line["status"] == "done" for line in runner.run())
        found = {n.finding_key: n for n in board.notes("finding.candidate", frames=[frame_key(runner, "head")])}
        outside = found["disabled_tests:(no module)"]
        assert outside.payload["title"] == (
            f"4 tests switched off in test files outside every module, the oldest at least since {SECOND}")
        assert [(t["name"], t["since"][:10], t["at_least"]) for t in outside.payload["details"]["tests"]] == [
            ("TaxCalculatorTest", SECOND, True), ("cancels", SECOND, True), ("refunds", SECOND, True)]
    finally:
        board.close()


def dated(tmp_path: Path, versions: list[str], path: str = "src/test/java/ATest.java") -> dict[str, tuple[str, bool]]:
    """One test file through commits on the first days of January 2026: since when its tests are off at the last."""
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    for day, content in enumerate(versions, start=1):
        commit(repo, f"2026-01-{day:02d}", {path: content}, f"version {day}")
    git = GitRepo(repo)
    try:
        head = git.rev_parse("HEAD")
        markers = switched_off("java", git.read(head, path))
        _date(git, head, path, "java", markers, lambda _sha: False)
        return {m["name"]: (m["since"][:10], m["at_least"]) for m in markers}
    finally:
        git.close()


def a_test(name: str, marker: str = "") -> str:
    return f"{marker}  @Test\n  void {name}() {{\n    run();\n  }}\n\n"


OFF = "  @Disabled\n"


def test_a_marker_line_another_test_left_behind_gives_a_lower_bound(tmp_path):
    # The third commit deletes the test a, which was off, and lets its marker stand above b. Git says the line
    # is from the second day, when b still ran. The finding does not take that day.
    versions = [f"class ATest {{\n{a_test('a')}{a_test('b')}}}\n",
                f"class ATest {{\n{a_test('a', OFF)}{a_test('b')}}}\n",
                f"class ATest {{\n{a_test('b', OFF)}}}\n"]
    assert dated(tmp_path, versions) == {"b": ("2026-01-03", True)}


def test_a_test_of_the_same_name_in_another_nested_class_keeps_its_own_date(tmp_path):
    def nested(first: str, second: str) -> str:
        return (f"class ATest {{\n  @Nested class X {{\n{a_test('a', first)}  }}\n"
                f"  @Nested class Y {{\n{a_test('a', second)}  }}\n}}\n")

    versions = [nested("", ""), nested(OFF, ""), nested(OFF, '  @Disabled("y")\n')]
    assert dated(tmp_path, versions) == {"X.a": ("2026-01-02", False), "Y.a": ("2026-01-03", False)}


def test_the_search_follows_a_file_whose_earlier_path_holds_a_quote(tmp_path):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    old, new = 'src/test/java/old dir/A "q" Test.java', "src/test/java/ATest.java"
    body = a_test("a", "  @Ignore\n") + "".join(a_test(f"t{n}") for n in range(8))
    first = commit(repo, "2026-01-01", {old: f"class ATest {{\n{body}}}\n"}, "Add the test, switched off")
    (repo / old).unlink()
    commit(repo, "2026-01-02", {new: f"class ATest {{\n{body.replace('@Ignore', '@Disabled')}}}\n"}, "Move to JUnit 5")
    git = GitRepo(repo)
    try:
        head = git.rev_parse("HEAD")
        # Git prints such a path between double quotes with the quotes escaped
        assert git.blame(head, new, [2])[2]["previous"] == (first, old)
        markers = switched_off("java", git.read(head, new))
        _date(git, head, new, "java", markers, lambda _sha: False)
        assert [(m["name"], m["since"][:10], m["commit"], m["at_least"]) for m in markers] == [
            ("a", "2026-01-01", first, False)]
    finally:
        git.close()



def test_blame_does_not_follow_the_git_configuration_of_the_user(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    path = "src/test/java/ATest.java"
    first = commit(repo, "2026-01-01", {path: f"class ATest {{\n{a_test('a', '  @Disabled\n')}}}\n"}, "Add the test")
    # a file the clone does not have: with it git blame ends with "could not open object name list"
    (tmp_path / "gitconfig").write_text("[blame]\n\tignoreRevsFile = .git-blame-ignore-revs\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    git = GitRepo(repo)
    try:
        assert git.blame(git.rev_parse("HEAD"), path, [2])[2]["sha"] == first
    finally:
        git.close()


def test_a_go_or_php_test_file_has_no_markers():
    assert switched_off("go", b'it.skip("legacy", func() {})\n') == []
    assert switched_off("php", b"<?php xit('a', function() {});\n") == []
    assert len(switched_off("typescript", b"it.skip('legacy', () => {});\n")) == 1
