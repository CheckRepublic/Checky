"""detector.structure: the planted cycles of the example repository, and each detector on a small graph."""

from __future__ import annotations

from checky.board.model import subject
from checky.thinkers.detector_structure import DetectorStructure
from checky.thinkers.metric_structure import MetricStructure
from tests.conftest import run_pipeline
from tests.thinkers.stage2_support import (
    INVOICE_SERVICE,
    ORDER_SERVICE,
    GraphStub,
    config,
    findings,
    lines_at,
    metric,
    one,
    run_stage2,
)

FILE_CYCLE = f"cycle.file:{INVOICE_SERVICE}|{ORDER_SERVICE}"


def synthetic(shop_config, tmp_path, files, edges, **limits):
    """Run the two structure thinkers on a graph that the test states itself."""
    shop_config.limits.update(limits)
    lines: list[str] = []
    board, runner = run_pipeline(shop_config, tmp_path / "b.sqlite", log=lines.append,
                                 thinkers=[GraphStub(files, edges), MetricStructure(), DetectorStructure()])
    assert all(r["status"] == "done" and not r["rejected"] for r in runner.report), runner.report
    return board, runner, lines


def test_module_cycle_at_head_names_the_weakest_edge(shop, shop_board):
    board, runner = shop_board
    assert not findings(board, runner, "t0", "cycle.module")
    found = findings(board, runner, "head", "cycle.module")
    assert list(found) == ["cycle.module:billing|orders"]
    note = found["cycle.module:billing|orders"]
    p = note.payload
    assert p["category"] == "architecture" and p["title"] == "Module cycle between billing and orders"
    assert p["measures"] | {"references": 0} == {
        "modules": 2, "edges": 2, "weakest_edge": "billing->orders", "weakest_edge_weight": 2, "references": 0,
        "file_edges": 4, "heuristic_file_edges": 0}
    assert p["modules"] == ["billing", "orders"] and p["graph_selectors"] == ["billing->orders", "orders->billing"]
    assert note.subject[:2] == [subject("module", "billing"), subject("module", "orders")]
    assert note.summary == ("Module cycle between billing and orders: 2 dependencies between them close the circle, "
                            "and the weakest is billing -> orders with 2 references.")
    # the locations are the import lines of the weakest edge
    source = lines_at(shop, p["commit"], INVOICE_SERVICE)
    assert [(loc["path"], loc["start"], loc["end"]) for loc in p["locations"]] == [
        (INVOICE_SERVICE, 3, 3), (INVOICE_SERVICE, 4, 4)]
    assert [source[loc["start"] - 1] for loc in p["locations"]] == [
        "import com.example.shop.orders.domain.Order;", "import com.example.shop.orders.service.OrderService;"]
    graph = one(board, runner, "code.dependency_graph", "head")
    evidence = {(r.dst, r.selector) for r in board.outgoing(note.id, "evidence")}
    assert {(graph.id, "billing->orders"), (graph.id, "orders->billing")} <= evidence
    assert (metric(board, runner, "head", "module.in_cycle", "billing").id, "") in evidence


def test_file_cycle_at_head_shows_both_imports(shop, shop_board):
    board, runner = shop_board
    assert not findings(board, runner, "t0", "cycle.file")
    found = findings(board, runner, "head", "cycle.file")
    assert list(found) == [FILE_CYCLE]
    p = found[FILE_CYCLE].payload
    assert p["title"] == "File cycle between InvoiceService.java and OrderService.java"
    assert p["measures"]["files"] == 2 and p["measures"]["file_edges"] == 2 and p["measures"]["heuristic_file_edges"] == 0
    assert p["files"] == [INVOICE_SERVICE, ORDER_SERVICE] and p["modules"] == ["billing", "orders"]
    assert found[FILE_CYCLE].subject[0] == subject("file", INVOICE_SERVICE)
    shown = {loc["path"]: lines_at(shop, p["commit"], loc["path"])[loc["start"] - 1] for loc in p["locations"]}
    assert shown == {INVOICE_SERVICE: "import com.example.shop.orders.service.OrderService;",
                     ORDER_SERVICE: "import com.example.shop.billing.service.InvoiceService;"}


def test_hub_and_oversized_module(shop_board):
    board, runner = shop_board
    hubs = findings(board, runner, "head", "hub")
    assert set(hubs) == {"hub:billing", "hub:orders"}
    hub = hubs["hub:orders"]
    assert hub.payload["measures"] | {"fan_in_cut": 0, "fan_out_cut": 0} == {
        "fan_in": 2, "fan_out": 2, "fan_in_cut": 0, "fan_out_cut": 0, "percentile": 0.8}
    assert hub.payload["title"] == "Module orders is a hub: 2 modules depend on it and it depends on 2 modules"
    evidence = {r.dst for r in board.outgoing(hub.id, "evidence")}
    assert {metric(board, runner, "head", name, "orders").id for name in ("module.fan_in", "module.fan_out")} <= evidence
    assert all(loc["start"] == loc["end"] and "uses" in loc["role"] for loc in hub.payload["locations"])

    big = findings(board, runner, "head", "oversized_component")["oversized_component:orders"]
    loc = metric(board, runner, "head", "module.loc", "orders").payload["value"]
    assert big.payload["measures"]["loc"] == loc and big.payload["measures"]["ratio"] >= 3
    assert big.payload["locations"][0] == {"path": ORDER_SERVICE, "start": 1, "end": 30,
                                           "role": big.payload["locations"][0]["role"]}
    assert "largest file of orders" in big.payload["locations"][0]["role"]


def test_the_cap_keeps_the_strongest_and_logs_the_rest(shop, tmp_path):
    lines: list[str] = []
    board, runner = run_stage2(config(shop, limits={"max_candidates_per_detector": 1}), tmp_path / "b.sqlite",
                               log=lines.append)
    assert set(findings(board, runner, "head", "hub")) == {"hub:billing"}  # same strength: the first by name
    assert any("hub: 2 found, the 1 strongest kept, 1 dropped" in line for line in lines)
    board.close()


def test_unstable_dependency(shop_config, tmp_path):
    files = {f"{m}/{m.upper()}.java": m for m in "abcdef"}

    def edge(src, dst, line=3):
        return f"{src}/{src.upper()}.java", f"{dst}/{dst.upper()}.java", line, 0

    # a is used by b, c and d and uses e. e is used by a only and uses f.
    board, runner, _ = synthetic(shop_config, tmp_path, files,
                                 [edge("b", "a"), edge("c", "a"), edge("d", "a"), edge("a", "e", 7), edge("e", "f")])
    found = findings(board, runner, "head", "unstable_dependency")
    assert list(found) == ["unstable_dependency:a"]
    p = found["unstable_dependency:a"].payload
    assert p["measures"] == {"instability": 0.25, "dependencies": 1, "less_stable": 1, "share": 1.0, "worst": "e",
                             "worst_instability": 0.5, "worst_references": 1}
    assert p["locations"] == [{"path": "a/A.java", "start": 7, "end": 7,
                               "role": "a (instability 0.25) uses e (instability 0.50) here"}]
    assert p["graph_selectors"] == ["a->e"] and p["modules"] == ["a", "e"]
    assert "depends on 1 less stable module" in p["title"]
    board.close()


def test_a_large_file_cycle_is_one_finding_with_a_stable_key(shop_config, tmp_path):
    # a ring of eight files: six in module a, spread over two folders, and two in module b
    names = [f"a/x/F{i}.java" for i in range(3)] + [f"a/y/G{i}.java" for i in range(3)] + ["b/H0.java", "b/H1.java"]
    files = {name: name.split("/")[0] for name in names}
    ring = [(names[i], names[(i + 1) % len(names)], 10 + i, 1 if i == 0 else 0) for i in range(len(names))]
    board, runner, _ = synthetic(shop_config, tmp_path, files, ring)
    found = findings(board, runner, "head", "cycle.file")
    assert list(found) == ["cycle.file:a|b|6-20"]
    p = found["cycle.file:a|b|6-20"].payload
    assert p["title"] == "File cycle of 8 files in modules a and b"
    assert p["measures"]["files"] == 8 and p["measures"]["file_edges"] == 8 and p["measures"]["heuristic_file_edges"] == 1
    # links between modules come first, then links between folders, then links inside a folder
    assert [(link["from"], link["to"], link["between"]) for link in p["measures"]["thinnest_links"]][:3] == [
        ("a", "b", "modules"), ("b", "a", "modules"), ("a/x", "a/y", "folders")]
    assert p["locations"][0]["path"] == "a/y/G2.java" and p["locations"][0]["start"] == 15
    assert "1 reference from a to b" in p["locations"][0]["role"]
    assert p["graph_selectors"] == ["a->b", "b->a"] and len(p["files"]) == 8
    # the module cycle between a and b is reported as well, and both modules are marked
    assert list(findings(board, runner, "head", "cycle.module")) == ["cycle.module:a|b"]
    board.close()


def test_file_hub(shop_config, tmp_path):
    # hub.java is used by five files and uses five files, the others have one edge each
    files = {"m/hub.java": "m"} | {f"u/U{i}.java": "u" for i in range(5)} | {f"d/D{i}.java": "d" for i in range(5)}
    edges = [(f"u/U{i}.java", "m/hub.java", 3, 0) for i in range(5)]
    edges += [("m/hub.java", f"d/D{i}.java", 4 + i, 0) for i in range(5)]
    board, runner, _ = synthetic(shop_config, tmp_path, files, edges)
    found = findings(board, runner, "head", "hub")
    assert "hub:m/hub.java" in found
    p = found["hub:m/hub.java"].payload
    assert p["measures"]["fan_in"] == 5 and p["measures"]["fan_out"] == 5 and p["measures"]["file_edges"] == 10
    assert p["locations"][0] == {"path": "m/hub.java", "start": 4, "end": 8, "role": "hub.java uses 5 files of the repo"}
    assert found["hub:m/hub.java"].subject == [subject("file", "m/hub.java"), subject("module", "m")]
    board.close()


def test_unmapped_file_cycles_keep_their_locations_and_other_findings(shop_config, tmp_path):
    paths = [f"loose/F{i}.java" for i in range(8)]
    files = {path: None for path in paths} | {"a/A.java": "a", "b/B.java": "b"}
    edges = [(path, paths[(i + 1) % 8], 2, 0) for i, path in enumerate(paths)]
    edges += [(paths[1], paths[0], 4, 0), ("a/A.java", "b/B.java", 3, 0), ("b/B.java", "a/A.java", 4, 0)]
    board, runner, _ = synthetic(shop_config, tmp_path, files, edges)
    large = findings(board, runner, "head", "cycle.file")["cycle.file:loose|6-20"].payload
    assert large["modules"] == [] and "F0.java and F1.java" in large["title"]
    assert large["locations"][0]["path"] == paths[0]
    assert "cycle.module:a|b" in findings(board, runner, "head", "cycle.module")
    board.close()
