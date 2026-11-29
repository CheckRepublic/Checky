"""insights.facts: the chart data of the page "Insights", counted from every change of the board.

The events come from the stub thinkers of the news.facts tests, the dependency graph of the newest snapshot
from a stub here.
"""

import json

from checky.board.model import subject
from checky.runner.manifest import Thinker, needs
from checky.thinkers import insights_facts
from checky.thinkers.insights_facts import InsightsFacts, _owner_rules, _owners
from checky.thinkers.news_facts import NewsFacts
from tests.thinkers.test_news_facts import HEAD, HOT, T0, Charts, Repo, Snapshots, change, days_before, pull
from tests.thinkers.test_test_map import run, shop_with_files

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


# ---- the changes of one module ----


def named(payload: dict, module: str) -> list[str]:
    """The rows the page lists for a module: the first ``per_module`` rows that name it."""
    by = payload["by_module"]
    return [row["ref"] for row in by["rows"] if module in row["modules"]][:by["per_module"]]


def test_a_module_lists_its_newest_changes_and_a_change_has_one_row(shop_config, board, monkeypatch):
    monkeypatch.setattr(insights_facts, "MODULE_CHANGES", 2)
    day = [days_before(HEAD, age) for age in range(6)]
    p = insights(shop_config, board, Graph(), Repo(changes=[
        change(701, day[1], modules=("orders",), paths=(ORDER,)),
        change(702, day[2], modules=("billing", "orders"), paths=(ORDER, INVOICE)),
        change(703, day[3], modules=("orders",), paths=(CART,)),
        # the third newest of orders, and the second newest of billing: it has a row for billing
        change(704, day[4], modules=("orders", "billing"), paths=(ORDER, INVOICE)),
        change(705, day[5], modules=("orders",), paths=(ORDER,)),
        change(706, day[1], modules=(), paths=("README.md",)),
        change(707, days_before(T0, 5), modules=("shipping",), paths=(LABEL,)),
    ], pulls=[pull(701, day[1], day[1])]))
    by = p["by_module"]
    assert by["per_module"] == 2
    assert [row["ref"] for row in by["rows"]] == ["pr:701", "pr:702", "pr:704"]
    assert by["rows"][0] == {"ref": "pr:701", "title": "Change 701", "day": "2026-10-04", "modules": ["orders"],
                             "url": "https://github.com/example/shop/pull/701"}
    assert by["rows"][2]["modules"] == ["billing", "orders"] and by["rows"][2]["url"] == ""
    assert named(p, "orders") == ["pr:701", "pr:702"] and named(p, "billing") == ["pr:702", "pr:704"]
    # merged before the window, and no module named
    assert named(p, "shipping") == []


def test_the_list_of_a_module_has_as_many_changes_as_news_facts_counts_for_it(shop_config, board):
    inside = [days_before(HEAD, age) for age in (1, 2, 3)]
    changes = [change(711, inside[0], modules=("orders", "billing"), paths=(ORDER, INVOICE)),
               change(712, inside[1], modules=("orders",), paths=(CART,)),
               change(713, inside[2], modules=("shipping",), paths=(LABEL,)),
               change(714, HEAD, commit="to", modules=("orders",), paths=(ORDER,)),
               change(715, T0, commit="from", modules=("orders",), paths=(ORDER,))]
    loc = {"billing": 5, "orders": 7, "shipping": 3, "web-cart": 2}
    run(shop_config, board, Graph(), Repo(changes=changes), Charts(loc=loc), NewsFacts(), InsightsFacts())
    news, = board.notes("news.facts")
    mine, = board.notes("insights.facts")
    landed = {entry["module"]: entry["changes"] for entry in news.payload["landed"]}
    assert landed == {"billing": 1, "orders": 3, "shipping": 1, "web-cart": 0}
    assert {module: len(named(mine.payload, module)) for module in landed} == landed
    # the rows are no sources: the export would hold every listed change
    sources = {board.get(r.dst).payload.get("change_id") for r in board.outgoing(mine.id, "derived_from")}
    assert "pr:713" in sources and len(sources - {None}) <= insights_facts.WIDEST_ROWS


# ---- who carries the busiest areas ----

# the server and the web part of orders are one area
AREA_MODULES = (("billing", "server"), ("orders", "server"), ("shipping", "server"), ("web-orders", "web"))
AREA_FILES = {ORDER: "orders", CART: "orders", INVOICE: "billing", LABEL: "shipping", "web/orders.ts": "web-orders",
              "web/list.ts": "web-orders", "README.md": None}
ADA, BEN, CY, DORA = "adalove", "benedikt", "cyrille", "Dora Explorer"


class People(Repo):
    """The stub of the news.facts tests, and changes without a pull request: (id, merged, modules, authors)."""

    def __init__(self, direct=(), **rows):
        super().__init__(**rows)
        self.direct = direct

    def fingerprint(self, ctx):
        return [super().fingerprint(ctx), [list(row) for row in self.direct]]

    def run(self, ctx):
        super().run(ctx)
        for position, (ref, merged, modules, authors) in enumerate(self.direct):
            commit = self._commit(ctx, f"{position:039x}d", [], merged)
            ctx.emit(ctx.note("change", f"Change {ref}.", [subject("commit", ref)],
                              {"change_id": f"commit:{ref}", "title": f"Change {ref}", "pr_number": None,
                               "commits": [commit.payload["sha"]], "authors": list(authors), "merged_at": merged,
                               "files": 1, "modules": list(modules)}, valid_from=merged), sources=[commit])


def merges(start: int, day: str, author: str, times: int = 1, modules=("orders",), bot: bool = False) -> People:
    """``times`` merged pull requests of one author on one day, numbered from ``start``."""
    merged = f"{day}T10:00:00Z"
    numbers = range(start, start + times)
    return People(changes=[change(n, merged, modules=modules) for n in numbers],
                  pulls=[{**pull(n, merged, merged, author=author), "author_type": "Bot" if bot else "User"}
                         for n in numbers])


def together(*parts: People, direct=()) -> People:
    return People(direct=direct, changes=[c for part in parts for c in part.changes],
                  pulls=[p for part in parts for p in part.pulls])


def history(direct=((("d1", "2026-09-12T10:00:00Z", ("billing",), (DORA, "Somebody Else")),))) -> People:
    return together(
        merges(100, "2026-06-10", BEN, 3), merges(110, "2026-06-11", CY),
        merges(120, "2026-08-10", BEN, 2),
        merges(130, "2026-09-10", ADA, 3), merges(140, "2026-09-11", BEN),
        merges(150, "2026-09-12", ADA, modules=("web-orders",)),  # the web part counts for the same area
        merges(160, "2026-09-13", "renovate", 4, bot=True),  # a bot is nobody
        merges(170, "2026-09-14", CY, 3, modules=("billing", "gone")),
        merges(180, "2026-11-01", BEN, 5),  # after the newest commit: it counts with the next commit
        direct=direct)


def cells(payload: dict, area: str) -> list[tuple]:
    row = next(row for row in payload["areas"]["rows"] if row["area"] == area)
    return [(cell["merges"], cell["share"], cell["same"]) for cell in row["cells"]]


def test_a_cell_states_the_share_of_the_top_author_of_the_month_among_the_merges_of_the_area(shop_config, board):
    p = insights(shop_config, board, Graph(AREA_MODULES, AREA_FILES, ()), history())
    areas = p["areas"]
    assert areas["months"] == ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10"]
    assert (areas["recent_from"], areas["min_month_merges"], areas["busy_merges"]) == ("2026-07", 3, 20)
    # the busiest area first; shipping has no merge and no row
    assert [(row["area"], row["merges"], row["owner"]) for row in areas["rows"]] == [
        ("orders", 11, None), ("billing", 4, None)]
    # June: one person made 3 of 4 merges, and is not the top author of the recent months. August has two
    # merges, too few for a share. September: 4 of 5 merges, by the top author of the months since July.
    assert cells(p, "orders") == [(4, 0.75, False), (0, None, False), (2, None, False), (5, 0.8, True),
                                  (0, None, False)]
    # a change without a pull request counts for its first author
    assert cells(p, "billing")[3] == (4, 0.75, True)
    # no area has 20 merges since July, and the repository has no CODEOWNERS file
    assert areas["same_top"] is None and areas["owner_is_top"] is None


def test_the_same_top_author_is_counted_over_the_areas_with_enough_recent_merges(shop_config, board, monkeypatch):
    monkeypatch.setattr(insights_facts, "BUSY_MERGES", 4)
    extra = together(history(), merges(200, "2026-09-20", ADA, 5, modules=("shipping",)),
                     merges(210, "2026-09-21", BEN, 2, modules=("shipping",)),
                     direct=history().direct)
    p = insights(shop_config, board, Graph(AREA_MODULES, AREA_FILES, ()), extra)
    # orders (7 merges since July) and shipping (7) have the same top author, billing (4) has another one
    assert p["areas"]["same_top"] == {"areas": 2, "of": 3}


def test_a_tie_in_the_recent_months_gives_no_top_author_and_no_dot(shop_config, board, monkeypatch):
    monkeypatch.setattr(insights_facts, "BUSY_MERGES", 4)
    tied = together(merges(300, "2026-09-10", ADA, 2), merges(310, "2026-09-11", BEN, 2),
                    merges(320, "2026-08-10", CY, 1))
    p = insights(shop_config, board, Graph(AREA_MODULES, AREA_FILES, ()), tied)
    assert cells(p, "orders")[-2] == (4, 0.5, False)
    assert p["areas"]["same_top"] == {"areas": 0, "of": 1}


def test_codeowners_says_one_person_or_team_and_only_the_count_of_named_top_authors(shop_config, board, tmp_path):
    owners = f"* @AdaLove\n/{JAVA}/billing/ @example/billing-team\n/{JAVA}/shipping/ @adalove @benedikt\n"
    cfg = shop_with_files(shop_config, tmp_path / "clone", {".github/CODEOWNERS": owners})
    p = insights(cfg, board, Graph(AREA_MODULES, AREA_FILES, ()),
                 together(history(), merges(400, "2026-09-20", BEN, 3, modules=("shipping",))))
    assert {row["area"]: row["owner"] for row in p["areas"]["rows"]} == {
        "orders": "one person", "billing": "team", "shipping": "team"}
    # orders: the one owner is its top author. shipping names its top author too, but beside a second owner
    assert p["areas"]["owner_is_top"] == {"areas": 1, "of": 3}
    assert all(set(row) == {"area", "merges", "owner", "cells"} for row in p["areas"]["rows"])


def test_with_fewer_than_three_people_there_is_no_area_chart(shop_config, board):
    p = insights(shop_config, board, Graph(AREA_MODULES, AREA_FILES, ()),
                 together(merges(500, "2026-09-10", ADA, 4), merges(510, "2026-09-11", BEN, 4)))
    assert p["areas"] is None and p["widest"] is not None


def test_the_area_chart_holds_no_name_no_login_and_no_owner_of_the_fixtures(shop_config, board, tmp_path):
    owners = f"* @{ADA}\n/{JAVA}/billing/ @example/billing-team\n"
    cfg = shop_with_files(shop_config, tmp_path / "clone", {".github/CODEOWNERS": owners})
    run(cfg, board, Graph(AREA_MODULES, AREA_FILES, ()), history(), InsightsFacts())
    note, = board.notes("insights.facts")
    assert note.payload["areas"]["owner_is_top"] == {"areas": 1, "of": 2}
    text = json.dumps(note.to_json()).lower()
    for word in (ADA, BEN, CY, "dora", "explorer", "somebody", "renovate", "billing-team", "login", "author_key"):
        assert word not in text, word
    # a number, a share, a boolean, a month, the name of an area or one of two labels: nothing else is stored

    def leaves(value):
        if isinstance(value, dict):
            return [leaf for item in value.values() for leaf in leaves(item)]
        return [leaf for item in value for leaf in leaves(item)] if isinstance(value, list) else [value]

    words = {leaf for leaf in leaves(note.payload["areas"]) if isinstance(leaf, str)}
    assert words == {*note.payload["areas"]["months"], "orders", "billing", "one person", "team"}


def test_a_codeowners_rule_matches_as_github_reads_it_and_the_last_match_wins():
    rules = _owner_rules("# comment\n* @all\n*.md @docs  # trailing\n/src/app/ @app\ndocs/* @flat\n"
                         "src/**/gen @gen\n/build\n")
    assert _owners("lib/a.py", rules) == ("@all",)
    assert _owners("deep/in/README.md", rules) == ("@docs",)
    assert _owners("src/app/x/y.ts", rules) == ("@app",) and _owners("other/src/app/y.ts", rules) == ("@all",)
    assert _owners("docs/a.txt", rules) == ("@flat",) and _owners("docs/sub/a.txt", rules) == ("@all",)
    assert _owners("src/a/b/gen/x.ts", rules) == ("@gen",)
    assert _owners("build/out.js", rules) == ()  # a rule without owners takes the owners away
    assert _owners("a.py", _owner_rules("/docs/ @docs\n")) == ()
