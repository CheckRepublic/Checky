"""rank.score: the order of the findings of one snapshot. No model takes part.

score = severity x reach x activity x confidence. Every number comes from config/ranking.yaml
(merged with the ``ranking`` part of the repo file).

- severity: per detector, ``default_severity`` for a detector the file does not name.
- reach and activity depend on what the finding is about, which is the type of its first subject:
  a file finding takes the highest percentile of ``file.reach`` and of ``file.churn_12m`` over its
  files. A module finding takes the highest percentile of ``module.fan_in`` and of
  ``module.churn_12m`` over its modules, because nearly every module holds one file that many
  others reach, so the file table would not tell modules apart. ``basis`` in the payload names
  the tables used. A rule violation uses its modules. Both factors have the floor ``min_factor``.
- confidence: the share of the edges involved that the resolver found through an import and not
  through a heuristic. It is read from ``measures.file_edges`` and
  ``measures.heuristic_file_edges`` when the detector gives them, otherwise from the file edges
  behind the ``graph_selectors`` ("moduleA->moduleB" or "fileA->fileB"). A finding without edges
  has confidence 1.
- A factor that cannot be computed gets ``missing_value`` and is named in ``missing``.

Order: score, then the fields of ``tie_break``. A finding that only says a source is missing
(``analysis_status`` not_analysed) has score 0 and comes last.

``new_since`` marks a finding whose key did not exist at the earlier snapshot of the comparison
that ends here (a key pair with drift items), when the earlier detector had coverage.
It does not change the score. See docs/adr/0044.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from checky.board.model import Frame, Note
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers._graphs import GraphView
from checky.thinkers._stats import Metrics, percentile_ranks

BASIS = {"file": ("file.reach", "file.churn_12m"), "module": ("module.fan_in", "module.churn_12m")}
# These writers check every key snapshot whenever their run completes.
SNAPSHOT_DETECTORS = {"detector.change", "detector.duplicates", "detector.structure"}


def _graph(ctx: RunContext) -> Note | None:
    notes = ctx.board.notes("code.dependency_graph", frames=[ctx.frame.key])
    return notes[-1] if notes else None


def _coverage_group(note: Note) -> tuple[str, str, str]:
    # Rule violations are capped per rule. The other detectors are capped per finding type.
    rule = note.subject[0]["ref"] if note.subject[0]["type"] == "rule" else ""
    return note.thinker, note.payload["detector"], rule


def _earlier(ctx: RunContext) -> tuple[Frame, set[str], set[tuple[str, str, str]]] | None:
    """The earlier key snapshot, with its finding keys and comparable groups."""
    starts = {n.payload.get("from_commit") for n in ctx.inputs("drift.item")
              if n.payload.get("to_commit") == ctx.frame.commit}
    for frame in ctx.frames:
        if frame.type != "pair" or not frame.key_frame or frame.commit != ctx.frame.commit \
                or frame.commit_from not in starts:
            continue
        source = f"snap:{frame.commit_from[:12]}"
        before = ctx.board.notes("finding.candidate", frames=[source])
        seen = Counter(_coverage_group(n) for n in before)
        unavailable = {_coverage_group(n) for n in before if n.payload.get("analysis_status") == "not_analysed"}
        here = {_coverage_group(n) for n in ctx.inputs("finding.candidate", frame=ctx.frame.key)}
        completed = {writer for writer in {g[0] for g in here} if ctx.board.analysis_completed(writer, source)}
        cap = ctx.repo.limit("max_candidates_per_detector", 40)
        comparable = {group for group in here - unavailable if group[0] in completed and seen[group] < cap
                      and (seen[group] or group[0] in SNAPSHOT_DETECTORS)}
        return frame, {n.finding_key for n in before if n.finding_key}, comparable
    return None


class RankScore(Thinker):
    id = "rank.score"
    version = "1.1.0"
    type = "deterministic"
    level = 2
    stage = 2
    frame = "snapshot"
    consumes = needs("finding.candidate", "metric.value") + optional("drift.item")
    produces = ("finding.ranked",)

    def fingerprint(self, ctx: RunContext) -> Any:
        graph, earlier = _graph(ctx), _earlier(ctx)
        return {"ranking": ctx.settings["ranking"], "graph": graph.id if graph else None,
                "earlier": [earlier[0].label, sorted(earlier[1]), sorted(earlier[2])] if earlier else None}

    def run(self, ctx: RunContext) -> None:
        ranking = ctx.settings["ranking"]
        missing_value, floor = ranking["missing_value"], ranking["min_factor"]
        candidates = ctx.inputs("finding.candidate", frame=ctx.frame.key)
        metrics = Metrics(ctx, ctx.inputs("metric.value", frame=ctx.frame.key))
        ranks = {"file.reach": percentile_ranks(metrics.rows("file.reach")),
                 "file.churn_12m": percentile_ranks(metrics.rows("file.churn_12m")),
                 "module.fan_in": percentile_ranks(metrics.values("module.fan_in")),
                 "module.churn_12m": percentile_ranks(metrics.values("module.churn_12m"))}
        graph = _graph(ctx)
        view = GraphView(graph, ctx.attachment(graph), ctx.repo.role_of) if graph else None
        file_flags = {(s, d): flag for s, d, _line, flag in view.named_edges()} if view else {}
        earlier = _earlier(ctx)

        def confidence(payload: dict[str, Any]) -> float | None:
            measures = payload.get("measures", {})
            edges, heuristic = measures.get("file_edges"), measures.get("heuristic_file_edges")
            if isinstance(edges, int) and isinstance(heuristic, int) and edges > 0:
                return 1 - heuristic / edges
            selectors = payload.get("graph_selectors", [])
            if not selectors:
                return 1.0
            if view is None:
                return None
            edges = heuristic = 0
            for selector in selectors:
                src, _, dst = selector.partition("->")
                if (src, dst) in file_flags:
                    edges += 1
                    heuristic += file_flags[(src, dst)]
                for edge in view.between().get((src, dst), []):
                    edges += 1
                    heuristic += edge[3]
            return 1 - heuristic / edges if edges else 1.0

        scored = []
        for candidate in candidates:
            p = candidate.payload
            about = candidate.subject[0]["type"]
            if about == "rule":
                about = "module"
            refs = {s["ref"] for s in candidate.subject if s["type"] == about}
            if about == "file":
                refs.update(p.get("members", p.get("files", [])))
            elif about == "module":
                refs.update(p.get("modules", []))
            factors: dict[str, float | None] = {
                "severity": ranking["severity"].get(p["detector"], ranking["default_severity"])}
            for name, table in zip(("reach", "activity"), BASIS.get(about, (None, None)), strict=True):
                found = [ranks[table][ref] for ref in refs if ref in ranks[table]] if table else []
                factors[name] = max(floor, max(found)) if found else None
            factors["confidence"] = confidence(p)
            missing = sorted(name for name, value in factors.items() if value is None)
            final = {name: round(missing_value if value is None else value, 4) for name, value in factors.items()}
            analysed = p.get("analysis_status", "analysed") != "not_analysed"
            score = round(final["severity"] * final["reach"] * final["activity"] * final["confidence"], 6)
            scored.append((candidate, final, missing, score if analysed else 0.0, analysed, about))

        def order(item: tuple[Any, ...]) -> tuple[Any, ...]:
            candidate, final, _missing, score, analysed, _about = item
            ties = [-final[name] if name in final else getattr(candidate, name) or ""
                    for name in ranking["tie_break"]]
            return (not analysed, -score, *ties, candidate.id)

        scored.sort(key=order)
        new = 0
        for rank, (candidate, final, missing, score, analysed, about) in enumerate(scored, start=1):
            p = candidate.payload
            payload = {
                "finding": candidate.id, "finding_key": candidate.finding_key, "detector": p["detector"],
                "title": p["title"], "rank": rank, "score": score, "factors": final, "missing": missing,
                "category": p["category"], "analysis_status": "analysed" if analysed else "not_analysed",
                "commit": ctx.frame.commit,
                "basis": dict(zip(("reach", "activity"), BASIS[about], strict=True)) if about in BASIS else {},
            }
            if earlier and analysed and candidate.finding_key not in earlier[1] \
                    and _coverage_group(candidate) in earlier[2]:
                payload["new_since"] = earlier[0].label_from
                new += 1
            hint = f", {' and '.join(missing)} not known" if missing else ""
            summary = (f"Rank {rank} at {ctx.frame.label}: {p['title']} "
                       f"(score {score:.3f}{hint}).")
            ctx.emit(ctx.note("finding.ranked", summary, candidate.subject, payload), sources=[candidate])
        since = f", {new} new since {earlier[0].label_from}" if earlier else ""
        ctx.log(f"{ctx.frame.label}: {len(scored)} findings ranked{since}")
