"""insights.facts: the chart data of the page "Insights", counted from every change of the board.

The events come from the stub thinkers of the news.facts tests, the dependency graph of the newest snapshot
from a stub here.
"""

import json

from checky.board.model import subject
from checky.runner.manifest import Thinker, needs
from checky.thinkers.insights_facts import InsightsFacts
from checky.thinkers.news_facts import NewsFacts
from tests.thinkers.test_news_facts import HEAD, HOT, T0, Repo, Snapshots, change, days_before, pull
from tests.thinkers.test_test_map import run

JAVA = "server/src/main/java/com/example/shop"
ORDER, CART, INVOICE, LABEL = (f"{JAVA}/{path}" for path in (
    "orders/Order.java", "orders/Cart.java", "billing/Invoice.java", "shipping/Label.java"))
MODULES = (("billing", "server"), ("orders", "server"), ("shipping", "server"), ("web-cart", "web"))
FILES = {ORDER: "orders", CART: "orders", INVOICE: "billing", LABEL: "shipping", HOT: "orders",
         "web/cart.ts": "web-cart", "README.md": None}
# who imports whom: the invoice and the label import the order, the cart imports the order inside its module
EDGES = ((INVOICE, ORDER), (LABEL, ORDER), (CART, ORDER), ("web/cart.ts", CART))


class Graph(Thinker):
    """The dependency graph of the newest snapshot: modules with their group, files, and the imports."""

    id, level, stage, frame = "stub.graph", 1, 1, "snapshot"
    consumes = needs("git.commit")
    produces = ("code.dependency_graph",)

    def __init__(self, modules=MODULES, files=None, edges=EDGES):
        self.modules, self.files, self.edges = modules, files or FILES, edges

    def run(self, ctx):
        if ctx.frame.label != "head":
            return
        names, paths = [name for name, _group in self.modules], list(self.files)
        ctx.emit(ctx.note(
            "code.dependency_graph", "Graph at head.", [subject("repo", ctx.repo.name)],
            {"commit": ctx.frame.commit, "module_edges": [],
             "modules": [{"name": name, "group": group, "files": 1, "loc": 10} for name, group in self.modules]},
            attachment={"files": paths, "modules": names,
                        "file_module": [names.index(self.files[p]) if self.files[p] else -1 for p in paths],
                        "edges": [[paths.index(src), paths.index(dst), 1, 0] for src, dst in self.edges]}),
            sources=ctx.inputs("git.commit")[:1])


def insights(cfg, board, *thinkers) -> dict:
    """The payload of the one insights.facts note the stubs lead to."""
    run(cfg, board, *thinkers, InsightsFacts())
    note, = board.notes("insights.facts")
    return note.payload


def rows(payload: dict) -> dict[str, dict]:
    return {row["ref"]: row for row in payload["widest"]["rows"]}


def test_a_merge_reaches_the_modules_it_changed_and_the_modules_that_import_a_file_it_changed(shop_config, board):
    inside = days_before(HEAD, 3)
    p = insights(shop_config, board, Graph(), Repo(changes=[
        change(901, inside, files=2, modules=("orders",), paths=(ORDER, "README.md")),
        change(902, inside, files=1, modules=("orders",), paths=(CART,)),
        # a module that is gone at the newest snapshot is no cell, and the change is no importer of itself
        change(903, inside, files=5, modules=("billing", "orders", "gone"), paths=(ORDER, INVOICE)),
        change(904, inside, files=1, modules=(), paths=("README.md",)),
        change(905, days_before(T0, 5), files=9, modules=("billing", "orders", "shipping"), paths=(ORDER,)),
    ], pulls=[pull(901, inside, inside)]))
    widest = p["widest"]
    assert widest["modules"] == [{"name": name, "group": group} for name, group in MODULES]
    assert [(r["ref"], r["changed"], r["uses"], r["reach"]) for r in widest["rows"]] == [
        ("pr:903", ["billing", "orders"], ["shipping"], 3),
        ("pr:901", ["orders"], ["billing", "shipping"], 3),
        ("pr:902", ["orders"], ["web-cart"], 2),
    ]
    assert rows(p)["pr:901"]["url"] == "https://github.com/example/shop/pull/901" and rows(p)["pr:903"]["url"] == ""
    # 904 changed no module and 905 was merged before the window
    assert widest["rest"] == {"merges": 1, "reaching": 0, "reach_min": None, "reach_max": None, "no_module": 1}
    assert p["window"]["changes"] == 4 and p["compare"] == "t0"


def test_the_chart_has_six_rows_and_counts_what_the_other_merges_reach(shop_config, board):
    inside = days_before(HEAD, 3)
    wide = [change(910 + i, inside, files=10 - i, modules=("billing", "orders"), paths=(INVOICE,)) for i in range(7)]
    narrow = [change(920 + i, inside, modules=("billing",), paths=(INVOICE,)) for i in range(2)]
    none = [change(930, inside, modules=(), paths=("README.md",))]
    p = insights(shop_config, board, Graph(), Repo(changes=[*narrow, *none, *wide]))
    # the same reach: the change with more file paths first
    assert [r["ref"] for r in p["widest"]["rows"]] == [f"pr:{910 + i}" for i in range(6)]
    assert p["widest"]["rest"] == {"merges": 4, "reaching": 3, "reach_min": 1, "reach_max": 2, "no_module": 1}


def test_a_row_carries_the_warning_signs_the_briefing_measures(shop_config, board):
    inside = days_before(HEAD, 3)
    small = [change(600 + i, days_before(HEAD, 5 + i)) for i in range(30)]
    p = insights(
        shop_config, board, Graph(),
        Repo(changes=[*small,
                      change(940, inside, files=400, modules=("billing", "orders"), paths=(HOT, INVOICE)),
                      change(941, inside, files=4, modules=("billing", "orders", "shipping"), paths=(LABEL,))],
             pulls=[pull(940, inside, inside, approved=False), pull(941, inside, inside, approved=True)],
             markers=[(941, "claude", inside)]),
        Snapshots(findings={"head": [("hotspot", "OrderService", HOT, 1)]}))
    assert p["widest"]["sign_kinds"] == ["large", "unapproved", "hotspot", "ai-marker"]
    assert rows(p)["pr:940"]["signs"] == ["large", "unapproved", "hotspot"]
    assert rows(p)["pr:941"]["signs"] == ["ai-marker"]
    assert rows(p)["pr:600"]["signs"] == []


def test_a_kind_of_sign_that_is_not_measured_is_not_listed(shop_config, board):
    inside = days_before(HEAD, 3)
    # fewer than 30 changes in 90 days, no approval fetched, no ranked hotspot, no marker on the board
    p = insights(shop_config, board, Graph(), Repo(changes=[change(950, inside, files=900, paths=(ORDER,))],
                                                   pulls=[pull(950, inside, inside)]))
    assert p["widest"]["sign_kinds"] == [] and rows(p)["pr:950"]["signs"] == []


def test_the_window_holds_the_merged_changes_news_facts_counts(shop_config, board):
    changes = [change(960, T0, commit="from", paths=(ORDER,)), change(961, days_before(T0, -1), paths=(ORDER,)),
               change(962, days_before(HEAD, -1), paths=(ORDER,)), change(963, HEAD, commit="to", paths=(ORDER,))]
    run(shop_config, board, Graph(), Repo(changes=changes), NewsFacts(), InsightsFacts())
    news, = board.notes("news.facts")
    mine, = board.notes("insights.facts")
    assert (mine.frame, mine.thinker, mine.level) == (news.frame, "insights.facts", 3)
    assert mine.payload["window"]["changes"] == news.payload["window"]["changes"] == 2
    assert {key: mine.payload["window"][key] for key in ("from_day", "to_day", "events_from", "events_to")} == {
        key: news.payload["window"][key] for key in ("from_day", "to_day", "events_from", "events_to")}
    assert sorted(rows(mine.payload)) == ["pr:961", "pr:963"]
    kinds = {board.get(r.dst).kind for r in board.outgoing(mine.id, "derived_from")}
    assert kinds == {"code.dependency_graph", "change"}


def test_without_the_dependency_graph_there_is_no_chart_of_the_widest_merges(shop_config, board):
    p = insights(shop_config, board, Repo(changes=[change(970, days_before(HEAD, 3), paths=(ORDER,))]))
    assert p["widest"] is None and p["window"]["changes"] == 1


def test_the_note_holds_no_name_and_no_login(shop_config, board):
    inside = days_before(HEAD, 3)
    p = insights(shop_config, board, Graph(), Repo(
        changes=[change(980, inside, modules=("orders",), paths=(ORDER,))],
        pulls=[pull(980, inside, inside, approved=False, author="grace-hopper")]))
    text = json.dumps(p).lower()
    assert rows(p)["pr:980"]["signs"] == ["unapproved"]
    assert all(word not in text for word in ("grace", "hopper", "ada", "author", "login"))
