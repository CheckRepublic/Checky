"""detector.structure: cycles, hubs, unstable dependencies and oversized modules of one snapshot.

Every detector reads the dependency graph and the metric notes, and every cut is a percentile
within the repo (``thresholds`` in config/ranking.yaml).

- cycle.module: each group of modules that depend on each other in a circle is one finding. The
  dependency with the fewest references is named as the candidate to cut, with its import lines.
- cycle.file: the same on the production file graph. A cycle of up to five files is named by its
  files. A larger one is one finding that names its size and its five thinnest links. A file edge
  has no weight of its own, so the edges of the cycle are grouped into links: from one module to
  another, or inside a module from one folder to another. The links with the fewest references
  are named, links between modules first, each with one import line. See docs/adr/0041.
- hub: a module, or a file, whose fan-in and fan-out are both at or above ``hub_percentile``.
- unstable_dependency: a stable module (instability below ``unstable_max_instability``) of whose
  dependencies at least the share ``unstable_share`` point to a less stable module.
- oversized_component: a module at or above ``oversized_percentile`` of the module sizes and at
  least ``oversized_median_factor`` times the median.

Findings about files carry ``file_edges`` and ``heuristic_file_edges`` in their measures, the
edges involved and how many of them the resolver found through a heuristic. rank.score reads
its confidence from these.
"""

from __future__ import annotations

from collections import Counter
from posixpath import commonpath, dirname
from statistics import median
from typing import Any

from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers._findings import HEAD_LINES, Draft, location, names, short, write
from checky.thinkers._graphs import Edge, GraphView
from checky.thinkers._stats import Metrics, count, quantile

MAX_LOCATIONS = 5
MAX_SELECTORS = 100
SMALL_CYCLE = 5  # a file cycle up to this size is named by its files
SIZE_CLASSES = ((20, "6-20"), (100, "21-100"), (500, "101-500"))
MAX_CYCLE_FILES = 30  # files a large cycle lists in its payload
THRESHOLDS = ("hub_percentile", "unstable_share", "unstable_max_instability", "oversized_percentile",
              "oversized_median_factor")


def _size_class(size: int) -> str:
    return next((name for limit, name in SIZE_CLASSES if size <= limit), "over-500")


class DetectorStructure(Thinker):
    id = "detector.structure"
    version = "1.1.0"
    type = "deterministic"
    level = 2
    stage = 2
    frame = "snapshot"
    consumes = needs("code.dependency_graph", "metric.value")
    produces = ("finding.candidate",)

    def fingerprint(self, ctx: RunContext) -> Any:
        thresholds = ctx.settings["ranking"]["thresholds"]
        return {"thresholds": {key: thresholds[key] for key in THRESHOLDS},
                "cap": ctx.repo.limit("max_candidates_per_detector", 40)}

    def run(self, ctx: RunContext) -> None:
        graph = ctx.one("code.dependency_graph")
        if graph is None:
            return
        view = GraphView(graph, ctx.attachment(graph), ctx.repo.role_of)
        metrics = Metrics(ctx, ctx.inputs("metric.value", frame=ctx.frame.key))
        thresholds = ctx.settings["ranking"]["thresholds"]
        drafts = [
            *self._module_cycles(view, metrics),
            *self._file_cycles(view),
            *self._module_hubs(view, metrics, thresholds),
            *self._file_hubs(view, metrics, thresholds),
            *self._unstable(view, metrics, thresholds),
            *self._oversized(view, metrics, thresholds),
        ]
        written = write(ctx, drafts, [graph])
        ctx.log(f"{ctx.frame.label}: " + (", ".join(f"{n} {d}" for d, n in written.items()) or "no findings"))

    # ---- cycles ----

    @staticmethod
    def _module_cycles(view: GraphView, metrics: Metrics) -> list[Draft]:
        weights, between = view.module_edges(), view.between()
        in_cycle = metrics.module.get("module.in_cycle", {})
        drafts = []
        for cycle in view.module_cycles():
            members = set(cycle)
            inner = sorted((w, s, d) for (s, d), w in weights.items() if s in members and d in members)
            weight, src, dst = inner[0]
            lines = between.get((src, dst), [])[:MAX_LOCATIONS]
            file_edges = [e for _w, s, d in inner for e in between.get((s, d), [])]
            busy: Counter[str] = Counter()
            for w, s, d in inner:
                busy[s] += w
                busy[d] += w
            if len(cycle) <= 3:
                title = f"Module cycle between {names(cycle)}"
            else:
                first = sorted(sorted(cycle, key=lambda m: (-busy[m], m))[:3])
                title = f"Module cycle of {len(cycle)} modules, among them {names(first)}"
            selectors = [f"{s}->{d}" for _w, s, d in inner][:MAX_SELECTORS]
            payload = {
                "category": "architecture", "title": title,
                "measures": {"modules": len(cycle), "edges": len(inner), "weakest_edge": f"{src}->{dst}",
                             "weakest_edge_weight": weight, "references": sum(w for w, _s, _d in inner),
                             "file_edges": len(file_edges),
                             "heuristic_file_edges": sum(e[3] for e in file_edges)},
                "locations": [location(s, line, line, f"{src} uses {dst} here: the dependency with the fewest "
                                                        f"references in the cycle") for s, _d, line, _f in lines],
                "graph_selectors": selectors, "modules": cycle,
                "files": sorted({s for s, _d, _line, _f in lines}),
                "details": {"edges": [{"src": s, "dst": d, "weight": w} for w, s, d in inner[:MAX_SELECTORS]]},
            }
            summary = (f"{title}: {len(inner)} dependencies between them close the circle, and the weakest is "
                       f"{src} -> {dst} with {count(weight, 'reference')}.")
            evidence = [(view.note, selector) for selector in selectors[:MAX_LOCATIONS]]
            evidence += [(in_cycle[m], "") for m in cycle if m in in_cycle]
            drafts.append(Draft("cycle.module", "|".join(cycle), (-len(cycle), -len(inner)), summary, payload,
                                evidence))
        return drafts

    @staticmethod
    def _file_cycles(view: GraphView) -> list[Draft]:
        files = view.files
        cycles = sorted(view.file_cycles(), key=lambda c: (-len(c), c))
        component = {index: number for number, cycle in enumerate(cycles) for index in cycle}
        inner: list[list[Edge]] = [[] for _ in cycles]
        for s, d, line, flag in view.edges:
            number = component.get(s)
            if number is not None and component.get(d) == number:
                inner[number].append((files[s], files[d], line, flag))
        drafts = []
        seen: Counter[str] = Counter()
        for cycle, edges in zip(cycles, inner, strict=True):
            paths = [files[i] for i in cycle]
            module = {files[i]: view.module(i) for i in cycle}
            modules = sorted({m for m in module.values() if m})

            def link(edge: Edge, module=module) -> tuple[int, str, str]:
                """What an edge connects: two modules, or two folders of one module, or one folder."""
                a, b = module[edge[0]], module[edge[1]]
                if a and b and a != b:
                    return 0, a, b
                a, b = dirname(edge[0]), dirname(edge[1])
                return (1 if a != b else 2), a, b

            links: dict[tuple[int, str, str], list[Edge]] = {}
            for edge in edges:
                links.setdefault(link(edge), []).append(edge)
            if len(cycle) <= SMALL_CYCLE:
                key = "|".join(paths)
                title = f"File cycle between {names([short(p) for p in paths])}"
                listed = paths
                shown = sorted(edges)[:MAX_LOCATIONS]
                locations = [location(s, line, line, f"{short(s)} uses {short(d)}") for s, d, line, _f in shown]
                thin = []
            else:
                key = "|".join(modules or [commonpath(paths)]) + f"|{_size_class(len(cycle))}"
                seen[key] += 1
                if seen[key] > 1:  # a second cycle of the same modules and size class
                    key += f"#{seen[key]}"
                title = f"File cycle of {len(cycle)} files"
                if len(modules) == 1:
                    title += f" in module {modules[0]}"
                elif 1 < len(modules) <= 3:
                    title += f" in modules {names(modules)}"
                elif modules:
                    title += f" in {len(modules)} modules"
                else:
                    title += f", including {names([short(p) for p in paths[:2]])}"
                # the thinnest links: between modules first, then between folders, each with the fewest references
                thin = sorted(links, key=lambda k: (k[0], len(links[k]), k))[:MAX_LOCATIONS]
                shown = [min(links[k]) for k in thin]
                ends = list(dict.fromkeys(p for s, d, _line, _f in shown for p in (s, d)))
                listed = (ends + [p for p in paths if p not in ends])[:MAX_CYCLE_FILES]
                locations = [
                    location(s, line, line,
                             f"{short(s)} uses {short(d)}: one of {count(len(links[k]), 'reference')} from "
                             f"{k[1] if not k[0] else short(k[1])} to {k[2] if not k[0] else short(k[2])} in the cycle")
                    for k, (s, d, line, _f) in zip(thin, shown, strict=True)]
            crossing = [f"{k[1]}->{k[2]}" for k in thin if not k[0]]
            heuristic = sum(e[3] for e in edges)
            payload = {
                "category": "architecture", "title": title,
                "measures": {"files": len(cycle), "modules": len(modules), "file_edges": len(edges),
                             "heuristic_file_edges": heuristic,
                             "thinnest_links": [{"from": k[1], "to": k[2], "references": len(links[k]),
                                                 "between": ("modules", "folders", "folder")[k[0]]} for k in thin]},
                "locations": locations, "graph_selectors": crossing, "modules": modules, "files": listed,
            }
            if len(listed) < len(paths):
                payload["members"] = sorted(paths)
            summary = (f"{title}: {len(edges)} references between these files close the circle, "
                       f"{heuristic} of them found through a heuristic.")
            evidence = [(view.note, f"{s}->{d}") for s, d, _line, _f in shown]
            evidence += [(view.note, selector) for selector in crossing]
            drafts.append(Draft("cycle.file", key, (-len(cycle), paths[0]), summary, payload, evidence, about="file"))
        return drafts

    # ---- hubs ----

    @staticmethod
    def _module_hubs(view: GraphView, metrics: Metrics, thresholds: dict[str, Any]) -> list[Draft]:
        fan_in, fan_out = metrics.values("module.fan_in"), metrics.values("module.fan_out")
        cut_in = quantile(fan_in.values(), thresholds["hub_percentile"])
        cut_out = quantile(fan_out.values(), thresholds["hub_percentile"])
        weights, between = view.module_edges(), view.between()
        drafts = []
        for module in sorted(set(fan_in) & set(fan_out)):
            ca, ce = fan_in[module], fan_out[module]
            if not (ca and ce and ca >= cut_in and ce >= cut_out):
                continue
            users = sorted(((w, s) for (s, d), w in weights.items() if d == module), key=lambda t: (-t[0], t[1]))
            used = sorted(((w, d) for (s, d), w in weights.items() if s == module), key=lambda t: (-t[0], t[1]))
            locations = []
            for w, src in users[:3]:
                for path, _dst, line, _flag in between.get((src, module), [])[:1]:
                    locations.append(location(path, line, line, f"{src} uses {module} ({w} references)"))
            for w, dst in used[:2]:
                for path, _dst, line, _flag in between.get((module, dst), [])[:1]:
                    locations.append(location(path, line, line, f"{module} uses {dst} ({w} references)"))
            selectors = ([f"{s}->{module}" for _w, s in users] + [f"{module}->{d}" for _w, d in used])[:MAX_SELECTORS]
            title = (f"Module {module} is a hub: {count(ca, 'module depends', 'modules depend')} on it and it "
                     f"depends on {count(ce, 'module')}")
            payload = {
                "category": "architecture", "title": title,
                "measures": {"fan_in": ca, "fan_out": ce, "fan_in_cut": cut_in, "fan_out_cut": cut_out,
                             "percentile": thresholds["hub_percentile"]},
                "locations": locations, "graph_selectors": selectors, "modules": [module],
                "files": list(dict.fromkeys(loc["path"] for loc in locations)),
                "details": {"users": [{"module": s, "references": w} for w, s in users],
                            "used": [{"module": d, "references": w} for w, d in used]},
            }
            evidence = [(view.note, f"{s}->{module}") for _w, s in users[:3]]
            evidence += [(view.note, f"{module}->{d}") for _w, d in used[:2]]
            evidence += [(metrics.module[m][module], "") for m in ("module.fan_in", "module.fan_out")]
            drafts.append(Draft("hub", module, (-(ca * ce), module), f"{title}; both numbers are in the top "
                                f"{(1 - thresholds['hub_percentile']) * 100:.0f}% of the modules.", payload, evidence))
        return drafts

    @staticmethod
    def _file_hubs(view: GraphView, metrics: Metrics, thresholds: dict[str, Any]) -> list[Draft]:
        fan_in = metrics.rows("file.fan_in")
        if not fan_in:
            return []
        outgoing: dict[str, list[Edge]] = {path: [] for path in fan_in}
        incoming: dict[str, list[Edge]] = {path: [] for path in fan_in}
        for edge in view.named_edges():
            if edge[0] in outgoing and edge[1] in incoming:
                outgoing[edge[0]].append(edge)
                incoming[edge[1]].append(edge)
        cut_in = quantile(fan_in.values(), thresholds["hub_percentile"])
        cut_out = quantile((len(e) for e in outgoing.values()), thresholds["hub_percentile"])
        module = view.module_of()
        drafts = []
        for path in sorted(fan_in):
            users, used = incoming[path], outgoing[path]
            if not (users and used and len(users) >= cut_in and len(used) >= cut_out):
                continue
            imports = [e[2] for e in used if not e[3]] or [e[2] for e in used]
            locations = [location(path, min(imports), max(imports), f"{short(path)} uses {len(used)} files of the repo")]
            for src, _dst, line, _flag in sorted(users, key=lambda e: (module.get(e[0]) == module.get(path), e[0]))[:3]:
                locations.append(location(src, line, line, f"{short(src)} uses {short(path)}"))
            title = (f"File {short(path)} is a hub: {len(users)} files use it and it uses {len(used)} files")
            payload = {
                "category": "architecture", "title": title,
                "measures": {"fan_in": len(users), "fan_out": len(used), "fan_in_cut": cut_in, "fan_out_cut": cut_out,
                             "percentile": thresholds["hub_percentile"], "file_edges": len(users) + len(used),
                             "heuristic_file_edges": sum(e[3] for e in users) + sum(e[3] for e in used)},
                "locations": locations, "modules": [module[path]] if module.get(path) else [], "files": [path],
            }
            evidence = [(view.note, path), (metrics.tables["file.fan_in"], path)]
            drafts.append(Draft("hub", path, (-(len(users) * len(used)), path), f"{title}; both numbers are in the "
                                f"top {(1 - thresholds['hub_percentile']) * 100:.0f}% of the production files.",
                                payload, evidence, about="file"))
        return drafts

    # ---- unstable dependency, oversized component ----

    @staticmethod
    def _unstable(view: GraphView, metrics: Metrics, thresholds: dict[str, Any]) -> list[Draft]:
        instability = metrics.values("module.instability")
        notes = metrics.module.get("module.instability", {})
        weights, between = view.module_edges(), view.between()
        drafts = []
        for module in sorted(instability):
            own = instability[module]
            targets = sorted(d for (s, d) in weights if s == module and d in instability)
            if not targets or own >= thresholds["unstable_max_instability"]:
                continue
            worse = sorted((t for t in targets if instability[t] > own),
                           key=lambda t: (-instability[t], -weights[(module, t)], t))
            share = round(len(worse) / len(targets), 4)
            if not worse or share < thresholds["unstable_share"]:
                continue
            worst = worse[0]
            lines = between.get((module, worst), [])[:MAX_LOCATIONS]
            title = (f"Module {module} (instability {own:.2f}) depends on {count(len(worse), 'less stable module')}, "
                     f"the least stable is {worst} ({instability[worst]:.2f})")
            payload = {
                "category": "architecture", "title": title,
                "measures": {"instability": own, "dependencies": len(targets), "less_stable": len(worse),
                             "share": share, "worst": worst, "worst_instability": instability[worst],
                             "worst_references": weights[(module, worst)]},
                "locations": [location(s, line, line, f"{module} (instability {own:.2f}) uses {worst} "
                                                        f"(instability {instability[worst]:.2f}) here")
                              for s, _d, line, _f in lines],
                "graph_selectors": [f"{module}->{t}" for t in worse], "modules": [module, worst],
                "files": sorted({s for s, _d, _line, _f in lines}),
                "details": {"less_stable": [{"module": t, "instability": instability[t],
                                             "references": weights[(module, t)]} for t in worse]},
            }
            summary = (f"{title}: {len(worse)} of its {len(targets)} dependencies point to a module that changes "
                       f"more easily than {module} itself.")
            evidence = [(view.note, f"{module}->{worst}"), (notes[module], ""), (notes[worst], "")]
            drafts.append(Draft("unstable_dependency", module, (-share, own - instability[worst], module), summary,
                                payload, evidence))
        return drafts

    @staticmethod
    def _oversized(view: GraphView, metrics: Metrics, thresholds: dict[str, Any]) -> list[Draft]:
        loc = metrics.values("module.loc")
        if not loc:
            return []
        cut = quantile(loc.values(), thresholds["oversized_percentile"])
        middle = median(loc.values())
        file_loc = metrics.rows("file.loc")
        module = view.module_of()
        total = sum(loc.values())
        drafts = []
        for name in sorted(loc):
            size = loc[name]
            if not (size and size >= cut and size >= thresholds["oversized_median_factor"] * middle):
                continue
            largest = sorted((p for p in file_loc if module.get(p) == name), key=lambda p: (-file_loc[p], p))[:3]
            ratio = round(size / middle, 1) if middle else None
            title = f"Module {name} is oversized: {size} lines of code" + (
                f", {ratio:g} times the median module" if ratio else "")
            payload = {
                "category": "architecture", "title": title,
                "measures": {"loc": size, "median_loc": middle, "ratio": ratio, "loc_cut": cut,
                             "share_of_repo": round(size / total, 4),
                             "percentile": thresholds["oversized_percentile"]},
                "locations": [location(p, 1, min(HEAD_LINES, file_loc[p]), f"largest file of {name}: {file_loc[p]} lines of code")
                              for p in largest if file_loc[p]],
                "modules": [name], "files": largest,
            }
            evidence = [(metrics.module["module.loc"][name], "")]
            if largest:
                evidence.append((metrics.tables["file.loc"], largest[0]))
            drafts.append(Draft("oversized_component", name, (-size, name),
                                f"{title}; it holds {size / total * 100:.0f}% of the production code.", payload,
                                evidence))
        return drafts
