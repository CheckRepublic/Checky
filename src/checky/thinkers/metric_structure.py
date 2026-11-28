"""metric.structure: numbers read from the dependency graph of one snapshot.

Per module: fan_in (modules that depend on it), fan_out (modules it depends on), instability
I = Ce / (Ca + Ce) with Ca = fan_in and Ce = fan_out, loc, files, in_cycle. A module without any
dependency has no instability: the note stores 0 and says so in ``details``.

Per repo: modules, module_edges, cross_module_refs (sum of the edge weights), cycle_count
(module cycles), file_cycle_count, resolution_rate, files and loc (production code that belongs
to a module).

Per file, as two tables: fan_in (production files that import it) and reach (production files
that depend on it directly or indirectly). Reach is computed on the condensed graph: cycles are
merged first, then every merged node collects the files above it as a bit set, in topological
order. All files of one cycle have the same reach.
"""

from __future__ import annotations

from typing import Any

import networkx as nx

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers._graphs import GraphView
from checky.thinkers._stats import count


def file_reach(nodes: list[int], edges: list[tuple[int, int]]) -> dict[int, int]:
    """For every node the number of other nodes with a path to it."""
    graph = nx.DiGraph()
    graph.add_nodes_from(nodes)
    graph.add_edges_from(edges)
    condensed = nx.condensation(graph)
    members = {c: 0 for c in condensed}
    size = {}
    position = {node: i for i, node in enumerate(nodes)}
    for c, data in condensed.nodes(data=True):
        size[c] = len(data["members"])
        for node in data["members"]:
            members[c] |= 1 << position[node]
    above = dict.fromkeys(condensed, 0)
    reach: dict[int, int] = {}
    for c in nx.topological_sort(condensed):
        for user in condensed.predecessors(c):
            above[c] |= above[user] | members[user]
        count = above[c].bit_count() + size[c] - 1
        for node in condensed.nodes[c]["members"]:
            reach[node] = count
    return reach


class MetricStructure(Thinker):
    id = "metric.structure"
    version = "1.0.0"
    type = "deterministic"
    level = 2
    stage = 2
    frame = "snapshot"
    detail = "all"
    consumes = needs("code.dependency_graph")
    produces = ("metric.value",)

    def run(self, ctx: RunContext) -> None:
        note = ctx.one("code.dependency_graph")
        if note is None:
            return
        view = GraphView(note, ctx.attachment(note), ctx.repo.role_of)
        label = ctx.frame.label
        nodes = {m["name"]: m for m in note.payload["modules"]}
        weights = view.module_edges()
        users: dict[str, set[str]] = {name: set() for name in nodes}
        used: dict[str, set[str]] = {name: set() for name in nodes}
        for src, dst in weights:
            if src in nodes and dst in nodes:
                used[src].add(dst)
                users[dst].add(src)
        module_cycles = view.module_cycles()
        cycle_size = {name: len(cycle) for cycle in module_cycles for name in cycle}

        def emit(metric: str, scope: str, value: float | None, summary: str, module: str | None = None,
                 unit: str = "", details: dict[str, Any] | None = None, rows: dict[str, float] | None = None) -> None:
            who = subject("module", module) if module else subject("repo", ctx.repo.name)
            payload = {"metric": metric, "scope": scope, "value": value, "unit": unit, "details": details or {},
                       "commit": ctx.frame.commit}
            ctx.emit(ctx.note("metric.value", summary, [who], payload,
                              attachment={"rows": rows} if rows is not None else None), sources=[note])

        for name in sorted(nodes):
            node = nodes[name]
            ca, ce = len(users[name]), len(used[name])
            emit("module.fan_in", "module", ca, f"At {label}, {count(ca, 'module depends', 'modules depend')} on the module {name}.", name,
                 "modules")
            emit("module.fan_out", "module", ce, f"At {label}, the module {name} depends on {count(ce, 'module')}.", name,
                 "modules")
            if ca + ce:
                instability = round(ce / (ca + ce), 4)
                text = (f"At {label}, the module {name} has instability {instability:.2f}: {ce} outgoing and "
                        f"{ca} incoming module dependencies.")
            else:
                instability = 0.0
                text = (f"At {label}, the module {name} has no dependency in either direction, so its instability "
                        f"is not defined and stored as 0.")
            emit("module.instability", "module", instability, text, name, details={"ca": ca, "ce": ce,
                                                                                  "defined": bool(ca + ce)})
            emit("module.loc", "module", node["loc"],
                 f"At {label}, the module {name} has {node['loc']} lines of production code.", name, "lines")
            emit("module.files", "module", node["files"],
                 f"At {label}, the module {name} has {count(node['files'], 'production file')}.", name, "files")
            in_cycle = cycle_size.get(name, 0)
            emit("module.in_cycle", "module", 1 if in_cycle else 0,
                 f"At {label}, the module {name} is part of a dependency cycle of {in_cycle} modules." if in_cycle
                 else f"At {label}, the module {name} is in no dependency cycle between modules.", name)

        production = view.production
        edges = [(s, d) for s, d, _line, _flag in view.edges]
        file_cycles = view.file_cycles()
        refs = sum(weights.values())
        rate = note.payload.get("resolution", {}).get("rate")
        files = sum(m["files"] for m in nodes.values())
        loc = sum(m["loc"] for m in nodes.values())
        unmapped = note.payload.get("unmapped_production_files", 0)
        repo_metrics: list[tuple[str, float | None, str, str, dict[str, Any]]] = [
            ("repo.modules", len(nodes), "modules", f"{ctx.repo.name} has {len(nodes)} modules at {label}.", {}),
            ("repo.module_edges", len(weights), "edges",
             f"At {label}, {len(weights)} dependencies exist between the modules of {ctx.repo.name}.", {}),
            ("repo.cross_module_refs", refs, "references",
             f"At {label}, files of {ctx.repo.name} refer {refs} times to a file of another module.", {}),
            ("repo.cycle_count", len(module_cycles), "cycles",
             f"At {label}, the modules of {ctx.repo.name} form {len(module_cycles)} dependency cycles"
             + (f", the largest with {max(map(len, module_cycles))} modules." if module_cycles else "."),
             {"sizes": sorted(map(len, module_cycles), reverse=True)}),
            ("repo.file_cycle_count", len(file_cycles), "cycles",
             f"At {label}, the production files of {ctx.repo.name} form {len(file_cycles)} dependency cycles"
             + (f", the largest with {max(map(len, file_cycles))} files." if file_cycles else "."),
             {"sizes": sorted(map(len, file_cycles), reverse=True)[:20]}),
            ("repo.resolution_rate", rate, "share",
             f"At {label}, {rate * 100:.1f}% of the imports that point into {ctx.repo.name} were resolved to a file."
             if rate is not None else f"At {label}, no resolution rate is known for {ctx.repo.name}.", {}),
            ("repo.files", files, "files",
             f"At {label}, the modules of {ctx.repo.name} hold {files} production files.",
             {"unmapped_production_files": unmapped}),
            ("repo.loc", loc, "lines",
             f"At {label}, the modules of {ctx.repo.name} hold {loc} lines of production code.", {}),
        ]
        for metric, value, unit, text, details in repo_metrics:
            emit(metric, "repo", value, text, unit=unit, details=details)

        names = view.files
        fan_in = dict.fromkeys(production, 0)
        for _src, dst in edges:
            fan_in[dst] += 1
        reach = file_reach(production, edges)
        for metric, table, what in (("file.fan_in", fan_in, "import it directly"),
                                    ("file.reach", reach, "depend on it directly or indirectly")):
            rows = {names[i]: table[i] for i in production}
            top = min(rows, key=lambda p: (-rows[p], p)) if rows else None
            best = f"; the highest is {rows[top]} for {top}" if top else ""
            emit(metric, "file_table", len(rows),
                 f"For each of the {len(rows)} production files at {label}: the number of production files that "
                 f"{what}{best}.", unit="files", rows=rows)
        ctx.log(f"{label}: {len(nodes)} modules, {len(module_cycles)} module cycles, {len(file_cycles)} file cycles")

