"""A stand-in for the metric thinkers, for the tests of the thinkers that read metric.value.

It writes metric.value notes the way the MetricValue schema describes them: one note per module
metric with the module as subject, one note per repo metric, and one note per file table with the
attachment {"rows": {path: number}}. The numbers are simple but real, so the stub also serves a
run on a real repo. Not every metric of the schema is written (no file.fan_in, no file.reach, no
repo.file_cycle_count).
"""

from __future__ import annotations

from bisect import bisect_left
from datetime import datetime, timedelta

from checky.board.model import subject
from checky.runner.manifest import Thinker, needs, optional
from checky.thinkers.drift_diff import cycles


def percentiles(values: dict[str, float]) -> dict[str, float]:
    """Share of the files with a smaller value, 0..1."""
    ordered = sorted(values.values())
    return {path: bisect_left(ordered, value) / len(ordered) for path, value in values.items()}


class StubMetrics(Thinker):
    id = "stub.metrics"
    level = 2
    stage = 2
    frame = "snapshot"
    detail = "all"
    consumes = needs("code.dependency_graph", "code.symbols") + optional("git.commit")
    produces = ("metric.value",)

    def run(self, ctx):
        graph, symbols = ctx.one("code.dependency_graph"), ctx.one("code.symbols")
        if graph is None or symbols is None:
            return
        sources = [graph, symbols]
        label = ctx.frame.label
        structure = ctx.attachment(graph)
        files = ctx.attachment(symbols)["files"]
        module_of = {path: structure["modules"][index] for path, index, test in
                     zip(structure["files"], structure["file_module"], structure["file_test"], strict=True)
                     if not test and index >= 0}
        production = [path for path, test in zip(structure["files"], structure["file_test"], strict=True) if not test]

        since = (datetime.fromisoformat(ctx.frame.date.replace("Z", "+00:00")) - timedelta(days=365)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
        churn = dict.fromkeys(production, 0)
        module_commits: dict[str, int] = {}
        for commit in ctx.inputs("git.commit"):
            if not since < commit.payload["author_date"] <= ctx.frame.date:
                continue
            touched = set()
            for file in commit.payload["files"]:
                if file["path"] in churn:
                    churn[file["path"]] += 1
                    touched.add(module_of.get(file["path"]))
            for module in touched - {None}:
                module_commits[module] = module_commits.get(module, 0) + 1
        complexity = {path: files[path]["complexity"] for path in production}
        loc = {path: files[path]["loc"] for path in production}
        churn_rank, complexity_rank = percentiles(churn), percentiles(complexity)
        hotspot = {path: round(churn_rank[path] * complexity_rank[path], 4) for path in production}
        for metric, rows in (("file.complexity", complexity), ("file.loc", loc), ("file.churn_12m", churn),
                             ("file.hotspot", hotspot)):
            ctx.emit(ctx.note("metric.value", f"Table {metric} of {ctx.repo.name} at {label} with {len(rows)} files.",
                              [subject("repo", ctx.repo.name)], {"metric": metric, "scope": "file_table", "value": len(rows)},
                              attachment={"rows": rows}), sources=sources)

        p = graph.payload
        names = [m["name"] for m in p["modules"]]
        edges = {(e["src"], e["dst"]): e["weight"] for e in p["module_edges"]}
        found = cycles(set(names), edges)
        in_cycle = set().union(*found) if found else set()
        module_complexity: dict[str, int] = {}
        for path in production:
            if path in module_of:
                module_complexity[module_of[path]] = module_complexity.get(module_of[path], 0) + complexity[path]
        repo = {"repo.modules": len(names), "repo.module_edges": len(edges),
                "repo.cross_module_refs": sum(edges.values()), "repo.cycle_count": len(found),
                "repo.resolution_rate": p["resolution"].get("rate"), "repo.files": len(production),
                "repo.loc": sum(loc.values())}
        for metric, value in repo.items():
            ctx.emit(ctx.note("metric.value", f"{metric} of {ctx.repo.name} at {label} is {value}.",
                              [subject("repo", ctx.repo.name)], {"metric": metric, "scope": "repo", "value": value}),
                     sources=sources)
        for node in p["modules"]:
            name = node["name"]
            ca = sum(1 for _src, dst in edges if dst == name)
            ce = sum(1 for src, _dst in edges if src == name)
            values = {"module.fan_in": (ca, {}), "module.fan_out": (ce, {}),
                      "module.instability": (round(ce / (ca + ce), 4) if ca + ce else 0.0, {"ca": ca, "ce": ce}),
                      "module.loc": (node["loc"], {}), "module.files": (node["files"], {}),
                      "module.in_cycle": (int(name in in_cycle), {}),
                      "module.complexity": (module_complexity.get(name, 0), {}),
                      "module.churn_12m": (module_commits.get(name, 0), {})}
            for metric, (value, details) in values.items():
                ctx.emit(ctx.note("metric.value", f"{metric} of {name} at {label} is {value}.", [subject("module", name)],
                                  {"metric": metric, "scope": "module", "value": value, "details": details}),
                         sources=sources)
