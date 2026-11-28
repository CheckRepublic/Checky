"""briefing.persona: the start view of every persona for one snapshot, from templates.

No model writes here. The briefing exists as soon as the ranking exists, and also for a snapshot whose
detectors ran and found nothing: then its mood is calm, and the payload names the detectors that did not run
there (docs/adr/0246). A snapshot whose detectors did not run gets no briefing. Judgments and drift
verdicts are optional: a judgment is linked when one exists for a finding.

fix_first: the first ``top_n`` findings of the ranking (findings that only say a source is
missing are left out). The newcomer gets the top hotspots instead. The architect gets rule
violations, cycles and unstable dependencies first, in the order of the ranking, then the rest.
The rank shown is always the rank of the whole ranking.

At most ``max_per_detector`` findings of one detector are taken (``briefing`` in
config/ranking.yaml), so a row of hotspots does not fill the list. ``passed_over`` counts per
detector the findings the selection went past for this reason, up to the last finding it took, or
to the end of the ranking when the list did not fill. The list of the newcomer is one detector by
design and has no limit. The ranking is not changed. See docs/adr/0138.

mood, a fixed function (numbers under ``briefing`` in config/ranking.yaml), first match wins:
  calm       no finding
  happy      fewer findings of the alarm detectors than at the previous key snapshot, and no
             module cycle that the previous key snapshot did not have
  alarmed    a finding of an alarm detector is among the first ``alarm_top``
  attentive  anything else
module_lights: red when a module has a finding of an alarm detector or one in the top
``red_top_share`` of the ranking, amber for any other finding, green without one. A finding
that names more than the share ``red_max_module_share`` of all modules counts as amber.
A finding that names at most two modules always counts as local.
trend: three repo metrics over all snapshots up to this one, and a verdict against the
previous key snapshot. Lower is better. Two of them are divided by the size of the repo first
(``trend_relative_to``), so plain growth is not read as decline. See docs/adr/0045.
"""

from __future__ import annotations

from collections import Counter
from math import ceil
from typing import Any

from checky.board.model import Frame, Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers._detectors import DETECTORS
from checky.thinkers._stats import count

TREND = ("repo.cross_module_refs", "repo.cycle_count", "repo.module_edges")
FOCUS = {  # persona -> (how, detectors): "only" these, or these "first"
    "newcomer": ("only", ("hotspot",)),
    "architect": ("first", ("rule_violation", "cycle.module", "cycle.file", "unstable_dependency")),
}


def _previous_key(ctx: RunContext) -> Frame | None:
    """The key snapshot before this one."""
    before = None
    for frame in ctx.snapshot_frames():
        if frame.key == ctx.frame.key:
            return before
        if frame.key_frame:
            before = frame
    return None


def _active(notes: list[Note]) -> list[Note]:
    """Ranked findings in the order of the ranking, without the ones that only say a source is missing."""
    return sorted((n for n in notes if n.payload.get("analysis_status") != "not_analysed"),
                  key=lambda n: (n.payload["rank"], n.id))


def _repo_metrics(ctx: RunContext) -> dict[str, dict[str, Note]]:
    """frame key -> metric -> note, for the repo metrics of every snapshot up to this one."""
    frames = []
    for frame in ctx.snapshot_frames():
        frames.append(frame.key)
        if frame.key == ctx.frame.key:
            break
    wanted = {*TREND, *ctx.settings["ranking"]["briefing"]["trend_relative_to"].values()}
    found: dict[str, dict[str, Note]] = {}
    for note in ctx.board.notes("metric.value", frames=frames, subject=("repo", ctx.repo.name)):
        if note.payload["scope"] == "repo" and note.payload["metric"] in wanted:
            found.setdefault(note.frame, {})[note.payload["metric"]] = note
    return found


def _coverage(ctx: RunContext) -> dict[str, bool]:
    """Per thinker that writes findings: whether it checked this snapshot, also without a finding. The scanner
    import checks only the newest snapshot, and a "not analysed" marker of a thinker means it did not check."""
    unavailable = {n.thinker for n in ctx.board.notes("finding.candidate", frames=[ctx.frame.key])
                   if n.payload.get("analysis_status") == "not_analysed"}
    newest = ctx.snapshot_frames()[-1].key
    return {thinker: ctx.board.analysis_completed(thinker, ctx.frame.key) and thinker not in unavailable
            and (thinker != "import.scan" or ctx.frame.key == newest) for thinker in sorted(DETECTORS)}


class BriefingPersona(Thinker):
    id = "briefing.persona"
    version = "1.3.0"  # 1.3.0: a briefing for a snapshot without findings (docs/adr/0246)
    type = "deterministic"
    level = 4
    stage = 2
    frame = "snapshot"
    consumes = needs("persona", "metric.value") + optional("finding.ranked", "judgment", "drift.verdict")
    produces = ("briefing",)

    def fingerprint(self, ctx: RunContext) -> Any:
        previous = _previous_key(ctx)
        empty = {}
        if not _active(ctx.inputs("finding.ranked", frame=ctx.frame.key)):
            # a detector that finishes later, or a candidate that appears, is new input for an empty briefing
            empty = {"coverage": _coverage(ctx), "candidates": sorted(
                n.id for n in ctx.board.notes("finding.candidate", frames=[ctx.frame.key]))}
        return {**empty,
            "briefing": ctx.settings["ranking"]["briefing"],
            "previous": [n.id for n in ctx.board.notes("finding.ranked", frames=[previous.key])] if previous else None,
            "trend": sorted(n.id for notes in _repo_metrics(ctx).values() for n in notes.values()),
        }

    def run(self, ctx: RunContext) -> None:
        settings = ctx.settings["ranking"]["briefing"]
        label = ctx.frame.label
        ranked = _active(ctx.inputs("finding.ranked", frame=ctx.frame.key))
        coverage = None
        if not ranked:  # no finding that was analysed: maybe a calm briefing
            coverage = _coverage(ctx)
            analysed = [n for n in ctx.board.notes("finding.candidate", frames=[ctx.frame.key])
                        if n.payload.get("analysis_status") != "not_analysed"]
            if not coverage.get("detector.structure") or analysed:
                # "the detectors did not run" or "the ranking did not run yet" is not "nothing found"
                ctx.log(f"{label}: no briefing, the detectors or the ranking did not run")
                return
        previous = _previous_key(ctx)
        before = _active(ctx.board.notes("finding.ranked", frames=[previous.key])) if previous else None
        judgments = {n.payload["finding"]: n.id for n in ctx.inputs("judgment")}
        verdicts = Counter(n.payload["verdict"] for n in ctx.inputs("drift.verdict"))
        mood, reason = self._mood(ranked, before, previous, settings)
        if coverage is not None:
            missing = sorted(thinker for thinker, done in coverage.items() if not done)
            reason += f" Not checked here: {', '.join(missing)}." if missing else ""
        modules = {n.subject[0]["ref"] for n in ctx.inputs("metric.value", frame=ctx.frame.key)
                   if n.payload["scope"] == "module"}
        lights = self._lights(modules, ranked, settings)
        trend = self._trend(ctx, previous, settings)
        by_detector = Counter(n.payload["detector"] for n in ranked)
        new = [n for n in ranked if n.payload.get("new_since")]

        limit = int(settings.get("max_per_detector") or 0)
        for persona in sorted(ctx.inputs("persona"), key=lambda n: n.payload["persona_id"]):
            who = persona.payload["persona_id"]
            chosen, passed_over = self._choose(who, ranked, persona.payload["top_n"], limit)
            fix_first = [{"rank": n.payload["rank"], "finding": n.payload["finding"], "ranked": n.id,
                          "judgment": judgments.get(n.payload["finding"]), "title": n.payload["title"]}
                         for n in chosen]
            headline = self._headline(who, label, ranked, chosen, by_detector, lights, new, verdicts, settings)
            blocks: list[dict[str, Any]] = []
            if who == "newcomer":
                block: dict[str, Any] = {"component": "ModuleMap", "snapshot": label}
                highlight = sorted({s["ref"] for n in chosen for s in n.subject if s["type"] == "module"})
                if highlight:
                    block["highlight"] = highlight
                blocks.append(block)
            if chosen:
                blocks.append({"component": "MascotCallout", "note": chosen[0].id})
                blocks.append({"component": "FindingList", "notes": [n.id for n in chosen]})
            else:
                text = "No hotspots at this snapshot." if who == "newcomer" else "No findings at this snapshot."
                blocks.append({"component": "Text", "text": text})
            payload = {
                "persona": who, "snapshot": label, "commit": ctx.frame.commit, "headline": headline, "mood": mood,
                "mood_reason": reason, "fix_first": fix_first, "module_lights": lights, "trend": trend,
                "view": {"title": f"{persona.payload['title']}: briefing at {label}", "blocks": blocks},
                "findings": len(ranked), "by_detector": dict(sorted(by_detector.items())),
                "new_findings": len(new), "drift_verdicts": dict(sorted(verdicts.items())),
                "max_per_detector": limit, "passed_over": passed_over,
            }
            if coverage is not None:  # only in the empty briefing, so the ids of the other briefings stay
                payload["detectors"] = coverage
            ctx.emit(ctx.note("briefing", f"Briefing for the persona {who} at {label}: {headline}",
                              [subject("persona", who), subject("repo", ctx.repo.name)], payload),
                     sources=[persona, *chosen])
        ctx.log(f"{label}: mood {mood}, {len(ranked)} findings, "
                f"{sum(1 for item in lights if item['light'] == 'red')} red modules")

    @staticmethod
    def _choose(persona: str, ranked: list[Note], top_n: int, limit: int) -> tuple[list[Note], dict[str, int]]:
        """The findings of one persona in its order, at most ``limit`` per detector (0: no limit), and per
        detector the number of findings that were passed over for it."""
        how, detectors = FOCUS.get(persona, ("first", ()))
        focus = [n for n in ranked if n.payload["detector"] in detectors]
        if how == "only":  # one detector by design
            return focus[:top_n], {}
        chosen: list[Note] = []
        taken: Counter[str] = Counter()
        passed: Counter[str] = Counter()
        for note in focus + [n for n in ranked if n.payload["detector"] not in detectors]:
            if len(chosen) == top_n:
                break
            detector = note.payload["detector"]
            if limit and taken[detector] >= limit:
                passed[detector] += 1
                continue
            taken[detector] += 1
            chosen.append(note)
        return chosen, dict(sorted(passed.items()))

    @staticmethod
    def _mood(ranked: list[Note], before: list[Note] | None, previous: Frame | None,
              settings: dict[str, Any]) -> tuple[str, str]:
        if not ranked:
            return "calm", "No finding at this snapshot."
        alarm = set(settings["alarm_detectors"])
        now = [n for n in ranked if n.payload["detector"] in alarm]
        if before is not None and previous is not None:
            then = [n for n in before if n.payload["detector"] in alarm]
            cycles = {n.payload["finding_key"] for n in before if n.payload["detector"] == "cycle.module"}
            new_cycle = any(n.payload["detector"] == "cycle.module" and n.payload["finding_key"] not in cycles
                            for n in ranked)
            if len(now) < len(then) and not new_cycle:
                return "happy", (f"{len(now)} findings about rules and module cycles, down from {len(then)} at "
                                 f"{previous.label}, and no new module cycle.")
        top = [n for n in ranked[:settings["alarm_top"]] if n.payload["detector"] in alarm]
        if top:
            return "alarmed", (f"{len(top)} of the first {settings['alarm_top']} findings are rule violations or "
                               f"module cycles.")
        return "attentive", f"{len(ranked)} findings, none about rules or module cycles among the first " \
                            f"{settings['alarm_top']}."

    @staticmethod
    def _lights(modules: set[str], ranked: list[Note], settings: dict[str, Any]) -> list[dict[str, Any]]:
        """One light per module: the modules of the snapshot plus every module a finding names."""
        alarm = set(settings["alarm_detectors"])
        top = ceil(settings["red_top_share"] * len(ranked))
        found: dict[str, list[tuple[Note, bool]]] = {}
        named = {note.id: sorted({s["ref"] for s in note.subject if s["type"] == "module"}) for note in ranked}
        modules = modules | {ref for refs in named.values() for ref in refs}
        wide = max(2, settings["red_max_module_share"] * len(modules))
        for note in ranked:
            for ref in named[note.id]:
                found.setdefault(ref, []).append((note, len(named[note.id]) <= wide))
        lights = []
        for module in sorted(modules):
            notes = found.get(module, [])
            in_top = sum(1 for n, local in notes if local and n.payload["rank"] <= top)
            alarms = sum(1 for n, local in notes if local and n.payload["detector"] in alarm)
            light = "red" if in_top or alarms else "amber" if notes else "green"
            lights.append({"module": module, "light": light, "findings": len(notes), "in_top": in_top,
                           "alarm_findings": alarms})
        return lights

    @staticmethod
    def _trend(ctx: RunContext, previous: Frame | None, settings: dict[str, Any]) -> dict[str, Any]:
        metrics = _repo_metrics(ctx)
        frames = [f for f in ctx.snapshot_frames() if f.key in metrics]

        def value(frame: Frame | None, metric: str) -> float | None:
            note = metrics.get(frame.key, {}).get(metric) if frame else None
            return note.payload["value"] if note else None

        trend: dict[str, Any] = {}
        for metric in TREND:
            series = [{"label": f.label, "date": f.date, "value": value(f, metric), "key": f.key_frame}
                      for f in frames if value(f, metric) is not None]
            if not series:
                continue
            now, then = value(ctx.frame, metric), value(previous, metric)
            entry: dict[str, Any] = {"series": series, "after": now}
            if now is not None and then is not None:
                per = settings["trend_relative_to"].get(metric)
                size_now, size_then = (value(ctx.frame, per), value(previous, per)) if per else (1, 1)
                if size_now and size_then:
                    a, b = then / size_then, now / size_now
                    change = (b - a) / a if a else (1.0 if b else 0.0)
                    steady = abs(change) <= settings["trend_steady_band"]
                    entry |= {"against": previous.label, "before": then, "after": now, "relative_to": per,
                              "change": round(change, 4),
                              "verdict": "steady" if steady else "worse" if change > 0 else "better"}
            trend[metric] = entry
        return trend

    @staticmethod
    def _headline(persona: str, label: str, ranked: list[Note], chosen: list[Note], by_detector: Counter[str],
                  lights: list[dict[str, Any]], new: list[Note], verdicts: Counter[str],
                  settings: dict[str, Any]) -> str:
        if persona == "newcomer" and not chosen:
            return f"No hotspots at {label}."
        if not ranked:
            return f"No findings at {label}."
        first = chosen[0].payload["title"]
        fresh = f", {len(new)} of them new since {new[0].payload['new_since']}" if new else ""
        if persona == "newcomer":
            modules = len(lights)
            hot = by_detector.get("hotspot", 0)
            return (f"{count(modules, 'module')} and {count(hot, 'hotspot')} at {label}; the file to know first: "
                    f"{first}.")
        if persona == "architect":
            focus = sum(by_detector.get(d, 0) for d in FOCUS["architect"][1])
            against = verdicts.get("against_goal", 0)
            drift = f", and {count(against, 'change runs', 'changes run')} against a decision" if against else ""
            return (f"{focus} of the {count(len(ranked), 'finding')} at {label} are about rules, cycles or unstable "
                    f"dependencies{drift}; first: {first}.")
        if persona == "developer":
            red = sum(1 for item in lights if item["light"] == "red")
            return (f"{count(len(ranked), 'finding')} at {label}{fresh}, {count(red, 'module is', 'modules are')} red; "
                    f"start with: {first}.")
        alarms = sum(by_detector.get(d, 0) for d in settings["alarm_detectors"])
        return (f"{count(len(ranked), 'finding')} at {label}{fresh}, {alarms} of them rule violations or module "
                f"cycles; fix first: {first}.")
