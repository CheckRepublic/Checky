"""Compare changes with and without visible markers after a configured cutoff.

A snapshot of the pair without repo metrics gives a period without metric values: the log and a caveat
of the report name it. See docs/adr/0139.
"""

from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import groupby
from statistics import median

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers._hotspots import top_hotspot_paths

_REPO_METRICS = (
    "repo.cross_module_refs", "repo.cycle_count", "repo.files", "repo.loc", "repo.module_edges", "repo.modules",
)
_MONTH = timedelta(days=365.2425 / 12)
_REWORK = timedelta(days=14)


def _date(value: str) -> datetime:
    date = datetime.fromisoformat(value)
    return date.replace(tzinfo=UTC) if date.tzinfo is None else date.astimezone(UTC)


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _change_stats(changes):
    return {
        "median_files_per_change": median(c["files"] for c in changes) if changes else None,
        "share_multi_module": _ratio(sum(len(set(c["modules"])) > 1 for c in changes), len(changes)),
    }


def _reworked(changes: list[tuple[datetime, dict]], paths: dict[str, set[str]]) -> set[str]:
    """The first later touch of a file is enough to decide whether it was reworked."""
    reworked = set()
    next_touch: dict[str, datetime] = {}
    for date, same_time in groupby(reversed(changes), key=lambda item: item[0]):
        touched = set()
        for _, change in same_time:
            change_id = change["change_id"]
            files = paths[change_id]
            if any(path in next_touch and next_touch[path] - date <= _REWORK for path in files):
                reworked.add(change_id)
            touched.update(files)
        next_touch.update(dict.fromkeys(touched, date))
    return reworked


def _marked(change: dict, markers: set[str]) -> bool:
    number = change["pr_number"]
    return (change["change_id"] in markers or (number is not None and f"pr:{number}" in markers)
            or any(f"commit:{sha[:12]}" in markers for sha in change["commits"]))


# The detectors each thinker checks. A detector that finds nothing at both snapshots leaves no candidate
# that names it, so the candidates alone cannot say which detectors were checked (docs/adr/0221).
DETECTORS = {
    "detector.structure": ("cycle.file", "cycle.module", "hub", "oversized_component", "unstable_dependency"),
    "detector.change": ("hidden_coupling", "hotspot", "knowledge_island"),
    "detector.duplicates": ("duplicates",),
    "detector.rules": ("rule_violation",),
    "detector.untested": ("untested_hotspot",),
    "import.scan": ("scanner",),
}


def _detector_coverage(ctx: RunContext) -> dict[str, dict[str, bool]]:
    frames = (f"snap:{ctx.frame.commit_from[:12]}", f"snap:{ctx.frame.commit[:12]}")
    # a thinker that finished at one of the two snapshots checked each of its detectors there, also with no finding
    writers = {detector: thinker for thinker, detectors in DETECTORS.items() for detector in detectors
               if any(ctx.board.analysis_completed(thinker, frame) for frame in frames)}
    writers.update({n.payload["detector"]: n.thinker for n in ctx.inputs("finding.candidate") if n.frame in frames})
    # The scanner import only checks the newest snapshot.
    newest = ctx.snapshot_frames()[-1].key
    return {
        frame: {
            detector: (detector != "scanner" or frame == newest) and ctx.board.analysis_completed(writer, frame)
            for detector, writer in writers.items()
        }
        for frame in frames
    }


class CohortAi(Thinker):
    id = "cohort.ai"
    version = "1.4.0"
    level = 2
    stage = 5
    frame = "pair"
    consumes = needs("metric.value") + optional("change.ai_signal", "change", "finding.candidate")
    produces = ("cohort.report",)

    def fingerprint(self, ctx: RunContext):
        return (ctx.repo.cutoff, ctx.repo.history_since, ctx.settings["ranking"]["thresholds"]["hotspot_percentile"],
                [n.id for n in ctx.board.notes("git.commit")], _detector_coverage(ctx))

    def run(self, ctx: RunContext) -> None:
        window_start, cutoff, window_end = map(_date, (ctx.repo.history_since, ctx.repo.cutoff, ctx.frame.date))
        if not _date(ctx.frame.date_from) < cutoff <= window_end:
            ctx.log(f"{ctx.frame.label}: snapshots do not span the cutoff, no report")
            return

        before_frame = f"snap:{ctx.frame.commit_from[:12]}"
        after_frame = f"snap:{ctx.frame.commit[:12]}"
        metric_notes = {
            frame: {n.payload["metric"]: n for n in ctx.inputs("metric.value", frame=frame)
                    if n.payload["scope"] == "repo" and n.payload["metric"] in _REPO_METRICS}
            for frame in (before_frame, after_frame)
        }
        sources = [notes[name] for notes in metric_notes.values() for name in sorted(notes)]
        if not sources:
            ctx.log(f"{ctx.frame.label}: neither snapshot has repo metrics, no report")
            return
        # a snapshot without repo metrics: its period keeps the counts of the changes and states no metric
        without = [label for label, frame in ((ctx.frame.label_from, before_frame), (ctx.frame.label_to, after_frame))
                   if not metric_notes[frame]]
        for label in without:
            ctx.log(f"{ctx.frame.label}: the snapshot {label} has no repo metrics, its period states none")

        changes = {n.payload["change_id"]: n.payload for n in ctx.inputs("change") if n.payload["merged_at"]}
        dated = sorted(((_date(c["merged_at"]), c) for c in changes.values()),
                       key=lambda item: (item[0], item[1]["change_id"]))
        before = [c for date, c in dated if window_start <= date < cutoff]
        after = [(date, c) for date, c in dated if max(window_start, cutoff) <= date <= window_end]
        coverage = _detector_coverage(ctx)
        periods = {
            "before": self._period(ctx, before, cutoff - window_start,
                                   before_frame, metric_notes[before_frame], coverage[before_frame]),
            "after": self._period(ctx, [c for _, c in after], window_end - max(cutoff, window_start),
                                  after_frame, metric_notes[after_frame], coverage[after_frame]),
        }
        cohorts = self._cohorts(ctx, after, after_frame, window_end)
        marked, unmarked = (cohorts[key]["n"] for key in ("marked", "unmarked"))
        caveats = [
            "Visible AI markers give a lower bound on use.",
            "A change without a visible marker can still involve an AI tool.",
            f"Group sizes are {marked} marked and {unmarked} unmarked.",
            "The full comparison is not adjusted for time. Hotspots are measured at the later snapshot.",
            "File-based shares use the paths recorded in commit notes.",
            "Rework shares include only changes with 14 days of follow-up by the later snapshot.",
            "Detector counts require a completed check. Finding notes can also say that a check was unavailable.",
        ]
        if marked < 30:
            caveats.append("The marked group has fewer than 30 changes, so its shares can vary widely.")
        caveats.extend(f"The snapshot {label} has no repo metrics, so its period states none." for label in without)
        ctx.emit(ctx.note(
            "cohort.report",
            f"After the cutoff, {marked} changes had a visible AI marker and {unmarked} had no visible marker.",
            [subject("repo", ctx.repo.name)],
            {"cutoff": ctx.repo.cutoff, "window_from": ctx.repo.history_since, "window_to": ctx.frame.date,
             "commit_from": ctx.frame.commit_from, "commit": ctx.frame.commit,
             "periods": periods, "cohorts": cohorts, "caveats": caveats},
        ), sources=sources)

    def _period(self, ctx, changes, duration, frame, notes: dict[str, Note], coverage: dict[str, bool]):
        metrics = {name: notes[name].payload["value"] if name in notes else None for name in _REPO_METRICS}
        files = metrics["repo.files"]
        candidates = ctx.inputs("finding.candidate", frame=frame)
        findings = Counter(n.payload["detector"] for n in candidates if n.payload["analysis_status"] == "analysed")
        unavailable = {n.payload["detector"] for n in candidates if n.payload["analysis_status"] == "not_analysed"}
        counts = {detector: findings[detector] if checked and detector not in unavailable else None
                  for detector, checked in coverage.items()}
        return {
            "changes": len(changes),
            "changes_per_month": _ratio(len(changes), duration / _MONTH) if duration > timedelta(0) else None,
            **_change_stats(changes),
            "metrics": metrics,
            "per_1000_files": {name: _ratio(value * 1000, files) if value is not None else None
                               for name, value in metrics.items()},
            "findings_by_detector": counts,
            "detectors_analysed": sorted(detector for detector, count in counts.items() if count is not None),
            "detectors_not_analysed": sorted(unavailable),
        }

    def _cohorts(self, ctx, after, frame, window_end):
        hotspot = next((n for n in ctx.inputs("metric.value", frame=frame)
                        if n.payload["metric"] == "file.hotspot" and n.payload["scope"] == "file_table"), None)
        hot_paths = set()
        if hotspot:
            hot_paths = top_hotspot_paths(ctx.attachment(hotspot)["rows"],
                                          ctx.settings["ranking"]["thresholds"]["hotspot_percentile"])
        commits = {n.payload["sha"]: {f["path"] for f in n.payload["files"]} for n in ctx.board.notes("git.commit")}
        paths = {c["change_id"]: {path for sha in c["commits"] for path in commits.get(sha, ())} for _, c in after}
        markers = {n.payload["change_ref"] for n in ctx.inputs("change.ai_signal")}
        reworked = _reworked(after, paths)
        groups = {"marked": [], "unmarked": []}
        for date, change in after:
            groups["marked" if _marked(change, markers) else "unmarked"].append((date, change))
        marked = groups["marked"]
        if marked:
            groups["unmarked_same_period"] = [(date, change) for date, change in groups["unmarked"]
                                              if marked[0][0] <= date <= marked[-1][0]]

        cohorts = {}
        for key, group in groups.items():
            changes = [change for _, change in group]
            eligible = [change for date, change in group if date <= window_end - _REWORK]
            cohorts[key] = {
                "n": len(group),
                "share": _ratio(len(group), len(after)),
                "first_change": group[0][0].isoformat().replace("+00:00", "Z") if group else None,
                "last_change": group[-1][0].isoformat().replace("+00:00", "Z") if group else None,
                **_change_stats(changes),
                "share_hotspot": _ratio(sum(bool(paths[c["change_id"]] & hot_paths) for c in changes), len(group))
                if hotspot else None,
                "rework_share": _ratio(sum(c["change_id"] in reworked for c in eligible), len(eligible)),
                "rework_eligible": len(eligible),
            }
        return cohorts
