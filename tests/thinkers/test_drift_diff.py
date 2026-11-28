"""drift.diff on the example repository, and its parts on hand-built snapshots."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from checky.board.model import Frame, Note, subject
from checky.board.store import Board
from checky.config import RepoConfig, load_ranking
from checky.export import Rules
from checky.llm.gateway import FakeGateway
from checky.runner.runner import Runner
from checky.thinkers.api_surface import ApiSurface
from checky.thinkers.drift_diff import (
    DriftDiff,
    Side,
    api_items,
    cycle_items,
    cycles,
    edge_items,
    hotspot_items,
    metric_items,
    module_set_item,
    path_end,
)
from checky.thinkers.feed_config import FeedConfig
from checky.thinkers.feed_docs import FeedDocs
from checky.thinkers.feed_git import FeedGit
from checky.thinkers.parse_treesitter import ParseTreesitter
from checky.thinkers.resolve_imports import ResolveImports
from checky.views import check_text
from fixtures.build_fixture import JAVA, fixture_config_dict
from tests.conftest import run_pipeline

from .metric_stub import StubMetrics

T = load_ranking()["thresholds"]
INVOICE = f"{JAVA}/billing/service/InvoiceService.java"
NOTIFIER = f"{JAVA}/notifications/service/Notifier.java"
RESOURCE = f"{JAVA}/orders/web/OrderResource.java"


def thinkers():
    return [FeedGit(), FeedConfig(), FeedDocs(), ParseTreesitter(), ResolveImports(), ApiSurface(), StubMetrics(),
            DriftDiff()]


def frame(runner, label):
    return next(f for f in runner.frames if f.label == label)


def items_of(board: Board, runner, label: str) -> list[Note]:
    return sorted(board.notes("drift.item", frames=[frame(runner, label).key]), key=lambda n: (-n.payload["magnitude"], n.id))


def of_type(items: list[Note], kind: str) -> dict[str, Note]:
    return {n.payload["title"]: n for n in items if n.payload["type"] == kind}


@pytest.fixture(scope="module")
def shop_drift(shop, tmp_path_factory):
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    board, runner = run_pipeline(cfg, tmp_path_factory.mktemp("drift") / "board.sqlite", thinkers=thinkers())
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == []
    return board, runner


def test_new_usages_with_their_import_lines(shop_drift):
    board, runner = shop_drift
    pair = frame(runner, "t0..head")
    items = items_of(board, runner, "t0..head")
    usages = of_type(items, "new_usage")
    assert set(usages) == {"New usage: billing uses orders", "New usage: notifications uses billing"}
    usage = usages["New usage: billing uses orders"]
    p = usage.payload
    assert (p["from_commit"], p["to_commit"], p["direction"]) == (pair.commit_from, pair.commit, "neutral")
    assert p["measures"] == {"src": "billing", "dst": "orders", "weight_after": 2}
    assert p["modules"] == ["billing", "orders"] and p["graph_selectors"] == ["billing->orders"] and p["changes"] == []
    assert p["locations"] == [{"path": INVOICE, "start": 3, "end": 3, "role": "import of Order.java"},
                              {"path": INVOICE, "start": 4, "end": 4, "role": "import of OrderService.java"}]
    # one of the 11 module edges of the later graph, plus 2 of its 13 references
    assert p["magnitude"] == round(1 / 11 + 2 / 13, 6)
    assert usage.subject == [subject("module", "billing"), subject("module", "orders")]
    assert usage.summary == "Between t0 and head billing started to use orders: 2 references now, none before."
    assert (usage.level, usage.frame) == (2, pair.key)
    graphs = {board.get(r.dst).frame for r in board.outgoing(usage.id, "derived_from")}
    assert graphs == {f"snap:{pair.commit_from[:12]}", f"snap:{pair.commit[:12]}"}
    (evidence,) = board.outgoing(usage.id, "evidence")
    assert (board.get(evidence.dst).frame, evidence.selector) == (f"snap:{pair.commit[:12]}", "billing->orders")
    other = usages["New usage: notifications uses billing"].payload
    assert other["locations"] == [{"path": NOTIFIER, "start": 3, "end": 3, "role": "import of BillingApi.java"}]


def test_the_new_cycle_and_the_repo_metrics(shop_drift):
    board, runner = shop_drift
    items = items_of(board, runner, "t0..head")
    (cycle,) = of_type(items, "cycle_added").values()
    assert cycle.payload["title"] == "New module cycle between billing and orders"
    assert cycle.payload["measures"] == {"modules": ["billing", "orders"]} and cycle.payload["direction"] == "worse"
    assert cycle.payload["magnitude"] == 0.25  # two of eight modules
    assert cycle.payload["graph_selectors"] == ["billing->orders", "orders->billing"]
    assert cycle.summary == "Between t0 and head a module cycle appeared between billing and orders."
    assert of_type(items, "cycle_removed") == {}

    deltas = {n.payload["measures"]["metric"]: n for n in items
              if n.payload["type"] == "metric_delta" and n.subject == [subject("repo", "shop")]}
    assert set(deltas) == {"repo.cross_module_refs", "repo.module_edges", "repo.cycle_count", "repo.loc", "repo.files"}
    refs = deltas["repo.cross_module_refs"]
    assert refs.payload["measures"] == {"metric": "repo.cross_module_refs", "before": 10, "after": 13, "delta": 3, "relative": 0.3}
    assert refs.payload["title"] == "References between modules rose from 10 to 13" and refs.payload["magnitude"] == 0.3
    assert refs.summary == "Between t0 and head references between modules rose from 10 to 13 (+30%)."
    assert deltas["repo.module_edges"].payload["measures"]["after"] == 11
    assert deltas["repo.cycle_count"].payload["direction"] == "worse" and deltas["repo.loc"].payload["direction"] == "neutral"
    assert {board.get(r.dst).payload["metric"] for r in board.outgoing(refs.id, "derived_from")} == {"repo.cross_module_refs"}
    # the eight modules are the same at both snapshots: no item on repo.modules
    assert "repo.modules" not in deltas

    module = {(n.payload["measures"]["metric"], n.payload["modules"][0]): n for n in items
              if n.payload["type"] == "metric_delta" and n.payload["modules"]}
    fan_out = module["module.fan_out", "billing"]
    assert fan_out.payload["title"] == "Fan-out of billing rose from 1 to 2" and fan_out.payload["direction"] == "worse"
    assert fan_out.payload["measures"]["share_before"] == round(1 / 7, 4) and fan_out.payload["magnitude"] == round(1 / 11, 6)
    assert fan_out.subject == [subject("module", "billing")]
    # orders doubled, but the repo grew faster: no drift in its lines. notifications grew by two lines only
    assert ("module.loc", "billing") in module and ("module.loc", "orders") not in module
    assert not {key for key in module if key[0] in ("module.files", "module.churn_12m", "module.in_cycle")}


def test_the_string_helper_edge_stays_and_loses_one_import(shop_drift):
    board, runner = shop_drift
    weights = {}
    for label in ("t0", "head"):
        (graph,) = board.notes("code.dependency_graph", frames=[frame(runner, label).key])
        weights[label] = {(e["src"], e["dst"]): e["weight"] for e in graph.payload["module_edges"]}
    # StockService dropped the helper, StockAudit still imports it: the module edge is still there
    assert (weights["t0"]["inventory", "shared"], weights["head"]["inventory", "shared"]) == (2, 1)
    items = items_of(board, runner, "t0..head")
    assert of_type(items, "edge_removed") == {} and of_type(items, "edge_weight") == {}
    targets = of_type(items, "edge_targets")
    assert set(targets) == {"inventory imports other files of shared: 0 added, 1 removed",
                            "orders imports other files of billing: 1 added, 0 removed"}
    lost = targets["inventory imports other files of shared: 0 added, 1 removed"]
    assert lost.payload["measures"] == {
        "src": "inventory", "dst": "shared", "weight_before": 2, "weight_after": 1, "added_count": 0, "removed_count": 1,
        "added": [], "removed": [{"src_file": f"{JAVA}/inventory/service/StockService.java",
                                  "dst_file": f"{JAVA}/shared/util/Strings.java"}]}
    assert lost.summary == ("Between t0 and head inventory changed which files of shared it imports: 1 removed "
                            "(StockService.java no longer imports util/Strings.java); 2 references before, 1 now.")
    gained = targets["orders imports other files of billing: 1 added, 0 removed"]
    assert gained.payload["locations"] == [{"path": f"{JAVA}/orders/service/OrderService.java", "start": 6, "end": 6,
                                            "role": "import of InvoiceService.java"}]
    assert gained.payload["magnitude"] == round(1 / 13, 6)


def test_the_new_endpoint(shop_drift):
    board, runner = shop_drift
    items = items_of(board, runner, "t0..head")
    api = [n for n in items if n.payload["type"].startswith("api_")]
    assert [n.payload["type"] for n in api] == ["api_added"]
    assert api[0].payload["title"] == "New endpoint: DELETE /api/orders/{id}"
    assert api[0].payload["measures"] == {"method": "DELETE", "path": "/api/orders/{id}", "handler": "cancelOrder",
                                          "file": RESOURCE, "line": 19}
    assert api[0].payload["locations"] == [{"path": RESOURCE, "start": 19, "end": 19, "role": "endpoint"}]
    assert api[0].payload["magnitude"] == round(1 / 3, 6) and api[0].subject == [subject("module", "orders")]
    assert {board.get(r.dst).kind for r in board.outgoing(api[0].id, "derived_from")} == {"api.surface"}


def test_light_pairs_keep_only_items_above_the_floor(shop, tmp_path):
    data = fixture_config_dict(shop["repo"], shop["cache"])
    data["quarterly_since"] = "2025-01-01"
    data["ranking"]["thresholds"]["drift_light_min_magnitude"] = 0.2
    board, runner = run_pipeline(RepoConfig.model_validate(data), tmp_path / "light.sqlite", thinkers=thinkers())
    pairs = [f for f in runner.frames if f.type == "pair"]
    assert [f.label for f in pairs if f.key_frame] == ["t0..head"] and len(pairs) == 9
    assert any(n.payload["magnitude"] < 0.2 for n in items_of(board, runner, "t0..head"))
    light = [n for f in pairs if not f.key_frame for n in board.notes("drift.item", frames=[f.key])]
    assert light and all(n.payload["magnitude"] >= 0.2 for n in light)
    # the step in which billing started to use orders
    step = items_of(board, runner, "t0..2025-07")
    assert "New usage: billing uses orders" in of_type(step, "new_usage")
    assert step[0].summary.startswith("Between t0 and 2025-07 ")
    board.close()


def test_promoting_a_light_pair_recomputes_items_on_the_same_board(shop, tmp_path):
    data = fixture_config_dict(shop["repo"], shop["cache"])
    data["quarterly_since"] = "2025-01-01"
    floor = data["ranking"]["thresholds"]["drift_light_min_magnitude"] = 0.2
    board, runner = run_pipeline(RepoConfig.model_validate(data), tmp_path / "promote.sqlite", thinkers=thinkers())
    label = "t0..2025-07"
    before = items_of(board, runner, label)
    assert before and all(n.payload["magnitude"] >= floor for n in before)
    data["compare"] = [["t0", "head"], ["t0", "2025-07"]]
    promoted = Runner(RepoConfig.model_validate(data), board, gateway=FakeGateway(), thinkers=thinkers(), log=lambda _: None)
    promoted.run()
    assert frame(runner, label).key == frame(promoted, label).key and frame(promoted, label).key_frame
    after = items_of(board, promoted, label)
    assert {n.id for n in before} < {n.id for n in after}
    assert any(n.payload["magnitude"] < floor for n in after)
    board.close()


def test_without_metrics_and_endpoints_the_graph_items_are_still_written(shop_config, tmp_path):
    only_graph = [t for t in thinkers() if not isinstance(t, StubMetrics | ApiSurface)]
    board, runner = run_pipeline(shop_config, tmp_path / "graph.sqlite", thinkers=only_graph)
    types = sorted(n.payload["type"] for n in items_of(board, runner, "t0..head"))
    assert types == ["cycle_added", "edge_targets", "edge_targets", "new_usage", "new_usage"]
    board.close()


def test_a_part_that_only_one_snapshot_has_is_left_out_and_named_in_the_log(shop_config, tmp_path):
    class HeadOnly(StubMetrics):
        def run(self, ctx):
            if ctx.frame.label == "head":
                super().run(ctx)

    class SurfaceAtT0(ApiSurface):
        def run(self, ctx):
            if ctx.frame.label == "t0":
                super().run(ctx)

    lines: list[str] = []
    one_sided = [HeadOnly() if isinstance(t, StubMetrics) else SurfaceAtT0() if isinstance(t, ApiSurface) else t
                 for t in thinkers()]
    board, runner = run_pipeline(shop_config, tmp_path / "half.sqlite", thinkers=one_sided, log=lines.append)
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == []
    types = sorted(n.payload["type"] for n in items_of(board, runner, "t0..head"))
    assert types == ["cycle_added", "edge_targets", "edge_targets", "new_usage", "new_usage"]  # no metric, no endpoint
    said = [line for line in lines if "drift.diff:" in line]
    assert any("only head has metric notes" in line for line in said)
    assert any("only t0 has an api.surface note" in line for line in said)
    board.close()


def test_two_runs_give_the_same_items(shop, shop_drift, tmp_path):
    board, _ = shop_drift
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    again, _ = run_pipeline(cfg, tmp_path / "again.sqlite", thinkers=list(reversed(thinkers())))
    assert [n.id for n in again.notes("drift.item")] == [n.id for n in board.notes("drift.item")]
    assert len(board.notes("drift.item")) > 10
    again.close()


# ---- the parts, on hand-built snapshots ----


def side(modules: dict[str, int], edges: dict[tuple[str, str], int], files=None) -> Side:
    return Side(modules={m: {"name": m, "loc": loc} for m, loc in modules.items()},
                edges={pair: {"src": pair[0], "dst": pair[1], "weight": w} for pair, w in edges.items()}, files=files or {})


def by_title(items):
    return {i["title"]: i for i in items}


def test_edges_removed_reweighted_and_to_new_modules():
    old = side({"a": 1, "b": 1, "c": 1, "gone": 1}, {("a", "b"): 4, ("a", "c"): 10, ("b", "c"): 3, ("a", "gone"): 5,
                                                     ("c", "a"): 6, ("b", "a"): 1})
    new = side({"a": 1, "b": 1, "c": 1, "fresh": 1}, {("a", "b"): 4, ("a", "c"): 25, ("a", "fresh"): 7, ("c", "a"): 9,
                                                      ("b", "a"): 4})
    items = by_title(edge_items(old, new, T, "Between x and y"))
    # a -> gone and a -> fresh are not reported: these modules exist at one snapshot only.
    # c -> a grew by 3 references, b -> a by a factor of 4 but by 3 references: both below the thresholds.
    assert set(items) == {"a uses c more: 10 to 25 references", "b no longer uses c"}
    more = items["a uses c more: 10 to 25 references"]
    assert (more["type"], more["direction"], more["magnitude"]) == ("edge_weight", "neutral", 15 / 49)
    assert more["measures"] == {"src": "a", "dst": "c", "weight_before": 10, "weight_after": 25}
    gone = items["b no longer uses c"]
    assert gone["type"] == "edge_removed" and gone["measures"] == {"src": "b", "dst": "c", "weight_before": 3}
    assert gone["magnitude"] == 1 / 5 + 3 / 49 and gone["summary"] == "Between x and y b stopped using c: 3 references before, none now."
    less = by_title(edge_items(new, old, T, "Between y and x"))
    assert less["a uses c less: 25 to 10 references"]["summary"] == "Between y and x the references from a to c fell from 25 to 10."


def test_removing_the_last_dependency_keeps_its_magnitude_above_the_light_floor():
    modules = {"a": 1, "b": 1}
    old, new = side(modules, {("a", "b"): 3}), side(modules, {})
    (item,) = edge_items(old, new, T, "Between x and y")
    assert item["type"] == "edge_removed" and item["magnitude"] == 1.0
    assert item["magnitude"] >= T["drift_light_min_magnitude"]


def test_fan_in_and_fan_out_keep_the_size_of_the_last_edge():
    modules = {"a": 1, "b": 1}
    counts = {("module.fan_out", "a"): 1, ("module.fan_in", "b"): 1}
    old = with_metrics(side(modules, {("a", "b"): 3}), {}, counts)
    new = with_metrics(side(modules, {}), {}, dict.fromkeys(counts, 0))

    items = metric_items(old, new, T, "Between x and y")

    assert {item["measures"]["metric"]: item["magnitude"] for item in items} == {
        "module.fan_in": 1.0, "module.fan_out": 1.0,
    }


def test_an_edge_that_points_to_other_files():
    modules = {"exercise": 1, "text": 1}
    old = side(modules, {("exercise", "text"): 2}, {("exercise", "text"): {
        ("ex/Service.java", "text/repository/Repo.java"): (0, 44), ("ex/Other.java", "text/api/Api.java"): (0, 9)}})
    new = side(modules, {("exercise", "text"): 2}, {("exercise", "text"): {
        ("ex/Service.java", "text/api/Api.java"): (0, 45), ("ex/Other.java", "text/api/Api.java"): (0, 9)}})
    (item,) = edge_items(old, new, T, "Between pre and post")
    assert item["type"] == "edge_targets" and item["title"] == "exercise imports other files of text: 1 added, 1 removed"
    assert item["summary"] == ("Between pre and post exercise changed which files of text it imports: 1 added "
                               "(Service.java now imports api/Api.java), 1 removed (Service.java no longer imports "
                               "repository/Repo.java); 2 references before, 2 now.")
    assert item["measures"]["added"] == [{"src_file": "ex/Service.java", "dst_file": "text/api/Api.java", "line": 45}]
    assert item["measures"]["removed"] == [{"src_file": "ex/Service.java", "dst_file": "text/repository/Repo.java"}]
    assert item["locations"] == [{"path": "ex/Service.java", "start": 45, "end": 45, "role": "import of Api.java"}]
    assert item["magnitude"] == 1.0  # two changed imports of two references
    assert edge_items(old, new, {**T, "drift_edge_targets_max": 0}, "") == []
    assert edge_items(old, old, T, "") == []


def test_cycles_added_grown_shrunk_and_removed():
    assert cycles({"a", "b", "c", "d"}, {("a", "b"): 1, ("b", "c"): 1, ("c", "a"): 1, ("c", "d"): 1}) == [frozenset("abc")]
    names = dict.fromkeys(["a", "b", "c", "p", "q", "r", "x", "y", "m", "n"], 1)
    old = side(names, {("a", "b"): 1, ("b", "a"): 1, ("p", "q"): 1, ("q", "r"): 1, ("r", "p"): 1, ("x", "y"): 1, ("y", "x"): 1})
    new = side(names, {("a", "b"): 1, ("b", "c"): 1, ("c", "a"): 1, ("p", "q"): 1, ("q", "p"): 1, ("x", "y"): 1,
                       ("m", "n"): 1, ("n", "m"): 1})
    items = by_title(cycle_items(old, new, "Between x and y"))
    assert set(items) == {"New module cycle between m and n", "Module cycle grew to 3 modules: c joined",
                          "Module cycle of 3 modules lost r", "Module cycle between x and y is gone"}
    grown = items["Module cycle grew to 3 modules: c joined"]
    assert (grown["type"], grown["direction"]) == ("cycle_added", "worse")
    assert grown["measures"] == {"modules": ["a", "b", "c"], "joined": ["c"]} and grown["magnitude"] == 1 / 10
    assert grown["graph_selectors"] == ["a->b", "b->c", "c->a"]
    shrunk = items["Module cycle of 3 modules lost r"]
    assert (shrunk["type"], shrunk["direction"]) == ("cycle_removed", "better")
    assert shrunk["measures"] == {"modules": ["p", "q", "r"], "left": ["r"]}
    assert items["New module cycle between m and n"]["magnitude"] == 2 / 10
    assert items["Module cycle between x and y is gone"]["direction"] == "better"
    assert cycle_items(old, old, "") == []


@pytest.mark.parametrize("left", [[], ["e"]])
def test_module_cycles_merge_and_split_without_contradictory_count(left):
    names = dict.fromkeys("abcde", 1)
    two_cycles = {("a", "b"): 1, ("b", "a"): 1, ("c", "d"): 1, ("d", "c"): 1}
    one_cycle = {**two_cycles, ("b", "c"): 1, ("d", "a"): 1}
    if left:
        one_cycle.update({("d", "e"): 1, ("e", "a"): 1})
    old = with_metrics(side(names, two_cycles), {"repo.cycle_count": 2}, {})
    new = with_metrics(side(names, one_cycle), {"repo.cycle_count": 1}, {})
    merged = cycle_items(old, new, "Between x and y")
    split = cycle_items(new, old, "Between y and x")
    two, one = [["a", "b"], ["c", "d"]], [list("abcd") + left]
    assert [(i["type"], i["direction"]) for i in merged] == [("cycle_merged", "worse")]
    assert merged[0]["measures"] == {"modules": one[0], "modules_before": two, "modules_after": one, "joined": left}
    assert [(i["type"], i["direction"]) for i in split] == [("cycle_split", "better" if left else "neutral")]
    assert split[0]["measures"] == {"modules": one[0], "modules_before": one, "modules_after": two, "left": left}
    (lower,) = metric_items(old, new, T, "Between x and y", merged)
    assert lower["direction"] == "neutral" and lower["summary"].endswith("because module cycles merged.")
    (higher,) = metric_items(new, old, T, "Between y and x", split)
    assert higher["direction"] == "neutral" and "splitting" in higher["summary"]


def test_cycle_topology_and_api_coverage_export_from_light_pairs(board):
    light = Frame("pair", "pair:old..new", "old..new", key_frame=False)
    rules = Rules(board, [light])
    for kind in ("cycle_merged", "cycle_split", "api_path_unresolved"):
        note = Note(kind="drift.item", summary=kind, subject=[subject("repo", "shop")],
                    payload={"type": kind}, frame=light.key, valid_from="x")
        assert rules.starts(note)


def test_modules_of_one_snapshot_only_are_one_item():
    old, new = side({"a": 1, "b": 1, "gone": 1}, {}), side({"a": 1, "b": 1, "fresh": 1, "fresh2": 1}, {})
    (item,) = module_set_item(old, new, "Between x and y")
    assert item["type"] == "metric_delta" and item["title"] == "Modules went from 3 to 4: 2 added, 1 removed"
    assert item["measures"] == {"metric": "repo.modules", "before": 3, "after": 4, "delta": 1, "relative": 0.3333,
                                "added_modules": ["fresh", "fresh2"], "removed_modules": ["gone"]}
    assert item["summary"] == ("Between x and y the number of modules went from 3 to 4: 2 added (fresh and fresh2), "
                               "1 removed (gone).")
    assert item["magnitude"] == 3 / 4 and module_set_item(old, old, "") == []


def metric(name: str, value: float, module: str | None = None) -> Note:
    return Note(kind="metric.value", summary="m", subject=[subject("module", module) if module else subject("repo", "r")],
                payload={"metric": name, "scope": "module" if module else "repo", "value": value}, valid_from="x")


def with_metrics(base: Side, repo: dict[str, float], module: dict[tuple[str, str], float]) -> Side:
    base.repo = {name: metric(name, value) for name, value in repo.items()}
    base.module = {key: metric(key[0], value, key[1]) for key, value in module.items()}
    return base


def test_metric_deltas_relative_to_the_repo():
    names = {"a": 200, "b": 100, "c": 100}
    old = with_metrics(side(names, {("a", "b"): 1, ("a", "c"): 1, ("b", "c"): 1, ("c", "b"): 1}),
                       {"repo.loc": 100, "repo.cycle_count": 2, "repo.files": 7, "repo.modules": 3},
                       {("module.loc", "a"): 100, ("module.loc", "b"): 100, ("module.loc", "c"): 100,
                        ("module.complexity", "a"): 10, ("module.complexity", "b"): 10,
                        ("module.fan_out", "a"): 1, ("module.fan_out", "b"): 2, ("module.instability", "a"): 0.2,
                        ("module.files", "a"): 1, ("module.churn_12m", "a"): 1, ("module.in_cycle", "a"): 0})
    new = with_metrics(side(names, {("a", "b"): 1, ("a", "c"): 1, ("b", "c"): 1, ("c", "b"): 1}),
                       {"repo.loc": 150, "repo.cycle_count": 1, "repo.files": 7, "repo.modules": 4},
                       {("module.loc", "a"): 200, ("module.loc", "b"): 110, ("module.loc", "c"): 100,
                        ("module.complexity", "a"): 20, ("module.complexity", "b"): 20,
                        ("module.fan_out", "a"): 2, ("module.fan_out", "b"): 1, ("module.instability", "a"): 0.5,
                        ("module.files", "a"): 9, ("module.churn_12m", "a"): 9, ("module.in_cycle", "a"): 1})
    items = by_title(metric_items(old, new, T, "Between x and y"))
    assert set(items) == {
        "Lines of code rose from 100 to 150", "Module cycles fell from 2 to 1",  # repo: every metric that changed
        "Lines of code of a rose from 100 to 200",  # a third of the code before, half of it now
        "Fan-out of a rose from 1 to 2", "Fan-out of b fell from 2 to 1", "Instability of a rose from 0.2 to 0.5",
    }
    # not reported: b grew by 10 percent only. The complexity of a and b doubled like the total of all modules.
    assert items["Lines of code rose from 100 to 150"]["magnitude"] == 0.5
    assert items["Module cycles fell from 2 to 1"]["direction"] == "better"
    loc = items["Lines of code of a rose from 100 to 200"]
    assert loc["measures"] == {"metric": "module.loc", "before": 100, "after": 200, "delta": 100, "relative": 1.0,
                               "share_before": 0.3333, "share_after": 0.4878}
    assert loc["magnitude"] == pytest.approx(200 / 410 - 1 / 3)
    assert loc["summary"] == ("Between x and y lines of code of a rose from 100 to 200 (+100%), from 33.3% to 48.8% "
                              "of the total of all modules.")
    assert items["Fan-out of a rose from 1 to 2"]["direction"] == "worse"
    assert items["Fan-out of a rose from 1 to 2"]["magnitude"] == 1 / 4  # one of four module edges
    assert items["Fan-out of b fell from 2 to 1"]["direction"] == "better"
    assert items["Instability of a rose from 0.2 to 0.5"]["magnitude"] == pytest.approx(0.3 * 200 / 400)
    strict = metric_items(old, new, {**T, "drift_module_metric_min_relative": 5}, "")
    assert [i["title"] for i in strict] == ["Module cycles fell from 2 to 1", "Lines of code rose from 100 to 150"]


def test_a_change_of_module_complexity_is_named_for_what_it_counts():
    """The metric keeps its name. The text says functions plus decision points, and a text about the item that
    names the measure that way is bound to it (docs/adr/0312)."""
    names = {"a": 100, "b": 100}
    old = with_metrics(side(names, {}), {}, {("module.complexity", "a"): 10, ("module.complexity", "b"): 30})
    new = with_metrics(side(names, {}), {}, {("module.complexity", "a"): 30, ("module.complexity", "b"): 30})
    (item,) = metric_items(old, new, T, "Between x and y")
    assert item["title"] == "Functions plus decision points of a rose from 10 to 30"
    assert item["summary"] == ("Between x and y functions plus decision points of a rose from 10 to 30 (+200%), from "
                               "25.0% to 50.0% of the total of all modules.")
    note = Note(kind="drift.item", summary=item["summary"], subject=[subject("module", "a")], valid_from="x",
                payload={"type": "metric_delta", "title": item["title"], "measures": item["measures"]})
    assert check_text("The functions plus decision points of a rose from 10 to 30.", [note]) is None
    assert check_text("The lines of code of a rose from 10 to 30.", [note]) is not None


@pytest.mark.parametrize("after", [0, 1])
def test_instability_definition_is_not_a_numeric_change(after):
    key = ("module.instability", "a")
    old = with_metrics(side({"a": 1}, {}), {}, {key: 0})
    new = with_metrics(side({"a": 1}, {}), {}, {key: after})
    old.module[key].payload["details"] = {"defined": False}
    (defined,) = metric_items(old, new, T, "Between x and y")
    assert defined["title"] == "Instability of a became defined"
    assert defined["direction"] == "neutral"
    assert defined["measures"] == {"metric": key[0], "before": None, "after": after, "delta": None, "relative": None}
    (undefined,) = metric_items(new, old, T, "Between y and x")
    assert undefined["title"] == "Instability of a became undefined"
    assert undefined["measures"]["before"] == after and undefined["measures"]["after"] is None
    assert metric_items(old, old, T, "") == []


def test_emerging_hotspots(shop_config):
    def table(rows, name="file.hotspot"):
        return Note(kind="metric.value", summary="t", subject=[subject("repo", "r")],
                    payload={"metric": name, "scope": "file_table", "value": len(rows)}, valid_from="x",
                    attachment={"rows": rows})

    ctx = SimpleNamespace(attachment=lambda note: note.attachment, repo=shop_config)
    old = Side(tables={"file.hotspot": table({INVOICE: 0.1, NOTIFIER: 0.9, "a": 0.5, "b": 0.0, "c": 0.0})})
    new = Side(tables={"file.hotspot": table({INVOICE: 0.95, NOTIFIER: 0.99, "a": 0.2, "b": 0.1, "c": 0.0, "new": 0.97})})
    t = {**T, "hotspot_percentile": 0.5}
    # hot now: the invoice service, the notifier and the new file. The notifier was hot before, the new file has no
    # earlier value.
    (item,) = hotspot_items(ctx, old, new, t, "Between x and y")
    assert item["title"] == "Emerging hotspot: InvoiceService.java" and item["direction"] == "worse"
    assert item["measures"] == {"path": INVOICE, "before": 0.1, "after": 0.95} and item["modules"] == ["billing"]
    assert item["magnitude"] == pytest.approx(0.85 / 3) and item["file"] == INVOICE
    assert item["summary"] == f"Between x and y {INVOICE} became a hotspot: its hotspot value rose from 0.1 to 0.95."
    assert hotspot_items(ctx, old, Side(), t, "") == []
    # with the churn table the item says how many commits stand behind the value
    old.tables["file.churn_12m"], new.tables["file.churn_12m"] = table({INVOICE: 0}, "file.churn_12m"), table({INVOICE: 1}, "file.churn_12m")
    (item,) = hotspot_items(ctx, old, new, t, "Between x and y")
    assert item["measures"] == {"path": INVOICE, "before": 0.1, "after": 0.95, "commits_before": 0, "commits_after": 1}
    assert item["summary"].endswith("rose from 0.1 to 0.95, with 1 commit in the twelve months before the later snapshot "
                                    "and 0 before the earlier one.")


def test_endpoints_added_removed_and_moved():
    def surface(*endpoints):
        rows = [{"method": m, "path": p, "handler": h, "file": f, "line": line, "module": "orders", "source": source}
                for m, p, h, f, line, source in endpoints]
        return Note(kind="api.surface", summary="s", subject=[subject("repo", "r")], payload={}, valid_from="x",
                    attachment={"endpoints": rows})

    ctx = SimpleNamespace(attachment=lambda note: note.attachment)
    old = Side(api=surface(("GET", "/a", "get", "A.java", 5, "annotation"), ("POST", "/a", "post", "A.java", 9, "annotation"),
                           ("GET", "/gone", "gone", "A.java", 12, "annotation"),
                           ("GET", "/a", "getA", "openapi.yaml", None, "spec")))
    new = Side(api=surface(("GET", "/a", "get", "B.java", 7, "annotation"), ("POST", "/a", "post", "A.java", 9, "annotation"),
                           ("DELETE", "/a", "delete", "B.java", 11, "annotation"),
                           ("GET", "/a", "getA", "openapi.yaml", None, "spec")))
    items = by_title(api_items(ctx, old, new, "Between x and y"))
    assert set(items) == {"New endpoint: DELETE /a", "Endpoint removed: GET /gone", "Endpoint moved: GET /a"}
    moved = items["Endpoint moved: GET /a"]  # the entry of the code counts, not the one of the description file
    assert moved["type"] == "api_changed" and moved["measures"] == {
        "method": "GET", "path": "/a", "handler": "get", "file": "B.java", "line": 7, "handler_before": "get",
        "file_before": "A.java"}
    assert moved["summary"] == "Between x and y the endpoint GET /a moved from get in A.java to get in B.java."
    assert items["Endpoint removed: GET /gone"]["type"] == "api_removed" and "locations" not in items["Endpoint removed: GET /gone"]
    assert items["New endpoint: DELETE /a"]["magnitude"] == 1 / 3 and items["New endpoint: DELETE /a"]["modules"] == ["orders"]
    assert api_items(ctx, old, Side(), "") == []


API_CTX = SimpleNamespace(attachment=lambda note: note.attachment)


def api_side(*endpoints):
    """A snapshot with these endpoints: (method, path, handler, file), from the code unless a source follows."""
    rows = [{"method": m, "path": p, "handler": h, "file": f, "line": 3, "module": "orders",
             "source": source[0] if source else "annotation"} for m, p, h, f, *source in endpoints]
    return Side(api=Note(kind="api.surface", summary="s", subject=[subject("repo", "r")], payload={}, valid_from="x",
                         attachment={"endpoints": rows}))


def differences(old, new):
    return sorted((i["type"], i["measures"]["path"]) for i in api_items(API_CTX, old, new, ""))


def test_an_endpoint_with_another_path_is_one_item():
    old = api_side(("GET", "/course/{id}/rating", "rating", "web/Rating.java"), ("GET", "/kept", "kept", "web/Rating.java"),
                   ("PUT", "/core/account", "save", "core/web/Account.java"))
    new = api_side(("GET", "/courses/{id}/rating", "rating", "web/Rating.java"), ("GET", "/kept", "kept", "web/Rating.java"),
                   ("PUT", "/account", "save", "account/web/Account.java"))
    items = by_title(api_items(API_CTX, old, new, "Between x and y"))
    assert set(items) == {"Endpoint path changed: GET /course/{id}/rating to /courses/{id}/rating",
                          "Endpoint path changed: PUT /core/account to /account"}
    renamed = items["Endpoint path changed: GET /course/{id}/rating to /courses/{id}/rating"]
    assert renamed["type"] == "api_path_changed" and renamed["direction"] == "neutral" and renamed["magnitude"] == 1 / 3
    assert renamed["measures"] == {
        "method": "GET", "path": "/courses/{id}/rating", "handler": "rating", "file": "web/Rating.java", "line": 3,
        "path_before": "/course/{id}/rating", "file_before": "web/Rating.java"}
    assert renamed["summary"] == ("Between x and y the path of the endpoint GET /course/{id}/rating changed to "
                                  "/courses/{id}/rating (rating in web/Rating.java).")
    assert renamed["locations"] == [{"path": "web/Rating.java", "start": 3, "end": 3, "role": "endpoint"}]
    assert renamed["modules"] == ["orders"]
    # the class moved to another folder in the same period: the file name is enough, and the item names both files
    moved = items["Endpoint path changed: PUT /core/account to /account"]
    assert moved["measures"]["file"] == "account/web/Account.java" and moved["measures"]["file_before"] == "core/web/Account.java"
    assert moved["summary"].endswith("changed to /account (save in account/web/Account.java, before in core/web/Account.java).")


def test_a_path_under_other_variable_names_is_the_same_address():
    # a client sends a value, not the name of the variable: nothing differs
    assert differences(api_side(("GET", "/a/{id}", "get", "A.java")), api_side(("GET", "/a/{userId}", "get", "A.java"))) == []
    # the same address with another handler is a moved endpoint, shown with its later path
    (moved,) = api_items(API_CTX, api_side(("GET", "/a/{id}/files", "files", "A.java")),
                         api_side(("GET", "/a/{userId}/files", "userFiles", "A.java")), "")
    assert moved["type"] == "api_changed" and moved["title"] == "Endpoint moved: GET /a/{userId}/files"
    assert moved["measures"]["path"] == "/a/{userId}/files" and moved["measures"]["handler_before"] == "files"
    # a pattern decides which requests match, so it belongs to the address
    assert differences(api_side(("GET", "/a/{id:[0-9]+}", "get", "A.java")),
                       api_side(("GET", "/a/{name:[a-z]+}", "get", "A.java"))) == [("api_path_changed", "/a/{name:[a-z]+}")]


def test_an_endpoint_is_paired_only_with_its_one_counterpart():
    both = [("GET", "/a", "get", "A.java"), ("GET", "/b", "get", "A.java")]
    # two handlers of one name in a file that both got another path: nothing says which became which
    assert differences(api_side(*both), api_side(("GET", "/c", "get", "A.java"), ("GET", "/d", "get", "A.java"))) == [
        ("api_added", "/c"), ("api_added", "/d"), ("api_removed", "/a"), ("api_removed", "/b")]
    # only one of them got another path: the other one is on both sides and is no candidate
    assert differences(api_side(*both), api_side(("GET", "/a", "get", "A.java"), ("GET", "/c", "get", "A.java"))) == [
        ("api_path_changed", "/c")]
    # one removed endpoint and two added ones
    assert differences(api_side(both[0]), api_side(("GET", "/c", "get", "A.java"), ("GET", "/d", "get", "A.java"))) == [
        ("api_added", "/c"), ("api_added", "/d"), ("api_removed", "/a")]
    # another method or another handler name is another endpoint
    assert differences(api_side(both[0]), api_side(("POST", "/c", "get", "A.java"), ("GET", "/d", "find", "A.java"))) == [
        ("api_added", "/c"), ("api_added", "/d"), ("api_removed", "/a")]
    # an entry without a handler name, as in a description file without operation ids, is never paired
    assert differences(api_side(("GET", "/a", "", "openapi.yaml")), api_side(("GET", "/c", "", "openapi.yaml"))) == [
        ("api_added", "/c"), ("api_removed", "/a")]
    # description files share their name and their operation ids: an entry is paired within its file only
    assert differences(api_side(("GET", "/status", "getStatus", "openapi.yaml", "spec")),
                       api_side(("GET", "/state", "getStatus", "openapi.yaml", "spec"))) == [("api_path_changed", "/state")]
    assert differences(api_side(("GET", "/billing/status", "getStatus", "billing/openapi.yaml", "spec")),
                       api_side(("GET", "/search/status", "getStatus", "search/openapi.yaml", "spec"))) == [
        ("api_added", "/search/status"), ("api_removed", "/billing/status")]


def test_a_file_of_the_same_name_is_the_same_class_only_when_the_file_moved():
    # v1/Users.java is still there with another endpoint, so v2/Users.java is another class
    assert differences(api_side(("GET", "/v1/users", "list", "v1/Users.java"), ("GET", "/v1/me", "me", "v1/Users.java")),
                       api_side(("GET", "/v2/users", "list", "v2/Users.java"), ("GET", "/v1/me", "me", "v1/Users.java"))) == [
        ("api_added", "/v2/users"), ("api_removed", "/v1/users")]
    # v2/Users.java was there before, so the handler did not come with its file
    assert differences(api_side(("GET", "/v1/users", "list", "v1/Users.java"), ("GET", "/v2/me", "me", "v2/Users.java")),
                       api_side(("GET", "/v2/users", "list", "v2/Users.java"), ("GET", "/v2/me", "me", "v2/Users.java"))) == [
        ("api_added", "/v2/users"), ("api_removed", "/v1/users")]
    # both classes got other paths: each handler is paired within its own file, not refused as two candidates
    assert differences(api_side(("GET", "/v1/users", "list", "v1/Users.java"), ("GET", "/v2/users", "list", "v2/Users.java")),
                       api_side(("GET", "/v1/people", "list", "v1/Users.java"), ("GET", "/v2/people", "list", "v2/Users.java"))) == [
        ("api_path_changed", "/v1/people"), ("api_path_changed", "/v2/people")]
    # a/X.java is still there and cannot say which of its handlers became which: it takes no part, so it does
    # not stand between b/X.java, which moved to c/X.java, and its handler
    assert differences(api_side(("GET", "/a1", "get", "a/X.java"), ("GET", "/a2", "get", "a/X.java"), ("GET", "/b", "get", "b/X.java")),
                       api_side(("GET", "/a3", "get", "a/X.java"), ("GET", "/c", "get", "c/X.java"))) == [
        ("api_added", "/a3"), ("api_path_changed", "/c"), ("api_removed", "/a1"), ("api_removed", "/a2")]


def test_a_handler_of_a_split_or_renamed_class_is_paired_when_the_path_ends_the_same():
    old = [("GET", "/core/courses/{id}", "getCourse", "core/CourseResource.java")]
    new = [("GET", "/course/courses/{courseId}", "getCourse", "course/CourseOverviewResource.java")]
    (item,) = api_items(API_CTX, api_side(*old), api_side(*new), "Between x and y")
    assert item["type"] == "api_path_changed" and item["measures"]["path_before"] == "/core/courses/{id}"
    assert item["summary"] == ("Between x and y the path of the endpoint GET /core/courses/{id} changed to "
                               "/course/courses/{courseId} (getCourse in course/CourseOverviewResource.java, before in "
                               "core/CourseResource.java).")
    unpaired = [("api_added", "/course/courses/{courseId}"), ("api_removed", "/core/courses/{id}")]
    # the earlier class still serves an endpoint, so it was not split or renamed as a whole
    kept = ("GET", "/core/kept", "kept", "core/CourseResource.java")
    assert differences(api_side(*old, kept), api_side(*new, kept)) == unpaired
    # the later class served an endpoint before, so a handler of that name may be new there
    there = ("GET", "/course/there", "there", "course/CourseOverviewResource.java")
    assert differences(api_side(*old, there), api_side(*new, there)) == unpaired
    # a second candidate in any file
    assert differences(api_side(*old), api_side(*new, ("GET", "/exam/courses/{id}", "getCourse", "exam/ExamResource.java"))) == [
        ("api_added", "/course/courses/{courseId}"), ("api_added", "/exam/courses/{id}"), ("api_removed", "/core/courses/{id}")]
    # a handler name alone says little: a path that ends otherwise is another resource
    assert differences(api_side(("GET", "/audits/{id}", "get", "AuditResource.java")),
                       api_side(("GET", "/courses/{id}/home", "get", "CourseHomeResource.java"))) == [
        ("api_added", "/courses/{id}/home"), ("api_removed", "/audits/{id}")]
    assert path_end("/api/core/courses/{courseId}") == "courses/{}" and path_end("/files/{id}/*") == "files/{}/*"
