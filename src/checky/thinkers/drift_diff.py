"""drift.diff: what differs between the two snapshots of a pair. Measurements, no judgment.

Item types (see the DriftItem schema):

- new_usage, edge_removed, edge_weight: module edges that appeared, disappeared or changed their
  weight clearly. Only edges between modules that exist at both snapshots.
- edge_targets: a module edge that stayed, but with other imports behind it, for example a file
  that now imports the api of a module instead of a repository. Only the largest per pair.
- cycle_added, cycle_removed: the module cycles (strongly connected components with two or more
  modules) of both graphs compared. A cycle that gained modules counts as added with the field
  ``joined``, one that lost modules as removed with the field ``left``.
- metric_delta: every repo metric that changed, and module metrics that changed clearly. Modules
  that exist at one snapshot only are named in one item on repo.modules (``added_modules``,
  ``removed_modules``), not edge by edge.
- hotspot_emerging: files that are hotspots at the later snapshot and whose hotspot value rose
  clearly. A file that was renamed between the snapshots has no earlier value under its new
  path and is left out, like a new file.
- api_added, api_removed, api_changed: endpoints by method and path, when both snapshots have an
  api.surface note.

A module metric counts when it changed by ``drift_module_metric_min_relative``. A repo grows over
time, so a count (lines, complexity) must also have moved that much against the repo: as the
module's share of the total of all modules, and fan-in and fan-out as a share of the other
modules. A module that grew as fast as the repo shows no drift. Instability is a ratio and is
compared as it is.

direction is read from the measurement alone: a new cycle is worse, a removed one better, a
rising cycle count or fan-out is worse. Everything else is neutral.

magnitude is the share of the later system an item touches, 0..1: changed references divided by
all references between modules (a new or removed edge adds one divided by all module edges),
modules of a cycle divided by all modules, the relative change of a repo metric, the change of a
module's share (fan-in and fan-out: the changed edges divided by all module edges), the rise of a
hotspot value divided by the number of hotspots, one endpoint divided by all endpoints.

A light pair (a step between two quarterly snapshots) keeps only items at or above
``drift_light_min_magnitude``. A key pair keeps all.

Only the two dependency graphs are needed. Without metric notes or without an api.surface note
at both snapshots, the items that rest on them are missing and the others are still written.
When only one of the two snapshots has such a note, the log names it.
See docs/adr/0062.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers._hotspots import top_hotspot_paths

MAX_LOCATIONS = 5
MAX_SELECTORS = 20
MAX_SUBJECT_MODULES = 10
LABELS = {
    "repo.modules": "Modules", "repo.module_edges": "Module edges",
    "repo.cross_module_refs": "References between modules", "repo.cycle_count": "Module cycles",
    "repo.file_cycle_count": "File cycles", "repo.resolution_rate": "Resolution rate", "repo.files": "Files",
    "repo.loc": "Lines of code", "module.fan_in": "Fan-in", "module.fan_out": "Fan-out",
    "module.instability": "Instability", "module.loc": "Lines of code", "module.files": "Files",
    "module.complexity": "Complexity", "module.churn_12m": "Commits in twelve months",
}
RISING_IS_WORSE = ("repo.cycle_count", "repo.file_cycle_count", "module.fan_out")
# Not compared as a metric: repo.modules is written from the graphs with the module names. module.in_cycle
# is covered by the cycle items. module.files says what module.loc says. module.churn_12m is activity, not
# structure: where the work moved shows in the hotspot items.
NOT_COMPARED = ("repo.modules", "module.in_cycle", "module.files", "module.churn_12m")
RATIOS = ("module.instability",)  # compared as they are
OF_OTHER_MODULES = ("module.fan_in", "module.fan_out")  # compared as a share of the other modules
# every other module metric is a count and is compared as the module's share of the total of all modules
Item = dict[str, Any]
FileEdges = dict[tuple[str, str], dict[tuple[str, str], tuple[int, int]]]


def number(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".") if value != int(value) else str(int(value))


def listing(names: list[str], limit: int = 4) -> str:
    """ "a", "a and b", "a, b, c and 5 more"."""
    if len(names) > limit:
        return f"{', '.join(names[:limit - 1])} and {len(names) - limit + 1} more"
    return " and ".join(filter(None, [", ".join(names[:-1]), *names[-1:]]))


def share(part: float, whole: float) -> float:
    return min(1.0, part / whole) if whole > 0 else 0.0


def import_role(flag: int, target: str) -> str:
    return f"{'heuristic reference to' if flag else 'import of'} {PurePosixPath(target).name}"


def tail(path: str, parts: int = 2) -> str:
    return "/".join(path.split("/")[-parts:])


def cycles(modules: set[str], edges: dict[tuple[str, str], Any]) -> list[frozenset[str]]:
    """Strongly connected components with at least two modules (Tarjan), sorted."""
    targets: dict[str, list[str]] = {m: [] for m in modules}
    for src, dst in sorted(edges):
        if src in targets and dst in targets:
            targets[src].append(dst)
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    found: list[frozenset[str]] = []

    def visit(node: str) -> None:
        index[node] = low[node] = len(index)
        stack.append(node)
        on_stack.add(node)
        for nxt in targets[node]:
            if nxt not in index:
                visit(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in on_stack:
                low[node] = min(low[node], index[nxt])
        if low[node] == index[node]:
            component = set()
            while True:
                member = stack.pop()
                on_stack.discard(member)
                component.add(member)
                if member == node:
                    break
            if len(component) > 1:
                found.append(frozenset(component))

    for module in sorted(modules):
        if module not in index:
            visit(module)
    return sorted(found, key=sorted)


@dataclass
class Side:
    """What one snapshot of the pair offers."""

    graph: Note | None = None
    modules: dict[str, dict[str, Any]] = field(default_factory=dict)  # name -> node of the graph payload
    edges: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)  # (src, dst) -> module edge
    files: FileEdges = field(default_factory=dict)  # (src module, dst module) -> {(src file, dst file): (flag, line)}
    repo: dict[str, Note] = field(default_factory=dict)  # metric -> note
    module: dict[tuple[str, str], Note] = field(default_factory=dict)  # (metric, module) -> note
    tables: dict[str, Note] = field(default_factory=dict)  # metric -> file table note
    api: Note | None = None

    @property
    def refs(self) -> int:
        return sum(e["weight"] for e in self.edges.values())

    @property
    def has_metrics(self) -> bool:
        return bool(self.repo or self.module or self.tables)


def file_edges(graph: dict[str, Any]) -> FileEdges:
    """The production file edges of a graph attachment that cross a module border, by module pair."""
    files, file_module, modules = graph["files"], graph["file_module"], graph["modules"]
    out: FileEdges = {}
    for src, dst, line, flag in graph.get("edges", []):
        a, b = file_module[src], file_module[dst]
        if a >= 0 and b >= 0 and a != b:
            out.setdefault((modules[a], modules[b]), {})[files[src], files[dst]] = (flag, line)
    return out


def side_of(ctx: RunContext, frame_key: str) -> Side:
    side = Side()
    graphs = ctx.inputs("code.dependency_graph", frame=frame_key)
    if graphs:
        side.graph = graphs[-1]
        side.modules = {m["name"]: m for m in side.graph.payload["modules"]}
        side.edges = {(e["src"], e["dst"]): e for e in side.graph.payload["module_edges"]}
        attachment = ctx.attachment(side.graph)
        side.files = file_edges(attachment) if attachment else {}
    for note in ctx.inputs("metric.value", frame=frame_key):
        p = note.payload
        if p["scope"] == "repo":
            side.repo[p["metric"]] = note
        elif p["scope"] == "file_table":
            side.tables[p["metric"]] = note
        elif p["scope"] == "module":
            module = next((s["ref"] for s in note.subject if s["type"] == "module"), None)
            if module:
                side.module[p["metric"], module] = note
    surfaces = ctx.inputs("api.surface", frame=frame_key)
    side.api = surfaces[-1] if surfaces else None
    return side


def edge_items(old: Side, new: Side, t: dict[str, Any], between: str) -> list[Item]:
    both = set(old.modules) & set(new.modules)
    out: list[Item] = []
    retargeted: list[Item] = []
    for src, dst in sorted(set(old.edges) | set(new.edges)):
        if src not in both or dst not in both:
            continue
        before = old.edges[src, dst]["weight"] if (src, dst) in old.edges else 0
        after = new.edges[src, dst]["weight"] if (src, dst) in new.edges else 0
        was, now = old.files.get((src, dst), {}), new.files.get((src, dst), {})
        base = {"modules": [src, dst], "graph_selectors": [f"{src}->{dst}"], "sources": [old.graph, new.graph],
                "direction": "neutral", "magnitude": share(abs(after - before), new.refs), "evidence": new.graph}
        if not before or not after:  # the module graph itself changed: one edge of all edges, plus its references
            base["magnitude"] = min(1.0, share(1, len(new.edges)) + base["magnitude"])
        if not before:
            first = sorted((flag, a, b, line) for (a, b), (flag, line) in now.items())[:MAX_LOCATIONS]
            out.append({**base, "type": "new_usage", "title": f"New usage: {src} uses {dst}",
                        "summary": f"{between} {src} started to use {dst}: {after} reference{'s' if after != 1 else ''} "
                                   "now, none before.",
                        "measures": {"src": src, "dst": dst, "weight_after": after},
                        "locations": [{"path": a, "start": line, "end": line, "role": import_role(flag, b)}
                                      for flag, a, b, line in first]})
        elif not after:
            out.append({**base, "type": "edge_removed", "title": f"{src} no longer uses {dst}",
                        "summary": f"{between} {src} stopped using {dst}: {before} reference{'s' if before != 1 else ''} "
                                   "before, none now.",
                        "measures": {"src": src, "dst": dst, "weight_before": before}, "evidence": old.graph})
        elif (abs(after - before) >= t["drift_edge_weight_min_refs"]
              and max(after, before) >= t["drift_edge_weight_factor"] * min(after, before)):
            out.append({**base, "type": "edge_weight",
                        "title": f"{src} uses {dst} {'more' if after > before else 'less'}: {before} to {after} references",
                        "summary": f"{between} the references from {src} to {dst} "
                                   f"{'rose' if after > before else 'fell'} from {before} to {after}.",
                        "measures": {"src": src, "dst": dst, "weight_before": before, "weight_after": after}})
        else:
            added = sorted((flag, a, b, line) for (a, b), (flag, line) in now.items() if (a, b) not in was)
            removed = sorted(pair for pair in was if pair not in now)
            if not added and not removed:
                continue
            parts = []
            if added:
                parts.append(f"{len(added)} added ({PurePosixPath(added[0][1]).name} now imports {tail(added[0][2])})")
            if removed:
                parts.append(f"{len(removed)} removed ({PurePosixPath(removed[0][0]).name} no longer imports "
                             f"{tail(removed[0][1])})")
            retargeted.append({
                **base, "type": "edge_targets", "magnitude": share(len(added) + len(removed), new.refs),
                "title": f"{src} imports other files of {dst}: {len(added)} added, {len(removed)} removed",
                "summary": f"{between} {src} changed which files of {dst} it imports: {', '.join(parts)}; "
                           f"{before} reference{'s' if before != 1 else ''} before, {after} now.",
                "measures": {"src": src, "dst": dst, "weight_before": before, "weight_after": after,
                             "added_count": len(added), "removed_count": len(removed),
                             "added": [{"src_file": a, "dst_file": b, "line": line}
                                       for _flag, a, b, line in added[:MAX_LOCATIONS]],
                             "removed": [{"src_file": a, "dst_file": b} for a, b in removed[:MAX_LOCATIONS]]},
                "locations": [{"path": a, "start": line, "end": line, "role": import_role(flag, b)}
                              for flag, a, b, line in added[:MAX_LOCATIONS]]})
    retargeted.sort(key=lambda i: (-i["magnitude"], i["title"]))
    return out + retargeted[: t["drift_edge_targets_max"]]


def cycle_items(old: Side, new: Side, between: str) -> list[Item]:
    before, after = cycles(set(old.modules), old.edges), cycles(set(new.modules), new.edges)
    in_old = set().union(*before) if before else set()
    in_new = set().union(*after) if after else set()
    out: list[Item] = []

    def item(kind: str, side: Side, members: frozenset[str], moved: list[str], title: str, summary: str) -> Item:
        names = sorted(members)
        selectors = [f"{a}->{b}" for a, b in sorted(side.edges) if a in members and b in members][:MAX_SELECTORS]
        measures: dict[str, Any] = {"modules": names}
        if moved:
            measures["joined" if kind == "cycle_added" else "left"] = moved
        return {"type": kind, "title": title, "summary": summary, "measures": measures, "modules": names,
                "direction": "worse" if kind == "cycle_added" else "better",
                "magnitude": share(len(moved or names), len(new.modules)), "graph_selectors": selectors,
                "sources": [old.graph, new.graph], "evidence": side.graph}

    for cycle in after:
        if cycle in before:
            continue
        names, joined = sorted(cycle), sorted(cycle - in_old)
        if not cycle & in_old:
            out.append(item("cycle_added", new, cycle, [], f"New module cycle between {listing(names)}",
                            f"{between} a module cycle appeared between {listing(names)}."))
        elif joined:
            out.append(item("cycle_added", new, cycle, joined,
                            f"Module cycle grew to {len(names)} modules: {listing(joined)} joined",
                            f"{between} the module cycle around {listing(sorted(cycle - set(joined)))} grew to "
                            f"{len(names)} modules: {listing(joined)} joined."))
    for cycle in before:
        if cycle in after:
            continue
        names, left = sorted(cycle), sorted((cycle - in_new) & set(new.modules))
        if not cycle & in_new:
            out.append(item("cycle_removed", old, cycle, [], f"Module cycle between {listing(names)} is gone",
                            f"{between} the module cycle between {listing(names)} disappeared."))
        elif left:
            out.append(item("cycle_removed", old, cycle, left,
                            f"Module cycle of {len(names)} modules lost {listing(left)}",
                            f"{between} {listing(left)} left the module cycle of {len(names)} modules "
                            f"around {listing(sorted(cycle - set(left)))}."))
    return out


def module_set_item(old: Side, new: Side, between: str) -> list[Item]:
    added, removed = sorted(set(new.modules) - set(old.modules)), sorted(set(old.modules) - set(new.modules))
    before, after = len(old.modules), len(new.modules)
    if not added and not removed:
        return []
    moved = [(names, word) for names, word in ((added, "added"), (removed, "removed")) if names]
    return [{"type": "metric_delta",
             "title": f"Modules went from {before} to {after}: " + ", ".join(f"{len(n)} {word}" for n, word in moved),
             "summary": f"{between} the number of modules went from {before} to {after}: "
                        + ", ".join(f"{len(n)} {word} ({listing(n)})" for n, word in moved) + ".",
             "measures": {"metric": "repo.modules", "before": before, "after": after, "delta": after - before,
                          "relative": round((after - before) / before, 4) if before else None,
                          "added_modules": added, "removed_modules": removed},
             "modules": [], "direction": "neutral", "magnitude": share(len(added) + len(removed), max(before, after)),
             "sources": [old.graph, new.graph]}]


def metric_items(old: Side, new: Side, t: dict[str, Any], between: str) -> list[Item]:
    out: list[Item] = []
    for metric in sorted(set(old.repo) & set(new.repo)):
        first, second = old.repo[metric], new.repo[metric]
        before, after = first.payload.get("value"), second.payload.get("value")
        if metric in NOT_COMPARED or before is None or after is None or before == after:
            continue
        relative = (after - before) / abs(before) if before else None
        out.append(_metric_item(metric, None, first, second, relative, {}, between,
                                min(1.0, abs(relative)) if relative is not None else 1.0, ""))

    code = sum(m.get("loc", 0) for m in new.modules.values())
    totals: list[dict[str, float]] = [{}, {}]  # per side: metric -> sum over all modules
    for side, total in zip((old, new), totals, strict=True):
        for (metric, _module), note in side.module.items():
            total[metric] = total.get(metric, 0) + (note.payload.get("value") or 0)
    for metric, module in sorted(set(old.module) & set(new.module)):
        first, second = old.module[metric, module], new.module[metric, module]
        before, after = first.payload.get("value"), second.payload.get("value")
        if metric in NOT_COMPARED or before is None or after is None or before == after:
            continue
        relative = (after - before) / abs(before) if before else None
        if relative is not None and abs(relative) < t["drift_module_metric_min_relative"]:
            continue  # the module itself did not change clearly
        if metric in RATIOS:  # already relative to the module: weighted with the module's share of the code
            weight = share(new.modules.get(module, {}).get("loc", 0), code) if code else share(1, len(new.modules))
            out.append(_metric_item(metric, module, first, second, relative, {}, between, abs(after - before) * weight, ""))
            continue
        if metric in OF_OTHER_MODULES:
            bases, of = (len(old.modules) - 1, len(new.modules) - 1), "of the other modules"
        else:
            bases, of = (totals[0][metric], totals[1][metric]), "of the total of all modules"
        if bases[0] <= 0 or bases[1] <= 0:
            continue
        part_before, part_after = before / bases[0], after / bases[1]
        if (part_after - part_before) * (after - before) <= 0:
            continue  # the module moved with the repo, or less
        if part_before and abs(part_after / part_before - 1) < t["drift_module_metric_min_relative"]:
            continue
        note = f", from {part_before * 100:.1f}% to {part_after * 100:.1f}% {of}"
        # fan-in and fan-out count module edges, so they weigh like the edges they stand for
        size = share(abs(after - before), len(new.edges)) if metric in OF_OTHER_MODULES else abs(part_after - part_before)
        out.append(_metric_item(metric, module, first, second, relative,
                                {"share_before": round(part_before, 4), "share_after": round(part_after, 4)}, between,
                                min(1.0, size), note))
    return out


def _metric_item(metric: str, module: str | None, first: Note, second: Note, relative: float | None,
                 more: dict[str, Any], between: str, magnitude: float, note: str) -> Item:
    before, after = first.payload["value"], second.payload["value"]
    label = LABELS.get(metric, metric)
    moved = "rose" if after > before else "fell"
    direction = "neutral"
    if metric in RISING_IS_WORSE:
        direction = "worse" if after > before else "better"
    percent = f" ({relative * 100:+.0f}%)" if relative is not None else ""
    of = f" of {module}" if module else ""
    return {"type": "metric_delta", "title": f"{label}{of} {moved} from {number(before)} to {number(after)}",
            "summary": f"{between} {label[0].lower()}{label[1:]}{of} {moved} from {number(before)} to "
                       f"{number(after)}{percent}{note}.",
            "measures": {"metric": metric, "before": before, "after": after, "delta": round(after - before, 6),
                         "relative": round(relative, 4) if relative is not None else None, **more},
            "modules": [module] if module else [], "direction": direction, "magnitude": magnitude,
            "sources": [first, second]}


def hotspot_items(ctx: RunContext, old: Side, new: Side, t: dict[str, Any], between: str) -> list[Item]:
    first, second = old.tables.get("file.hotspot"), new.tables.get("file.hotspot")
    if first is None or second is None:
        return []
    before, after = ctx.attachment(first)["rows"], ctx.attachment(second)["rows"]
    # the commits behind the value, when the table is there: in a quiet repo one commit can make a hotspot
    churn = [ctx.attachment(side.tables["file.churn_12m"])["rows"] if "file.churn_12m" in side.tables else {}
             for side in (old, new)]
    hot = top_hotspot_paths(after, t["hotspot_percentile"])
    out: list[Item] = []
    for path in sorted(hot):
        if path not in before or after[path] - before[path] < t["drift_hotspot_min_rise"]:
            continue
        module = ctx.repo.module_of(path)[0]
        measures = {"path": path, "before": before[path], "after": after[path]}
        commits = ""
        if path in churn[0] and path in churn[1]:
            measures |= {"commits_before": churn[0][path], "commits_after": churn[1][path]}
            commits = (f", with {number(churn[1][path])} commit{'s' if churn[1][path] != 1 else ''} in the twelve "
                       f"months before the later snapshot and {number(churn[0][path])} before the earlier one")
        out.append({"type": "hotspot_emerging", "title": f"Emerging hotspot: {PurePosixPath(path).name}",
                    "summary": f"{between} {path} became a hotspot: its hotspot value rose from "
                               f"{number(before[path])} to {number(after[path])}{commits}.",
                    "measures": measures, "modules": [module] if module else [], "direction": "worse",
                    "magnitude": share(after[path] - before[path], len(hot)), "sources": [first, second],
                    "file": path})
    return out


def api_items(ctx: RunContext, old: Side, new: Side, between: str) -> list[Item]:
    if old.api is None or new.api is None:
        return []

    def by_route(note: Note) -> dict[tuple[str, str], dict[str, Any]]:
        routes: dict[tuple[str, str], dict[str, Any]] = {}
        endpoints = sorted(ctx.attachment(note)["endpoints"],
                           key=lambda e: (e["source"] != "annotation", e["file"], e["line"] or 0, e["handler"]))
        for endpoint in endpoints:  # an endpoint in the code comes before the same one in a description file
            routes.setdefault((endpoint["method"], endpoint["path"]), endpoint)
        return routes

    before, after = by_route(old.api), by_route(new.api)
    out: list[Item] = []
    for method, path in sorted(set(before) | set(after)):
        was, now = before.get((method, path)), after.get((method, path))
        shown = now or was
        measures = {"method": method, "path": path, "handler": shown["handler"], "file": shown["file"],
                    "line": shown["line"]}
        where = f"{shown['handler'] or 'no handler name'} in {shown['file']}"
        if was is None:
            kind, title = "api_added", f"New endpoint: {method} {path}"
            summary = f"{between} the endpoint {method} {path} was added ({where})."
        elif now is None:
            kind, title = "api_removed", f"Endpoint removed: {method} {path}"
            summary = f"{between} the endpoint {method} {path} was removed (it was {where})."
        elif (was["handler"], was["file"]) != (now["handler"], now["file"]):
            kind, title = "api_changed", f"Endpoint moved: {method} {path}"
            summary = (f"{between} the endpoint {method} {path} moved from {was['handler'] or 'no handler name'} in "
                       f"{was['file']} to {where}.")
            measures |= {"handler_before": was["handler"], "file_before": was["file"]}
        else:
            continue
        item: Item = {"type": kind, "title": title, "summary": summary, "measures": measures,
                      "modules": [shown["module"]] if shown.get("module") else [], "direction": "neutral",
                      "magnitude": share(1, len(after) or len(before)), "sources": [old.api, new.api]}
        if now is not None and now["line"]:
            item["locations"] = [{"path": now["file"], "start": now["line"], "end": now["line"], "role": "endpoint"}]
        out.append(item)
    return out


class DriftDiff(Thinker):
    id = "drift.diff"
    version = "1.0.0"
    type = "deterministic"
    level = 2
    stage = 3
    frame = "pair"
    detail = "all"
    consumes = needs("code.dependency_graph") + optional("metric.value", "api.surface")
    produces = ("drift.item",)

    def fingerprint(self, ctx: RunContext) -> Any:
        thresholds = ctx.settings["ranking"]["thresholds"]
        return {k: thresholds[k] for k in sorted(thresholds) if k.startswith("drift_") or k == "hotspot_percentile"}

    def run(self, ctx: RunContext) -> None:
        frame = ctx.frame
        old, new = side_of(ctx, f"snap:{frame.commit_from[:12]}"), side_of(ctx, f"snap:{frame.commit[:12]}")
        if old.graph is None or new.graph is None:
            without = [label for label, side in ((frame.label_from, old), (frame.label_to, new)) if side.graph is None]
            ctx.log(f"{frame.label}: {' and '.join(without)} has no dependency graph, nothing to compare")
            return
        # a part that only one snapshot has cannot be compared: its items are missing, and the log says so
        for what, was, now in (("metric notes", old.has_metrics, new.has_metrics),
                               ("an api.surface note", old.api is not None, new.api is not None)):
            if was != now:
                ctx.log(f"{frame.label}: only {frame.label_to if now else frame.label_from} has {what}, "
                        f"the items that rest on it are left out")
        t = ctx.settings["ranking"]["thresholds"]
        between = f"Between {frame.label_from} and {frame.label_to}"
        items = (edge_items(old, new, t, between) + cycle_items(old, new, between) + module_set_item(old, new, between)
                 + metric_items(old, new, t, between) + hotspot_items(ctx, old, new, t, between)
                 + api_items(ctx, old, new, between))
        floor = 0.0 if frame.key_frame else t["drift_light_min_magnitude"]
        kept = [i for i in items if i["magnitude"] >= floor]
        for item in sorted(kept, key=lambda i: (-i["magnitude"], i["type"], i["title"])):
            modules = item["modules"]
            subjects = [subject("module", m) for m in modules[:MAX_SUBJECT_MODULES]] or [subject("repo", ctx.repo.name)]
            if item.get("file"):
                subjects.insert(0, subject("file", item["file"]))
            payload = {"type": item["type"], "title": item["title"], "from_commit": frame.commit_from,
                       "to_commit": frame.commit, "direction": item["direction"],
                       "magnitude": round(item["magnitude"], 6), "measures": item["measures"], "modules": modules,
                       "graph_selectors": item.get("graph_selectors", []), "locations": item.get("locations", []),
                       "changes": []}
            note = ctx.emit(ctx.note("drift.item", item["summary"], subjects, payload), sources=item["sources"])
            if note is not None and item.get("evidence") is not None:
                for selector in payload["graph_selectors"]:
                    ctx.relate(note, item["evidence"], "evidence", selector=selector)
        ctx.log(f"{frame.label}: {len(kept)} drift items" + (f", {len(items) - len(kept)} below the floor left out"
                                                           if len(kept) < len(items) else ""))
