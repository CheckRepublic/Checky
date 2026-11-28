"""metric.structure on the example repository: the metrics the MetricValue schema names."""

from __future__ import annotations

from checky.thinkers.metric_structure import file_reach
from tests.thinkers.stage2_support import ORDER, STRINGS, frame_key, metric, one

MODULE_METRICS = ("module.fan_in", "module.fan_out", "module.instability", "module.loc", "module.files",
                  "module.in_cycle")
REPO_METRICS = ("repo.modules", "repo.module_edges", "repo.cross_module_refs", "repo.cycle_count",
                "repo.file_cycle_count", "repo.resolution_rate", "repo.files", "repo.loc")


def test_every_named_metric_is_written_once(shop_board):
    board, runner = shop_board
    graph = one(board, runner, "code.dependency_graph", "head")
    modules = [m["name"] for m in graph.payload["modules"]]
    for label in ("t0", "head"):
        for name in MODULE_METRICS:
            for module in modules:
                note = metric(board, runner, label, name, module)
                assert note.payload["scope"] == "module" and note.level == 2 and label in note.summary
        for name in REPO_METRICS:
            note = metric(board, runner, label, name)
            assert note.payload["scope"] == "repo" and note.subject == [{"type": "repo", "ref": "shop"}]
        for name in ("file.fan_in", "file.reach"):
            note = metric(board, runner, label, name)
            rows = board.attachment(note)["rows"]
            assert note.payload["scope"] == "file_table" and note.payload["value"] == len(rows)
            assert all("/test/" not in path and not path.endswith(".spec.ts") for path in rows)
    sources = board.outgoing(metric(board, runner, "head", "repo.modules").id, "derived_from")
    assert [r.dst for r in sources] == [graph.id]


def test_module_metrics_follow_the_graph(shop_board):
    board, runner = shop_board

    def value(label, name, module):
        return metric(board, runner, label, name, module).payload["value"]

    assert (value("t0", "module.fan_in", "billing"), value("t0", "module.fan_out", "billing")) == (1, 1)
    assert (value("head", "module.fan_in", "billing"), value("head", "module.fan_out", "billing")) == (2, 2)
    instability = metric(board, runner, "head", "module.instability", "billing")
    assert instability.payload["value"] == 0.5 and instability.payload["details"] == {"ca": 2, "ce": 2, "defined": True}
    assert "instability 0.50" in instability.summary
    # shared is used by many modules and uses none: fully stable
    assert value("head", "module.instability", "shared") == 0 and value("head", "module.fan_out", "shared") == 0
    graph = one(board, runner, "code.dependency_graph", "head")
    node = next(m for m in graph.payload["modules"] if m["name"] == "orders")
    assert value("head", "module.loc", "orders") == node["loc"] and value("head", "module.files", "orders") == node["files"]


def test_the_planted_cycle_shows_at_head_only(shop_board):
    board, runner = shop_board
    for label, count in (("t0", 0), ("head", 1)):
        assert metric(board, runner, label, "repo.cycle_count").payload["value"] == count
        assert metric(board, runner, label, "repo.file_cycle_count").payload["value"] == count
        for module in ("orders", "billing"):
            assert metric(board, runner, label, "module.in_cycle", module).payload["value"] == count
        assert metric(board, runner, label, "module.in_cycle", "inventory").payload["value"] == 0
    assert "cycle of 2 modules" in metric(board, runner, "head", "module.in_cycle", "orders").summary


def test_repo_metrics_follow_the_graph(shop_board):
    board, runner = shop_board
    graph = one(board, runner, "code.dependency_graph", "head")

    def value(name):
        return metric(board, runner, "head", name).payload["value"]

    assert value("repo.modules") == len(graph.payload["modules"]) == 8
    assert value("repo.module_edges") == len(graph.payload["module_edges"]) == 11
    assert value("repo.cross_module_refs") == sum(e["weight"] for e in graph.payload["module_edges"])
    assert value("repo.resolution_rate") == graph.payload["resolution"]["rate"]
    assert value("repo.files") == sum(m["files"] for m in graph.payload["modules"])
    assert value("repo.loc") == sum(m["loc"] for m in graph.payload["modules"])


def test_reach_counts_direct_and_indirect_users(shop_board):
    board, runner = shop_board
    graph = one(board, runner, "code.dependency_graph", "head")
    att = board.attachment(graph)
    users: dict[str, set[str]] = {}
    for src, dst, _line, _flag in att["edges"]:
        users.setdefault(att["files"][dst], set()).add(att["files"][src])
    reach = board.attachment(metric(board, runner, "head", "file.reach"))["rows"]
    fan_in = board.attachment(metric(board, runner, "head", "file.fan_in"))["rows"]
    for path in reach:
        seen, todo = set(), [path]
        while todo:
            for user in users.get(todo.pop(), ()):
                if user not in seen and user != path:
                    seen.add(user)
                    todo.append(user)
        assert reach[path] == len(seen), path
        assert fan_in[path] == len(users.get(path, ()))
    assert reach[ORDER] > fan_in[ORDER] >= 5 and reach[STRINGS] == fan_in[STRINGS] > 0
    assert frame_key(runner, "head") == graph.frame


def test_file_reach_merges_cycles():
    # 3 -> 0 -> 1 <-> 2, and 4 stands alone
    reach = file_reach([0, 1, 2, 3, 4], [(3, 0), (0, 1), (1, 2), (2, 1)])
    assert reach == {0: 1, 1: 3, 2: 3, 3: 0, 4: 0}
