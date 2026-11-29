"""metric.change on the example repository: functions plus decision points, churn and the hotspot value."""

from __future__ import annotations

from checky.thinkers._stats import percentile_ranks, quantile
from tests.thinkers.stage2_support import ORDER, ORDER_SERVICE, STOCK_REPORT, metric, one

TABLES = ("file.complexity", "file.loc", "file.churn_12m", "file.hotspot")


def rows(board, runner, label, name):
    return board.attachment(metric(board, runner, label, name))["rows"]


def test_file_tables_hold_the_production_files(shop_board):
    board, runner = shop_board
    symbols = board.attachment(one(board, runner, "code.symbols", "head"))["files"]
    production = sorted(p for p in symbols if "/test/" not in p and not p.endswith(".spec.ts"))
    for name in TABLES:
        note = metric(board, runner, "head", name)
        table = board.attachment(note)["rows"]
        assert sorted(table) == production and note.payload["value"] == len(production)
        assert note.payload["scope"] == "file_table" and "production files at head" in note.summary
    assert rows(board, runner, "head", "file.complexity")[ORDER_SERVICE] == symbols[ORDER_SERVICE]["complexity"]
    assert rows(board, runner, "head", "file.loc")[ORDER_SERVICE] == symbols[ORDER_SERVICE]["loc"]
    sources = {r.dst for r in board.outgoing(metric(board, runner, "head", "file.hotspot").id, "derived_from")}
    assert sources == {one(board, runner, "history.churn", "head").id, one(board, runner, "code.symbols", "head").id}


def test_churn_is_the_last_twelve_months(shop_board):
    board, runner = shop_board
    assert rows(board, runner, "t0", "file.churn_12m")[ORDER_SERVICE] == 8
    churn = rows(board, runner, "head", "file.churn_12m")
    assert churn[ORDER_SERVICE] == 5 and churn[STOCK_REPORT] == 1
    assert churn[ORDER] == 0  # last changed in the first commit


def test_hotspot_is_churn_percentile_times_complexity_percentile(shop_board):
    board, runner = shop_board
    for label in ("t0", "head"):
        churn, complexity = rows(board, runner, label, "file.churn_12m"), rows(board, runner, label, "file.complexity")
        churn_rank, complexity_rank = percentile_ranks(churn), percentile_ranks(complexity)
        hotspot = rows(board, runner, label, "file.hotspot")
        for path, value in hotspot.items():
            assert value == round(churn_rank[path] * complexity_rank[path], 4)
        assert max(hotspot, key=hotspot.get) == ORDER_SERVICE
        assert hotspot[ORDER] == 0  # no commit in the twelve months, so no hotspot, whatever its complexity
    assert rows(board, runner, "t0", "file.hotspot")[ORDER_SERVICE] == 1.0


def test_module_metrics(shop_board):
    board, runner = shop_board
    complexity = rows(board, runner, "head", "file.complexity")
    orders = sum(v for path, v in complexity.items() if "/shop/orders/" in path)
    note = metric(board, runner, "head", "module.complexity", "orders")
    assert note.payload["value"] == orders and str(orders) in note.summary
    assert note.summary == ("At head, the functions plus decision points of the production files of the module "
                            f"orders sum to {orders}.")
    # five changes of OrderService and one of OrderResource in the twelve months before head
    assert metric(board, runner, "head", "module.churn_12m", "orders").payload["value"] == 6
    assert metric(board, runner, "head", "module.churn_12m", "shared").payload["value"] == 0


def test_percentile_rank_and_cut():
    assert percentile_ranks({"a": 0, "b": 0, "c": 5, "d": 9}) == {"a": 0.0, "b": 0.0, "c": 0.6667, "d": 1.0}
    assert percentile_ranks({"only": 7}) == {"only": 0.0} and percentile_ranks({}) == {}
    assert quantile([0, 10], 0.5) == 5 and quantile([1, 2, 3, 4, 5], 0.75) == 4 and quantile([], 0.5) is None


def test_the_texts_name_what_the_measure_counts(shop_board):
    """file.complexity and module.complexity keep their names. No text calls the number complexity."""
    board, runner = shop_board
    table = metric(board, runner, "head", "file.complexity")
    assert table.summary.startswith("For each of the 19 production files at head: its functions plus decision "
                                    "points; the highest is 202 for ")
    assert "times the percentile of its functions plus decision points" in metric(
        board, runner, "head", "file.hotspot").summary
    notes = [n for n in board.notes("metric.value") if n.thinker == "metric.change"]
    assert notes and not any("complexity" in n.summary.lower() for n in notes)
    assert {n.payload["unit"] for n in notes if n.payload["metric"].endswith(".complexity")} == {
        "functions plus decision points"}
