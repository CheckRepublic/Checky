"""module.facts: measured facts per module at a key snapshot, for the colours of the module map.

The example repository gives one full run. The exact counts come from stub thinkers that write the dependency
graph, the test map, the ownership table and the events directly.
"""

import json
from datetime import timedelta

from checky.board.model import subject
from checky.runner.manifest import Thinker, needs
from checky.thinkers.module_facts import BUG_RULE, ModuleFacts
from tests.thinkers.test_news_facts import HEAD, at, days_before
from tests.thinkers.test_test_map import run

NAMES = ("alpha", "beta", "gamma", *(f"m{i}" for i in range(1, 8)))  # ten modules: m1..m7 have no files
FILES = {"a1": "alpha", "a2": "alpha", "a3": "alpha", "a4": "alpha", "b1": "beta", "b2": "beta", "g1": "gamma",
         "README.md": None, "at1": "alpha"}
TEST_FILES = {"at1"}  # a test file the graph places in alpha: no production file, so no count of alpha
LOC = {"alpha": 2000, "beta": 500}  # gamma and the others: 0 lines


class Snapshot(Thinker):
    """At head: the dependency graph (alpha uses beta), and when asked the test map and the ownership table."""

    id, level, stage, frame = "stub.snapshot", 1, 1, "snapshot"
    consumes = needs("git.commit")
    produces = ("code.dependency_graph", "code.test_map", "history.ownership")

    def __init__(self, tests=True, owners=True):
        self.tests, self.owners = tests, owners

    def run(self, ctx):
        if ctx.frame.label != "head":
            return
        seed, repo, paths = ctx.inputs("git.commit")[:1], [subject("repo", ctx.repo.name)], list(FILES)
        ctx.emit(ctx.note(
            "code.dependency_graph", "Graph at head.", repo,
            {"commit": ctx.frame.commit, "module_edges": [{"src": "alpha", "dst": "beta", "weight": 1}],
             "modules": [{"name": n, "group": "server", "files": 0, "loc": LOC.get(n, 0)} for n in NAMES]},
            attachment={"files": paths, "modules": list(NAMES), "edges": [],
                        "file_module": [NAMES.index(FILES[p]) if FILES[p] else -1 for p in paths],
                        "file_test": [int(p in TEST_FILES) for p in paths]}), sources=seed)
        if self.tests:  # a2 has an empty list: no reference
            ctx.emit(ctx.note("code.test_map", "Tests at head.", repo,
                              {"tests": 2, "referenced_files": 2, "unreferenced_files": 5},
                              attachment={"file_tests": {"a1": ["t1"], "a2": []}, "http_tests": {"b1": ["t2"]}}),
                     sources=seed)
        if self.owners:
            rows = {"a1": 1, "a2": 2, "a3": 1, "b1": 1}
            ctx.emit(ctx.note("history.ownership", "Owners at head.", repo,
                              {"window_from": "2020-01-01T00:00:00Z", "window_to": ctx.frame.date, "files": 4},
                              attachment={"files": {p: {"authors": n, "top_author": "Ada", "top_share": 1.0}
                                                    for p, n in rows.items()}}), sources=seed)


def change(number, merged, modules, labels=(), issues=(), commit=None) -> dict:
    """``commit="to"``: the change holds the commit of the newest snapshot."""
    return {"number": number, "merged": merged, "modules": list(modules), "labels": list(labels),
            "issues": list(issues), "commit": commit}


def review(number, merged, thin=False, bot=False) -> dict:
    return {"change_id": f"pr:{number}", "pr_number": number, "merged_at": merged, "author": "ada-login",
            "thin": thin, "bot": bot}


class Events(Thinker):
    """The events of a test: one commit per change, the changes, their review records and the issues."""

    id, type, level, frame = "stub.events", "feeder", 0, "repo"
    produces = ("git.commit", "change", "change.review", "github.issue")

    def __init__(self, changes=(), reviews=(), issues=()):
        self.changes, self.reviews, self.issues = changes, reviews, issues

    def fingerprint(self, ctx):
        return [list(self.changes), list(self.reviews), list(self.issues)]

    def run(self, ctx):
        self._commit(ctx, "f" * 40, HEAD)
        head, emitted = ctx.snapshot_frames()[-1].commit, {}
        for item in self.changes:
            number = item["number"]
            sha = head if item["commit"] == "to" else f"{number:040x}"
            commit = self._commit(ctx, sha, item["merged"])
            emitted[number] = ctx.emit(ctx.note("change", f"Change {number}.", [subject("pr", str(number))],
                              {"change_id": f"pr:{number}", "title": f"Change {number}", "pr_number": number,
                               "commits": [sha], "merged_at": item["merged"], "modules": item["modules"],
                               "labels": item["labels"], "issue_numbers": item["issues"], "authors": ["Ada"]},
                              valid_from=item["merged"]), sources=[commit])
        for payload in self.reviews:
            ctx.emit(ctx.note("change.review", f"Review {payload['pr_number']}.",
                              [subject("pr", str(payload["pr_number"]))], payload, valid_from=payload["merged_at"]),
                     sources=[emitted[payload["pr_number"]]])
        for number, labels in self.issues:
            url = f"https://github.com/example/shop/issues/{number}"
            ctx.emit(ctx.note("github.issue", f"Issue {number}.", [subject("issue", str(number))],
                              {"number": number, "title": f"Issue {number}", "author": "ben", "labels": list(labels),
                               "created_at": days_before(HEAD, 30), "url": url},
                              valid_from=days_before(HEAD, 30), locator={"url": url}))

    @staticmethod
    def _commit(ctx, sha, date):
        return ctx.emit(ctx.note("git.commit", f"Commit {sha[:8]}.", [subject("commit", sha)],
                                 {"sha": sha, "author_name": "Ada", "author_key": "a", "author_date": date,
                                  "subject": f"Commit {sha[:8]}", "files": [], "n_files": 0},
                                 valid_from=date, locator={"commit": sha}))


def facts(cfg, board, *thinkers) -> dict:
    """The payload of the one module.facts note the stubs lead to."""
    run(cfg, board, *thinkers, ModuleFacts())
    note, = board.notes("module.facts")
    return note.payload


def by_module(payload: dict) -> dict[str, dict]:
    return {row["module"]: row for row in payload["modules"]}


INSIDE, BEFORE, AFTER = days_before(HEAD, 10), days_before(HEAD, 400), days_before(HEAD, -1)
CHANGES = [
    change(1, INSIDE, ("alpha", "beta"), labels=("Bug",)),
    change(2, INSIDE, ("alpha", "beta"), issues=(50,)),  # names a bug report
    change(3, INSIDE, ("alpha", "beta"), issues=(51,)),  # names an issue that is no bug report
    *(change(n, INSIDE, ("alpha", "beta")) for n in (4, 5, 6)),
    change(7, INSIDE, ("alpha",), labels=("BugFix",)),
    change(8, INSIDE, ("alpha", "beta", "gamma", "gone")),  # a module that is not in the graph does not count
    change(9, BEFORE, ("alpha",), labels=("bug",)),  # before the window
    change(10, INSIDE, NAMES),  # ten modules: a sweep, no pair
    change(11, AFTER, ("gamma",), commit="to"),  # the merge of the snapshot commit, seconds later: inside
    change(12, AFTER, ("gamma",)),  # after the snapshot
]
REVIEWS = [
    *(review(n, INSIDE, thin=n <= 3) for n in range(1, 7)),
    review(7, INSIDE, thin=True, bot=True),  # a bot: a record, no reviewed pull request of people
    review(9, BEFORE, thin=True),  # before the window
]


def test_counts_per_module_follow_the_window_the_bug_rule_and_the_review_records(shop_config, board):
    p = facts(shop_config, board, Snapshot(), Events(CHANGES, REVIEWS, [(50, ("BUG",)), (51, ("feature",))]))
    window_to = at(HEAD)
    assert (p["window_from"], p["window_to"]) == (
        (window_to - timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ"), window_to.strftime("%Y-%m-%dT%H:%M:%SZ"))
    assert [row["module"] for row in p["modules"]] == sorted(NAMES)
    rows = by_module(p)
    assert rows["alpha"] == {
        "module": "alpha", "files": 4, "loc": 2000, "tested_files": 1, "tested_share": 0.25,
        "one_author_files": 2, "one_author_share": 0.5, "changes": 9, "bug_fixes": 3, "bug_fixes_per_kloc": 1.5,
        "review_prs": 6, "thin_prs": 3, "thin_share": 0.5}
    assert rows["beta"] == {
        "module": "beta", "files": 2, "loc": 500, "tested_files": 1, "tested_share": 0.5,
        "one_author_files": 1, "one_author_share": 0.5, "changes": 8, "bug_fixes": 2, "bug_fixes_per_kloc": 4.0,
        "review_prs": 6, "thin_prs": 3, "thin_share": 0.5}
    # gamma: no lines (no rate), fewer than five reviewed pull requests (no share), and the merge of the snapshot
    assert rows["gamma"] == {
        "module": "gamma", "files": 1, "loc": 0, "tested_files": 0, "tested_share": 0.0,
        "one_author_files": 0, "one_author_share": 0.0, "changes": 3, "bug_fixes": 0, "bug_fixes_per_kloc": None,
        "review_prs": 0, "thin_prs": 0, "thin_share": None}
    assert rows["m1"]["files"] == 0 and rows["m1"]["tested_share"] is None and rows["m1"]["changes"] == 1
    assert p["bug_rule"] == BUG_RULE and p["bugs_measured"] is True
    assert p["cochange"] == {"min_shared": 5, "max_modules": 8, "changes": 7, "skipped_wide": 1, "pairs": [
        {"a": "alpha", "b": "beta", "shared": 7, "share": 0.875, "depends": True}]}
    assert p["coverage"] == {"test_map": True, "ownership": True, "review_records": 7, "issues": True}
    # privacy: no name or login of a person
    text = json.dumps(p)
    assert "Ada" not in text and "ada-login" not in text and "ben" not in text


def test_a_missing_input_gives_null_fields_and_no_failure(shop_config, board):
    plain = [change(1, INSIDE, ("alpha", "beta")), change(2, INSIDE, ("alpha",))]
    p = facts(shop_config, board, Snapshot(tests=False, owners=False), Events(plain))
    alpha = by_module(p)["alpha"]
    assert p["bugs_measured"] is False and alpha["bug_fixes"] is None and alpha["bug_fixes_per_kloc"] is None
    assert alpha["tested_files"] is None and alpha["tested_share"] is None
    assert alpha["one_author_files"] is None and alpha["one_author_share"] is None
    assert (alpha["changes"], alpha["review_prs"], alpha["thin_share"]) == (2, 0, None)
    assert p["coverage"] == {"test_map": False, "ownership": False, "review_records": 0, "issues": False}
    assert p["cochange"]["pairs"] == [] and p["cochange"]["changes"] == 1


def test_a_label_on_any_change_measures_bugs_without_issues(shop_config, board):
    p = facts(shop_config, board, Snapshot(), Events([change(1, BEFORE, ("beta",), labels=("bug",)),
                                                      change(2, INSIDE, ("alpha",))]))
    assert p["bugs_measured"] is True and by_module(p)["alpha"]["bug_fixes"] == 0


def test_one_note_per_key_snapshot_with_a_graph_on_the_example(shop_board):
    board, _runner = shop_board
    graphs = {n.frame: n for n in board.notes("code.dependency_graph")}
    notes = board.notes("module.facts")
    assert notes and {n.frame for n in notes} <= set(graphs)
    for note in notes:
        p = note.payload
        names = sorted(m["name"] for m in graphs[note.frame].payload["modules"])
        assert [row["module"] for row in p["modules"]] == names
        assert p["commit"] == graphs[note.frame].payload["commit"]
        for row in p["modules"]:
            for share in ("tested_share", "one_author_share", "thin_share"):
                assert row[share] is None or 0 <= row[share] <= 1
        assert all(pair["a"] < pair["b"] and pair["shared"] >= 5 for pair in p["cochange"]["pairs"])
