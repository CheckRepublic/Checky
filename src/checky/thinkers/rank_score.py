"""rank.score: the order of the findings of one snapshot. No model takes part.

score = severity x reach x activity x confidence. Every number comes from config/ranking.yaml
(merged with the ``ranking`` part of the repo file).

- severity: per detector, ``default_severity`` for a detector the file does not name.
- reach and activity depend on what the finding is about, which is the type of its first subject:
  a file finding takes the highest percentile of ``file.reach`` and of ``file.churn_12m`` over its
  files. A module finding takes the highest percentile of ``module.fan_in`` and of
  ``module.churn_12m`` over its modules, because nearly every module holds one file that many
  others reach, so the file table would not tell modules apart. ``basis`` in the payload names
  the tables used. Both factors have the floor ``min_factor``.
- confidence: the share of the edges involved that the resolver found through an import and not
  through a heuristic. It is read from ``measures.file_edges`` and
  ``measures.heuristic_file_edges`` when the detector gives them, otherwise from the file edges
  behind the ``graph_selectors`` ("moduleA->moduleB" or "fileA->fileB"). A finding without edges
  has confidence 1.
- A factor that cannot be computed gets ``missing_value`` and is named in ``missing``.

Order: score, then the fields of ``tie_break``. A finding that only says a source is missing
(``analysis_status`` not_analysed) has score 0 and comes last.

``new_since`` marks a finding whose key did not exist at the earlier snapshot of the comparison
that ends here (a key pair with drift items). It does not change the score. See docs/adr/0044.
"""

from __future__ import annotations

from typing import Any

from checky.board.model import Frame, Note
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers._graphs import GraphView
from checky.thinkers._stats import Metrics, percentile_ranks

BASIS = {"file": ("file.reach", "file.churn_12m"), "module": ("module.fan_in", "module.churn_12m")}


def _graph(ctx: RunContext) -> Note | None:
    notes = ctx.board.notes("code.dependency_graph", frames=[ctx.frame.key])
    return notes[-1] if notes else None


def _earlier(ctx: RunContext) -> tuple[Frame, list[str]] | None:
    """The earlier snapshot of the comparison that ends here, with the finding keys it had."""
    starts = {n.payload.get("from_commit") for n in ctx.inputs("drift.item")
              if n.payload.get("to_commit") == ctx.frame.commit}
    for frame in ctx.frames:
        if frame.type == "pair" and frame.key_frame and frame.commit == ctx.frame.commit \
                and frame.commit_from in starts:
            before = ctx.board.notes("finding.candidate", frames=[f"snap:{frame.commit_from[:12]}"])
            if before:
                return frame, sorted({n.finding_key for n in before if n.finding_key})
    return None


class RankScore(Thinker):
    id = "rank.score"
    version = "1.0.0"
    type = "deterministic"
    level = 2
    stage = 2
    frame = "snapshot"
    consumes = needs("finding.candidate", "metric.value") + optional("drift.item")
    produces = ("finding.ranked",)

    def fingerprint(self, ctx: RunContext) -> Any:
        graph, earlier = _graph(ctx), _earlier(ctx)
        return {"ranking": ctx.settings["ranking"], "graph": graph.id if graph else None,
                "earlier": [earlier[0].label, earlier[1]] if earlier else None}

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
        known = set(earlier[1]) if earlier else set()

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
            refs = [s["ref"] for s in candidate.subject if s["type"] == about]
            refs = sorted(set(refs) | set(p.get("files" if about == "file" else "modules", []))) \
                if about in BASIS else []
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
                "of": len(scored), "commit": ctx.frame.commit,
                "basis": dict(zip(("reach", "activity"), BASIS[about], strict=True)) if about in BASIS else {},
            }
            if earlier and analysed and candidate.finding_key not in known:
                payload["new_since"] = earlier[0].label_from
                new += 1
            hint = f", {' and '.join(missing)} not known" if missing else ""
            summary = (f"Rank {rank} of {len(scored)} at {ctx.frame.label}: {p['title']} "
                       f"(score {score:.3f}{hint}).")
            ctx.emit(ctx.note("finding.ranked", summary, candidate.subject, payload), sources=[candidate])
        since = f", {new} new since {earlier[0].label_from}" if earlier else ""
        ctx.log(f"{ctx.frame.label}: {len(scored)} findings ranked{since}")
