"""detector.change: hotspots, hidden coupling and knowledge islands of one snapshot.

- hotspot: a production file whose hotspot value is at or above ``hotspot_percentile`` of the
  table (the same cut as detector.untested, see ``_hotspots``) and above 0. The title says what was
  measured: the commits of twelve months, the non-blank lines, the functions and the complexity of the
  most complex function. The summary adds the second factor of the hotspot value by its name, functions
  plus decision points (``measures.complexity``), and the two percentiles. The locations are its three
  most complex functions. A file the parser could only read with syntax errors is marked
  (``measures.syntax_errors``), because its functions and decision points are then an estimate.
  See docs/adr/0312. The commits include those at the earlier paths of a renamed file (history.churn,
  docs/adr/0274). When there are such commits in the twelve months, the summary says how many, because
  ``git log`` of the current path does not show them.
- hidden_coupling: two production files that changed together in at least the share
  ``cochange_min_share`` of the commits of the less often changed one, with no reference between
  them in either direction and in different folders. Both files must be in the dependency graph,
  otherwise "no reference" is not known. Tests are not in the co-change table, so a file and its
  test never pair up here.
- knowledge_island: a hotspot whose top author made at least the share
  ``knowledge_island_top_share`` of its commits in the window, and at least
  ``knowledge_island_min_commits`` commits. The file must have a year of observed history, at its
  current and its earlier paths (docs/adr/0274).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from posixpath import dirname
from typing import Any

from checky.board.model import Note
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers._findings import HEAD_LINES, Draft, location, short, write
from checky.thinkers._graphs import GraphView
from checky.thinkers._hotspots import size_measures, size_text, top_hotspot_paths
from checky.thinkers._stats import Metrics, count, percentile_ranks

THRESHOLDS = ("hotspot_percentile", "cochange_min_share", "knowledge_island_top_share",
              "knowledge_island_min_commits")


def _symbols(ctx: RunContext) -> Note | None:
    notes = ctx.board.notes("code.symbols", frames=[ctx.frame.key])
    return notes[-1] if notes else None


def _pair_names(a: str, b: str) -> tuple[str, str]:
    """Short names of two files. With the same file name the folder is shown too."""
    if short(a) != short(b):
        return short(a), short(b)
    return f"{short(dirname(a))}/{short(a)}", f"{short(dirname(b))}/{short(b)}"


class DetectorChange(Thinker):
    id = "detector.change"
    version = "1.6.0"  # 1.6: a hotspot names lines, functions and the most complex function (docs/adr/0312). 1.5: commits at an earlier path are named, and an island follows a rename
    type = "deterministic"
    level = 2
    stage = 2
    frame = "snapshot"
    consumes = needs("history.churn", "history.cochange", "history.ownership", "code.dependency_graph",
                     "metric.value")
    produces = ("finding.candidate",)

    def fingerprint(self, ctx: RunContext) -> Any:
        thresholds = ctx.settings["ranking"]["thresholds"]
        symbols = _symbols(ctx)
        return {"thresholds": {key: thresholds[key] for key in THRESHOLDS},
                "cap": ctx.repo.limit("max_candidates_per_detector", 40), "symbols": symbols.id if symbols else None}

    def run(self, ctx: RunContext) -> None:
        churn, cochange, ownership = (ctx.one(k) for k in ("history.churn", "history.cochange", "history.ownership"))
        graph = ctx.one("code.dependency_graph")
        if churn is None or cochange is None or ownership is None or graph is None:
            return
        thresholds = ctx.settings["ranking"]["thresholds"]
        metrics = Metrics(ctx, ctx.inputs("metric.value", frame=ctx.frame.key))
        symbols = _symbols(ctx)
        functions = ctx.attachment(symbols)["files"] if symbols else {}
        broken = set(symbols.payload.get("syntax_error_files", [])) if symbols else set()

        def module_of(path: str) -> list[str]:
            module = ctx.repo.module_of(path)[0]
            return [module] if module else []

        def places(path: str, count: int) -> list[dict[str, Any]]:
            """The most complex functions of a file, or its first lines when it has none."""
            info = functions.get(path, {})
            found = sorted(info.get("functions", []), key=lambda f: (-f["complexity"], f["start"], f["end"]))
            if found:
                return [location(path, f["start"], f["end"], f"function {f['name']}, complexity {f['complexity']}")
                        for f in found[:count]]
            return [location(path, 1, min(HEAD_LINES, info["loc"]), "start of the file")] if info.get("loc") else []

        drafts: list[Draft] = []
        history = ctx.attachment(churn)["files"]
        hotspot = metrics.rows("file.hotspot")
        commits, complexity = metrics.rows("file.churn_12m"), metrics.rows("file.complexity")
        hot = sorted(p for p in top_hotspot_paths(hotspot, thresholds["hotspot_percentile"]) if hotspot[p] > 0)
        if hot:
            churn_rank, complexity_rank = percentile_ranks(commits), percentile_ranks(complexity)
        for path in hot:
            # ``complexity`` keeps its name as a key, because other code reads it. The texts call it what it
            # counts, functions plus decision points, and the title shows the size a developer can check
            size = size_measures(functions.get(path, {}))
            title = f"Hotspot {short(path)}: {count(commits[path], 'commit')} in twelve months"
            if size:
                title += f", {size_text(size)}"
            payload = {
                "category": "change_risk", "title": title,
                "measures": {"commits_12m": commits[path], **size, "complexity": complexity[path],
                             "churn_percentile": churn_rank[path], "complexity_percentile": complexity_rank[path],
                             "hotspot": hotspot[path]},
                "locations": places(path, 3), "modules": module_of(path), "files": [path],
            }
            churn_percentile = min(999, int(churn_rank[path] * 1000)) / 10
            complexity_percentile = min(999, int(complexity_rank[path] * 1000)) / 10
            summary = (f"{title}, with churn at percentile {churn_percentile:.1f} and functions plus decision points "
                       f"({complexity[path]}) at percentile {complexity_percentile:.1f} among production files")
            earlier = history.get(path, {}).get("commits_12m_earlier")
            if earlier:  # git log of the current path alone shows fewer commits
                payload["measures"]["commits_12m_earlier"] = earlier
                summary += f"; {earlier} of the commits were made at an earlier path of the file (renames are followed)"
            if path in broken:  # the parser recovered from an error: functions and decision points can be off
                payload["measures"]["syntax_errors"] = True
                summary += ("; the parser reported syntax errors in this file, so its functions and decision "
                            "points are an estimate")
            summary += "."
            evidence = [(metrics.tables[m], path) for m in ("file.hotspot", "file.churn_12m", "file.complexity")]
            evidence.append((churn, path))
            if symbols:
                evidence.append((symbols, path))
            drafts.append(Draft("hotspot", path, (-hotspot[path], path), summary, payload, evidence, about="file"))

        view = GraphView(graph, ctx.attachment(graph), ctx.repo.role_of)
        known = {view.files[i] for i in view.production}
        linked = {(s, d) for s, d, _line, _flag in view.named_edges()}
        max_files = cochange.payload.get("max_files", ctx.repo.limit("cochange_max_files", 50))
        for a, b, shared, share in ctx.attachment(cochange)["pairs"]:
            if (share < thresholds["cochange_min_share"] or a not in known or b not in known
                    or (a, b) in linked or (b, a) in linked or dirname(a) == dirname(b)):
                continue
            name_a, name_b = _pair_names(a, b)
            title = (f"Hidden coupling: {name_a} and {name_b} changed together in {shared} commits "
                     f"without a reference between them")
            payload = {
                "category": "change_risk", "title": title,
                "measures": {"shared_commits": shared, "share": share, "max_files_per_commit": max_files},
                "locations": [location(a, 1, 1, f"changes together with {name_b}"),
                              location(b, 1, 1, f"changes together with {name_a}")],
                "modules": sorted({*module_of(a), *module_of(b)}), "files": [a, b],
            }
            summary = (f"{title}; that is {share * 100:.0f}% of the commits of the file that changed less often, "
                       f"counting only commits with at most {max_files} files.")
            drafts.append(Draft("hidden_coupling", f"{a}|{b}", (-(shared * share), a, b), summary, payload,
                                [(cochange, f"{a}|{b}"), (graph, "")], about="file"))

        owners = ctx.attachment(ownership)["files"]
        until = ownership.payload["window_to"]
        year_ago = (datetime.fromisoformat(until) - timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
        for path in hot:
            owner = owners.get(path)
            if (not owner or not owner.get("first_change") or owner["first_change"] > year_ago
                    or owner["top_share"] < thresholds["knowledge_island_top_share"]
                    or owner["top_commits"] < thresholds["knowledge_island_min_commits"]):
                continue
            author = owner["top_author"]
            title = (f"Knowledge island {short(path)}: {author} made {owner['top_commits']} of its "
                     f"{owner['commits']} commits")
            payload = {
                "category": "change_risk", "title": title,
                "measures": {"top_author": author, "top_share": owner["top_share"],
                             "top_commits": owner["top_commits"], "commits": owner["commits"],
                             "authors": owner["authors"], "hotspot": hotspot[path]},
                "locations": places(path, 1), "modules": module_of(path), "files": [path],
            }
            since = owner["first_change"][:10]
            renames = ("(renames are followed)" if ownership.payload.get("follows_renames")
                       else "at this path (renames are not followed)")
            summary = f"{title} from {since} through {until[:10]} {renames}, and the file is a hotspot."
            evidence = [(ownership, path), (metrics.tables["file.hotspot"], path)]
            if symbols:
                evidence.append((symbols, path))
            drafts.append(Draft("knowledge_island", path, (-(hotspot[path] * owner["top_share"]), path), summary,
                                payload, evidence, about="file", person=author))

        written = write(ctx, drafts, [])
        ctx.log(f"{ctx.frame.label}: " + (", ".join(f"{n} {d}" for d, n in written.items()) or "no findings"))
