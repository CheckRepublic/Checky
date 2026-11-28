"""drift.changepoint: the steps between neighbouring snapshots in which the module graph changed most.

A step is a completed comparison of two neighbouring snapshots with dependency graphs. Only
drift items about the module graph count: edges, cycles, the set of modules and the repo metrics of the graph. Growth of the
code, hotspots and endpoints are not a restructuring.

The score of a step is the sum of the magnitudes of these items, per quarter: the sum times 90
divided by the days of the step. A step shorter than a quarter is not scaled up, so two commits
next to each other cannot look like a quarter of restructuring. Only items at or above
``drift_light_min_magnitude`` count, because a light step holds no smaller ones and every step is
measured the same way.

A step is a changepoint when its score is at least ``changepoint_min_factor`` times the median
score of all steps and it is among the ``changepoint_top`` highest. With fewer than
``changepoint_min_steps`` steps there is no median worth the name: then the key pair with the
highest score is the one changepoint, when it has such items. See docs/adr/0063.

A snapshot that is counted back from the head commit ("prev", "d30", a day) is no end of a step, and its
comparison with the head is no changepoint: it moves with every new head. See docs/adr/0251.
"""

from __future__ import annotations

from datetime import datetime
from statistics import median
from typing import Any

from checky.board.model import Frame, Note, subject
from checky.runner.manifest import RunContext, Thinker, optional

QUARTER_DAYS = 90
MAX_ITEMS = 30
MAX_MODULES = 5
GRAPH_TYPES = ("new_usage", "edge_removed", "edge_weight", "edge_targets",
               "cycle_added", "cycle_removed", "cycle_merged", "cycle_split")
GRAPH_METRICS = ("repo.modules", "repo.module_edges", "repo.cross_module_refs", "repo.cycle_count")


def about_the_graph(item: Note) -> bool:
    p = item.payload
    return p["type"] in GRAPH_TYPES or (p["type"] == "metric_delta" and p["measures"].get("metric") in GRAPH_METRICS)


def days_between(start: str, end: str) -> float:
    def parse(value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))

    return (parse(end) - parse(start)).total_seconds() / 86400


def step_score(items: list[Note], days: float) -> float:
    total = sum(float(n.payload.get("magnitude", 0.0)) for n in items)
    return round(total * QUARTER_DAYS / max(days, QUARTER_DAYS), 6)


def pick(scores: dict[str, float], factor: float, top: int) -> list[str]:
    """Keys of the steps that are changepoints, highest score first."""
    middle = median(scores.values())
    order = sorted(scores, key=lambda key: (-scores[key], key))
    return [key for key in order[:top] if scores[key] > 0 and scores[key] >= factor * middle]


class DriftChangepoint(Thinker):
    id = "drift.changepoint"
    version = "1.2.1"
    type = "deterministic"
    level = 2
    stage = 3
    frame = "repo"
    consumes = optional("drift.item", "code.dependency_graph")
    produces = ("drift.changepoint",)

    @staticmethod
    def _completed_pairs(ctx: RunContext) -> list[str]:
        return [f.key for f in ctx.frames if f.type == "pair" and ctx.board.analysis_completed("drift.diff", f.key)]

    def fingerprint(self, ctx: RunContext) -> Any:
        thresholds = ctx.settings["ranking"]["thresholds"]
        return {"frames": [f.to_json() for f in ctx.frames if f.type != "repo"],
                "completed_pairs": self._completed_pairs(ctx),
                "thresholds": {k: v for k, v in sorted(thresholds.items())
                               if k.startswith(("changepoint_", "drift_light"))}}

    def run(self, ctx: RunContext) -> None:
        t = ctx.settings["ranking"]["thresholds"]
        by_frame: dict[str, list[Note]] = {}
        for item in ctx.inputs("drift.item"):
            if about_the_graph(item) and float(item.payload.get("magnitude", 0.0)) >= t["drift_light_min_magnitude"]:
                by_frame.setdefault(item.frame, []).append(item)
        graphs = {note.frame for note in ctx.inputs("code.dependency_graph")}
        completed = set(self._completed_pairs(ctx))
        pairs = {f.key: f for f in ctx.frames if f.key in completed
                 and f"snap:{f.commit_from[:12]}" in graphs and f"snap:{f.commit[:12]}" in graphs}
        # a relative snapshot is no step, as in resolve_frames: it would split a step in two (docs/adr/0251)
        snaps = [f for f in ctx.snapshot_frames() if not f.relative]
        steps = [key for a, b in zip(snaps, snaps[1:], strict=False)
                 if (key := f"pair:{a.commit[:12]}..{b.commit[:12]}") in pairs]

        def score(key: str) -> float:
            return step_score(by_frame.get(key, []), days_between(pairs[key].date_from, pairs[key].date))

        if len(steps) >= t["changepoint_min_steps"]:
            scores = {key: score(key) for key in steps}
            middle = median(scores.values())
            chosen = pick(scores, t["changepoint_min_factor"], t["changepoint_top"])
        else:
            # the comparison with "prev" or "d30" is of another day after the next head: it is no changepoint
            moving = {f.label for f in ctx.snapshot_frames() if f.relative}
            scores = {key: score(key) for key, frame in pairs.items()
                      if frame.key_frame and frame.label_from not in moving and by_frame.get(key)}
            middle = None
            chosen = sorted(scores, key=lambda key: (-scores[key], key))[:1]
        for key in chosen:
            self._emit(ctx, pairs[key], by_frame[key], scores[key], middle, len(scores))
        ctx.log(f"{len(steps)} steps, {len(chosen)} changepoints"
                + (f", median score {middle:.4f}" if middle is not None else ""))

    @staticmethod
    def _emit(ctx: RunContext, frame: Frame, items: list[Note], score: float, middle: float | None, steps: int) -> None:
        items = sorted(items, key=lambda n: (-float(n.payload.get("magnitude", 0.0)), n.id))
        weight: dict[str, float] = {}
        for item in items:
            for module in item.payload.get("modules", []):
                weight[module] = weight.get(module, 0.0) + float(item.payload.get("magnitude", 0.0))
        modules = sorted(weight, key=lambda m: (-weight[m], m))[:MAX_MODULES]
        largest = items[:MAX_ITEMS]
        where = f", most in {', '.join(modules)}" if modules else ""
        count = f"{len(items)} difference{'s' if len(items) != 1 else ''} in the module graph"
        title = f"Large restructuring between {frame.label_from} and {frame.label_to}: {count}{where}"
        span = f"Between {frame.label_from} ({frame.date_from[:10]}) and {frame.label_to} ({frame.date[:10]})"
        if middle is not None:
            summary = (f"{span} the module graph changed more than in other periods: score {score:.3f} per quarter "
                       f"against a median of {middle:.3f} over {steps} steps, {count}{where}.")
        else:
            summary = (f"{span} the module graph changed with a score of {score:.3f} per quarter; there are too few "
                       f"snapshots to compare periods, {count}{where}.")
        payload = {"window_from": frame.date_from, "window_to": frame.date, "from_commit": frame.commit_from,
                   "to_commit": frame.commit, "score": score, "modules": modules, "items": [n.id for n in largest],
                   "title": title, "label_from": frame.label_from, "label_to": frame.label_to, "item_count": len(items),
                   "median_score": middle, "steps": steps}
        ctx.emit(ctx.note("drift.changepoint", summary,
                          [subject("repo", ctx.repo.name), *(subject("module", m) for m in modules)], payload,
                          valid_from=frame.date),
                 sources=largest)
