"""verdict.balance: is the project better than before the cutoff? A ledger of a few measures, counted.

The pair is the key pair that spans the cutoff and ends at the newest snapshot. When several do, the one
whose earlier snapshot is the latest before the cutoff. Every other pair gets no note: the fingerprint is
``False`` there, as in news_facts.py.

Each row has a fixed good direction (lower is better) and compares the earlier snapshot with the newest.
Counts are divided by the lines of code of the same snapshot, so a codebase that doubled with the same
number of problems reads better, not the same. Rule violations come from rule.check, never from findings:
the findings of a detector are capped (docs/adr/0155). Hotspots without a test and duplicates exist only as
findings, so a count at the cap is a lower bound, and a row stands only when that bound is on the worse side.
A part one snapshot lacks is a row "not_measured" with a reason, and the log names it (docs/adr/0139). So is
the median files per change when a period has fewer than ``verdict.min_changes`` merged changes.
Every count, status and the headline are deterministic: the headline is a count of rows. The verdicts a worse
row carries are not: classify.drift wrote them with the decision model. A verdict "intended" says that the
model read in a change (or its pull request) that the difference was wanted. ``worse_with_decision`` counts
the worse rows with at least one such verdict. See docs/adr/0270.
"""

from __future__ import annotations

from datetime import UTC, datetime
from statistics import median
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional

DECIMALS = 6  # the value is rounded to this, then compared: the page shows what was compared
MAX_VERDICTS = 5
# DERIVED_EXPORT_LIMIT of export.py: above it the export drops the links to sources of kinds it does not export
SOURCE_LIMIT = 50
# id, label, basis, the thinker whose finished run makes the count valid, the detector behind the row
ROWS = (
    ("rule_violations", "Rule violations", "per_kloc", "detector.rules", "rule_violation"),
    ("untested_hotspots", "Hotspots without a test", "per_kloc", "detector.untested", "untested_hotspot"),
    ("duplicated_lines", "Duplicated lines", "per_kloc", "detector.duplicates", "duplicates"),
    ("modules_in_cycle", "Modules inside a cycle", "share", None, "cycle.module"),
    ("files_per_change", "Files touched per change, median", "raw", None, None),
)
# the drift items that explain a worse row; the other measures have no drift item of their own
DRIFT_TYPES = {
    "modules_in_cycle": ("cycle_added", "cycle_merged"),
    "untested_hotspots": ("hotspot_emerging",),
}
DRIFT_METRICS = {"modules_in_cycle": ("repo.cycle_count",)}
_ORDER = {row[0]: index for index, row in enumerate(ROWS)}


def _date(value: str) -> datetime:
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return date.replace(tzinfo=UTC) if date.tzinfo is None else date.astimezone(UTC)


def _number(value: Any) -> int | float:
    return int(value) if float(value).is_integer() else value


def _alternate(*lists: list[Note]) -> list[Note]:
    """One of each list in turn, so a trace that is cut still names both snapshots or both periods."""
    longest = max(map(len, lists), default=0)
    return [notes[index] for index in range(longest) for notes in lists if index < len(notes)]


def balance_pair(ctx: RunContext) -> str | None:
    """Key of the one pair this thinker writes for, or None."""
    cutoff = _date(ctx.repo.cutoff)
    newest = ctx.snapshot_frames()[-1].commit
    spanning = [f for f in ctx.frames if f.type == "pair" and f.key_frame and f.commit == newest
                and _date(f.date_from) < cutoff <= _date(f.date)]
    if not spanning:
        return None
    return max(spanning, key=lambda f: (_date(f.date_from), f.key)).key


def status(before: float, after: float, band: float) -> str:
    """Lower is better. Zero stays zero: same. From zero to anything: worse."""
    if before == after == 0:
        return "same"
    if before == 0:
        return "worse"
    # rounded, so a change of exactly the band (1 to 1.02) is inside it despite the float error
    if round(abs(after - before) / before, 9) <= band:
        return "same"
    return "better" if after < before else "worse"


def headline(counts: dict[str, int]) -> str:
    better, worse = counts["better"], counts["worse"]
    if better and worse:
        return "mixed"
    if better:
        return "better"
    if worse:
        return "worse"
    return "unchanged" if counts["same"] else "not_measured"


def summary(counts: dict[str, int], label_from: str, label_to: str) -> str:
    """"Better on 2 counts, worse on 1, unchanged on 1 between t0 and head." """
    said = [f"{word} on {counts[key]}" for key, word in (("better", "better"), ("worse", "worse"), ("same", "unchanged"))
            if counts[key]]
    span = f"between {label_from} and {label_to}"
    if not said:
        return f"No measure could be compared {span}."
    first = next(counts[key] for key in ("better", "worse", "same") if counts[key])
    text = f"{said[0]} count{'' if first == 1 else 's'}{''.join(', ' + part for part in said[1:])} {span}."
    return text[0].upper() + text[1:]


class VerdictBalance(Thinker):
    id = "verdict.balance"
    version = "1.0.0"
    type = "deterministic"
    level = 3
    stage = 5
    frame = "pair"
    consumes = needs("metric.value") + optional("rule", "rule.check", "finding.candidate", "change", "drift.item",
                                                "drift.verdict")
    produces = ("verdict.balance",)

    def fingerprint(self, ctx: RunContext) -> Any:
        if balance_pair(ctx) != ctx.frame.key:
            return False
        frames = self._frames(ctx)
        # whether a detector finished is not a note, and the cap a finding was written under is no input either
        settings = ctx.settings["ranking"]["verdict"]
        return {"cutoff": ctx.repo.cutoff, "history_since": ctx.repo.history_since,
                "band": settings["same_band"], "min_changes": settings["min_changes"],
                "caps": ctx.finding_caps(list(frames)),
                "completed": {writer: [ctx.board.analysis_completed(writer, f) for f in frames]
                              for _id, _label, _basis, writer, _detector in ROWS if writer}}

    @staticmethod
    def _frames(ctx: RunContext) -> tuple[str, str]:
        return f"snap:{ctx.frame.commit_from[:12]}", f"snap:{ctx.frame.commit[:12]}"

    def run(self, ctx: RunContext) -> None:
        if balance_pair(ctx) != ctx.frame.key:
            ctx.log(f"{ctx.frame.label}: not the pair that spans the cutoff and ends at the newest snapshot")
            return
        _Ledger(ctx, self._frames(ctx)).write()


class _Ledger:
    def __init__(self, ctx: RunContext, frames: tuple[str, str]):
        self.ctx, self.frames = ctx, frames
        self.labels = {frames[0]: ctx.frame.label_from, frames[1]: ctx.frame.label_to}
        self.band = ctx.settings["ranking"]["verdict"]["same_band"]
        self.min_changes = ctx.settings["ranking"]["verdict"]["min_changes"]
        self.caps = ctx.finding_caps(list(frames))
        self.sources: list[Note] = []  # repo metrics: few, and every row reads them
        self.traces: dict[str, list[Note]] = {}  # row id -> the notes behind that row, the most telling first
        self.repo = {frame: {n.payload["metric"]: n for n in ctx.inputs("metric.value", frame=frame)
                             if n.payload["scope"] == "repo"} for frame in frames}
        self.loc = {frame: self._repo_metric(frame, "repo.loc") for frame in frames}

    def _repo_metric(self, frame: str, metric: str) -> float | None:
        note = self.repo[frame].get(metric)
        if note is None or note.payload["value"] is None:
            return None
        self.sources.append(note)
        return note.payload["value"]

    def write(self) -> None:
        ctx, frame = self.ctx, self.ctx.frame
        rows = [self._row(*spec) for spec in ROWS]
        counts = {key: sum(r["status"] == key for r in rows)
                  for key in ("better", "same", "worse", "not_comparable", "not_measured")}
        verdict = headline(counts)
        payload = {
            "from": {"label": frame.label_from, "commit": frame.commit_from, "date": frame.date_from[:10]},
            "to": {"label": frame.label_to, "commit": frame.commit, "date": frame.date[:10]},
            "cutoff": ctx.repo.cutoff,
            "loc": {"from": self._loc(self.frames[0]), "to": self._loc(self.frames[1])},
            "same_band": self.band,
            "verdict": verdict,
            "counts": counts,
            "worse_with_decision": sum(any(v["verdict"] == "intended" for v in r["verdicts"]) for r in rows),
            "rows": rows,
        }
        ctx.log(f"{frame.label}: {verdict}, " + ", ".join(f"{n} {key}" for key, n in counts.items()))
        sources = self._sources()
        ctx.emit(ctx.note("verdict.balance", summary(counts, frame.label_from, frame.label_to),
                          [subject("repo", ctx.repo.name)], payload), sources=sources)

    def _sources(self) -> list[Note]:
        """The repo metrics, then one note of each row in turn until the limit: every measured row keeps a trace,
        and a row with many notes (a rule check per rule and snapshot, a finding each) cannot crowd out the rest."""
        chosen = {n.id: n for n in self.sources}
        queues = [list(notes) for _row, notes in sorted(self.traces.items(), key=lambda item: _ORDER[item[0]])]
        while len(chosen) < SOURCE_LIMIT and any(queues):
            for queue in queues:
                if queue and len(chosen) < SOURCE_LIMIT:
                    note = queue.pop(0)
                    chosen.setdefault(note.id, note)
        return list(chosen.values())

    def _loc(self, frame: str) -> int | float | None:
        value = self.loc[frame]
        return _number(value) if value is not None else None

    # ---- one row ----

    def _row(self, row_id: str, label: str, basis: str, writer: str | None, detector: str | None) -> dict[str, Any]:
        row = {"id": row_id, "label": label, "basis": basis, "good": "lower",
               "from": {"count": None, "value": None, "at_least": False},
               "to": {"count": None, "value": None, "at_least": False},
               "status": "not_measured", "reason": "", "detector": detector, "verdicts": []}
        measured = getattr(self, f"_{row_id}")()
        if isinstance(measured, str):
            row["reason"] = measured
            self.ctx.log(f"{self.ctx.frame.label}: {row_id} not measured: {measured}")
            return row
        sides = []
        for key, (count, at_least), frame in zip(("from", "to"), measured, self.frames, strict=True):
            if basis == "per_kloc":
                loc = self.loc[frame]
                if not loc:
                    row["reason"] = f"The snapshot {self.labels[frame]} has no count of lines of code."
                    self.ctx.log(f"{self.ctx.frame.label}: {row_id} not measured: {row['reason']}")
                    return row
                value = count * 1000 / loc
            elif basis == "share":
                value = count[0] / count[1]
                count = count[0]
            else:
                value = count
            row[key] = {"count": _number(count), "value": _number(round(value, DECIMALS)), "at_least": at_least}
            sides.append(row[key])
        before, after = sides
        found = status(before["value"], after["value"], self.band)
        capped = [side for side in sides if side["at_least"]]
        worse_side = after if found == "worse" else before if found == "better" else None
        if capped and (len(capped) == 2 or worse_side is None or capped[0] is not worse_side):
            row["status"] = "not_comparable"
            which = " and ".join(self.labels[f] for f, side in zip(self.frames, sides, strict=True) if side["at_least"])
            row["reason"] = (f"The findings at {which} reached the cap, so the count there is only a lower bound "
                             f"and the direction is not certain.")
            return row
        row["status"] = found
        if found == "worse":
            row["verdicts"] = self._verdicts(row_id)
        return row

    def _trace(self, row_id: str, notes: list[Note]) -> None:
        self.traces.setdefault(row_id, []).extend(notes)

    def _detector_ran(self, writer: str, name: str) -> str | None:
        missing = [self.labels[f] for f in self.frames if not self.ctx.board.analysis_completed(writer, f)]
        return f"The {name} did not finish at {' and '.join(missing)}." if missing else None

    def _findings(self, row_id: str, detector: str, writer: str, name: str,
                  lines: bool = False) -> list[tuple[int, bool]] | str:
        if reason := self._detector_ran(writer, name):
            return reason
        out, found = [], []
        for frame in self.frames:
            notes = [n for n in self.ctx.inputs("finding.candidate", frame=frame) if n.payload["detector"] == detector]
            found.append(notes)
            if any(n.payload["analysis_status"] == "not_analysed" for n in notes):
                return f"The {name} could not analyse {self.labels[frame]}."
            # no recorded cap (an older board): the count may have been cut, so it is a lower bound too
            cap = self.caps.get(frame, {}).get(detector, 0) if notes else 0
            at_least = bool(notes) and (cap is None or len(notes) >= cap)
            count = sum(n.payload["measures"].get("lines", 0) for n in notes) if lines else len(notes)
            out.append((count, at_least))
        self._trace(row_id, _alternate(*found))
        return out

    def _rule_violations(self) -> list[tuple[int, bool]] | str:
        if not self.ctx.inputs("rule"):
            return "This repository states no rules."
        if reason := self._detector_ran("detector.rules", "rule check"):
            return reason
        checks = {frame: {n.payload["rule_id"]: n for n in self.ctx.inputs("rule.check", frame=frame)}
                  for frame in self.frames}
        # a rule checked at one snapshot only has nothing to compare with
        both = sorted(set(checks[self.frames[0]]) & set(checks[self.frames[1]]))
        if not both:
            return f"No rule is checked at both {self.labels[self.frames[0]]} and {self.labels[self.frames[1]]}."
        self._trace("rule_violations", [checks[frame][rule] for rule in both for frame in self.frames])
        return [(sum(checks[frame][rule].payload["violations"] for rule in both), False) for frame in self.frames]

    def _untested_hotspots(self):
        return self._findings("untested_hotspots", "untested_hotspot", "detector.untested", "check for hotspots without a test")

    def _duplicated_lines(self):
        return self._findings("duplicated_lines", "duplicates", "detector.duplicates", "search for duplicates", lines=True)

    def _modules_in_cycle(self):
        out = []
        for frame in self.frames:
            modules = self._repo_metric(frame, "repo.modules")
            flags = [n for n in self.ctx.inputs("metric.value", frame=frame)
                     if n.payload["metric"] == "module.in_cycle" and n.payload["scope"] == "module"]
            if not modules or not flags:
                return f"The snapshot {self.labels[frame]} has no module graph."
            out.append(((sum(n.payload["value"] for n in flags), modules), False))
            self._trace("modules_in_cycle", [n for n in flags if n.payload["value"]])
        return out

    def _files_per_change(self):
        window_start, cutoff, window_end = map(_date, (self.ctx.repo.history_since, self.ctx.repo.cutoff,
                                                        self.ctx.frame.date))
        dated = [(_date(c.payload["merged_at"]), c) for c in self.ctx.inputs("change") if c.payload["merged_at"]]
        before = [c for date, c in dated if window_start <= date < cutoff]
        after = [c for date, c in dated if max(window_start, cutoff) <= date <= window_end]
        # a median of a handful of changes swings with one large change
        needed = max(self.min_changes, 1)
        for changes, period in ((before, "before the cutoff"), (after, "from the cutoff on")):
            if len(changes) < needed:
                if not changes:
                    return f"No change was merged {period}, too few for a median."
                were = "change was" if len(changes) == 1 else "changes were"
                return f"Only {len(changes)} {were} merged {period}, too few for a median."
        self._trace("files_per_change", _alternate(before, after))
        return [(median(c.payload["files"] for c in before), False), (median(c.payload["files"] for c in after), False)]

    def _verdicts(self, row_id: str) -> list[dict[str, str]]:
        types, metrics = DRIFT_TYPES.get(row_id, ()), DRIFT_METRICS.get(row_id, ())
        if not types and not metrics:
            return []
        items = {n.id: n for n in self.ctx.inputs("drift.item", frame=self.ctx.frame.key)
                 if n.payload["type"] in types
                 or (n.payload["type"] == "metric_delta" and n.payload["measures"].get("metric") in metrics)}
        found = [v for v in self.ctx.inputs("drift.verdict", frame=self.ctx.frame.key)
                 if v.payload["drift_item"] in items]
        found.sort(key=lambda v: (-float(items[v.payload["drift_item"]].payload.get("magnitude", 0.0)),
                                  v.payload["drift_item"], v.id))
        self.traces[row_id] = found[:MAX_VERDICTS] + self.traces.get(row_id, [])
        return [{"note": v.id, "drift_item": v.payload["drift_item"], "title": items[v.payload["drift_item"]].payload["title"],
                 "verdict": v.payload["verdict"]} for v in found[:MAX_VERDICTS]]
