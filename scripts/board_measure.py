"""The measures of one board for the comparison of docs/adr/0317, as JSON.

Run from the repository root with the venv:

    uv run python scripts/board_measure.py --tree <tree> --board <file.sqlite> [--config <repo.json>] [--reps 7]

``--tree`` selects the code as in board_scenarios.py. ``--config`` is the repo configuration the export needs;
by default ``<board>.repo.json``, which ``board_scenarios.py --scale`` writes next to its board.

Counts come from ``sqlite_master`` and work for any layout of tables. Times are the median of ``--reps``
repetitions, each on a fresh ``Board``, so no cache of an earlier read helps. The files are in the page cache of
the OS after the first repetition: "cold" means a cold ``Board``, not a cold disk.

The static measures read the source of the tree. They are found by simple patterns and are meant to be read
by a person: the lists say where to look, the counts are only as good as the patterns.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from board_scenarios import dump, freeze_clock, load_tree

SEARCH_TERMS = ("cycle", "OrderService", "billing orders", "question")
RELATION_TABLES = ("relations", "run_relations")
# tables whose rows belong to one run: an UPDATE on them can change what a finished run wrote
RUN_TABLES = {"runs", "notes", "relations", "run_relations", "run_outputs", "run_inputs", "note_subjects"}


def table_facts(board: Path) -> dict[str, Any]:
    db = sqlite3.connect(board)
    try:
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        rows = {name: db.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name in tables}
        page_count = db.execute("PRAGMA page_count").fetchone()[0]
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        freelist = db.execute("PRAGMA freelist_count").fetchone()[0]
    finally:
        db.close()
    attachments = board.with_suffix(".att")
    att_bytes = sum(p.stat().st_size for p in attachments.rglob("*") if p.is_file()) if attachments.is_dir() else 0
    return {
        "rows": rows,
        "relation_rows": sum(rows[t] for t in RELATION_TABLES if t in rows),
        "relation_rows_by_table": {t: rows[t] for t in RELATION_TABLES if t in rows},
        "file_bytes_after_checkpoint": board.stat().st_size,
        "page_count_x_page_size": page_count * page_size,
        "freelist_pages": freelist,
        "attachment_bytes": att_bytes,
    }


def timed(reps: int, setup, action) -> dict[str, Any]:
    """Median of ``reps`` times of ``action(setup())``, setup not counted."""
    values, size = [], None
    for _ in range(reps):
        state = setup()
        try:
            t0 = time.perf_counter()
            result = action(state)
            values.append(time.perf_counter() - t0)
        finally:
            close = getattr(state, "close", None)
            if close:
                close()
        size = len(result) if hasattr(result, "__len__") else None
    return {"median_ms": round(statistics.median(values) * 1000, 2), "reps": reps,
            "all_ms": [round(v * 1000, 2) for v in values], "result_size": size}


def times(board: Path, config: Path | None, reps: int) -> dict[str, Any]:
    from checky.board.store import Board
    from checky.config import RepoConfig
    from checky.export import export_board

    def fresh():
        return Board(board)

    out: dict[str, Any] = {}

    def open_and_current(_none):
        store = Board(board)
        try:
            return store.current_note_ids()
        finally:
            store.close()

    out["open_and_current_note_ids"] = timed(reps, lambda: None, open_and_current)
    probe = fresh()
    try:
        top = sorted(probe.counts_by_kind().items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    finally:
        probe.close()
    out["notes_by_kind"] = {kind: timed(reps, fresh, lambda s, k=kind: s.notes(k)) for kind, _n in top}
    out["search"] = {term: timed(reps, fresh, lambda s, t=term: s.search(t)) for term in SEARCH_TERMS}
    out["relations_current"] = timed(reps, fresh, lambda s: s.relations())
    if config and config.is_file():
        cfg = RepoConfig.model_validate(json.loads(config.read_text(encoding="utf-8")))
        target = Path(tempfile.mkdtemp(prefix="board-measure-export-"))
        try:
            out["export"] = timed(reps, fresh, lambda s: export_board(cfg, s, None, target).name)
            out["export"]["result_size"] = None
        finally:
            shutil.rmtree(target, ignore_errors=True)
    else:
        out["export"] = {"skipped": f"no repo configuration at {config}"}
    return out


def enclosing(tree: ast.AST) -> dict[int, str]:
    """Line -> name of the innermost function around it."""
    names: dict[int, str] = {}

    def visit(node: ast.AST, name: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef) else name
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                for line in range(child.lineno, (child.end_lineno or child.lineno) + 1):
                    names[line] = inner
            visit(child, inner)

    visit(tree, "")
    return names


def cache_resets(store: Path) -> dict[str, Any]:
    text = store.read_text(encoding="utf-8")
    where = enclosing(ast.parse(text))
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        if re.search(r"\b(_current_ids|_current_runs)\s*(:[^=]*)?=", line) and re.search(r"=\s*None\b", line):
            found.append({"line": number, "function": where.get(number, ""), "text": line.strip()})
    resets = [f for f in found if f["function"] != "__init__"]
    return {"count": len(resets), "count_with_init": len(found), "places": found,
            "note": "assignments of None to _current_ids or _current_runs; the one in __init__ starts the cache "
                    "and is not counted as a reset"}


def updates(store: Path) -> dict[str, Any]:
    text = store.read_text(encoding="utf-8")
    where = enclosing(ast.parse(text))
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for pattern, what in ((r"\bUPDATE\s+(\{?\w+\}?)\s+SET\b", "UPDATE"),
                              (r"\bINSERT OR REPLACE INTO\s+(\w+)", "INSERT OR REPLACE"),
                              (r"\bDO UPDATE SET\b", "ON CONFLICT DO UPDATE")):
            match = re.search(pattern, line)
            if not match:
                continue
            table = match.group(1) if match.groups() else _insert_table(text.splitlines(), number)
            found.append({"line": number, "function": where.get(number, ""), "statement": what, "table": table,
                          "on_a_run_table": table in RUN_TABLES or table.startswith("{"),
                          "text": line.strip()[:160]})
    return {"statements": found,
            "update_count": sum(1 for f in found if f["statement"] == "UPDATE"),
            "candidates_on_run_tables": sum(1 for f in found if f["on_a_run_table"]),
            "note": "found by pattern; a table name in braces is chosen at run time. Whether a statement can "
                    "touch the row of a finished run is judged by reading the function around it"}


def _insert_table(lines: list[str], number: int) -> str:
    for line in reversed(lines[max(0, number - 4):number]):
        match = re.search(r"INSERT INTO\s+(\w+)", line)
        if match:
            return match.group(1)
    return "?"


def doctor_checks(doctor: Path) -> dict[str, Any]:
    """Every message the board check can report, and the ones that look like a comparison of two copies."""
    text = doctor.read_text(encoding="utf-8")
    tree = ast.parse(text)
    loops: dict[str, list[tuple[str, str]]] = {}  # loop variable of a message -> (sql, message) pairs
    for node in ast.walk(tree):
        if (isinstance(node, ast.For) and isinstance(node.target, ast.Tuple) and isinstance(node.iter, ast.Tuple)
                and len(node.target.elts) == 2):
            name = node.target.elts[1].id if isinstance(node.target.elts[1], ast.Name) else ""
            pairs = []
            for item in node.iter.elts:
                if isinstance(item, ast.Tuple) and len(item.elts) == 2:
                    pairs.append((ast.unparse(item.elts[0]), _literal(item.elts[1])))
            loops[name] = pairs
    checks = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "append"
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "problems"):
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Call) and getattr(arg.func, "id", "") == "_line" and len(arg.args) >= 2:
            message = arg.args[1]
            if isinstance(message, ast.Name) and message.id in loops:
                checks += [{"line": node.lineno, "message": m, "sql": sql[:200]} for sql, m in loops[message.id]]
                continue
            checks.append({"line": node.lineno, "message": _literal(message), "sql": ""})
        else:
            checks.append({"line": node.lineno, "message": _literal(arg), "sql": ""})
    copy = re.compile(r"missing in the \w+ table|stated by no run|holds .* the board|same place in the order")
    for check in checks:
        check["copy_compare_candidate"] = bool(copy.search(check["message"]) or "LEFT JOIN" in check["sql"])
    return {"checks": checks, "count": len(checks),
            "copy_compare_candidates": [c["message"] for c in checks if c["copy_compare_candidate"]],
            "note": "a candidate joins two tables that hold the same fact (LEFT JOIN ... IS NULL), compares two "
                    "counts of the same rows, or checks the order column runs.seq; to be confirmed by hand"}


def _literal(node: ast.AST) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ast.unparse(node)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--tree", required=True)
    parser.add_argument("--board", required=True)
    parser.add_argument("--config", help="repo configuration as JSON (default: <board>.repo.json)")
    parser.add_argument("--reps", type=int, default=7)
    parser.add_argument("--no-times", action="store_true", help="only counts, sizes and the static measures")
    args = parser.parse_args()
    board = Path(args.board).resolve()
    tree = load_tree(args.tree, board.parent)
    freeze_clock()  # the export writes the time into its manifest; a fixed one keeps the files of each rep alike
    config = Path(args.config) if args.config else Path(f"{board}.repo.json")
    result = {
        "tree": str(tree),
        "board": str(board),
        "tables": table_facts(board),
        "static": {"cache_resets": cache_resets(tree / "src/checky/board/store.py"),
                   "updates": updates(tree / "src/checky/board/store.py"),
                   "doctor": doctor_checks(tree / "src/checky/board/doctor.py")},
    }
    if not args.no_times:
        result["times_machine_dependent"] = times(board, config, args.reps)
        result["tables_after_timing"] = table_facts(board)  # opening a board for writing may change the file
    print(dump(result), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
