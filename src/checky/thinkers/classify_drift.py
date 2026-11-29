"""classify.drift: says how a difference between two snapshots relates to what the team wanted.

Drift is not bad by itself. For the largest drift items the thinker collects the changes that
were merged between the two snapshots in the same modules, and the decisions that name these
modules and state a decision. A decision counts only when it was in force at the end of the pair:
not superseded, not rejected, and not dated later. A decision with an empty decision text states no
goal, so it is not read. The verdict is one of: intended, incidental, against_goal, goal_unknown.

The part without a model comes first. An item without any change or decision has nothing to ask
about: its verdict is goal_unknown and no model is called. These verdicts are also written in
mode ``off``. The items with context are then left out, and the run record says so with one
entry under ``rejected`` ("models are switched off: ..."). Like every run that left something
out, it is recorded as ``partial`` (docs/adr/0151): its verdicts are current, and a run with
models has another model identity and classifies the rest.

For an item with context the decision model answers yes/no questions in one call, and the
thinker draws the verdict from the probabilities (docs/adr/0154). The state names the dates of the pair.

- ``intended``: does a change say that it wanted this difference?
- ``against_change_<i>``: does the difference go against a goal that change i states? One per change.
- ``against_decision_<i>``: does the difference go against decision i? One question per decision.

against_goal needs a stated goal of a change or a decision that the difference contradicts, with a
probability of at least AGAINST_FROM and above the probability of ``intended``. Its ``basis`` then names exactly the contradicted notes. Else
intended, when a change says so with at least INTENDED_FROM. Else incidental: changes touched the
modules and none speaks about the difference. With decisions only and none contradicted: goal_unknown.

A decision with origin "derived" is a draft. When every contradicted entry is such a draft, the
verdict carries ``against_derived_adr`` and its summary says "against a derived decision, not
confirmed", so a view can show it as a weaker signal.

Same input (the model is not asked again): the drift item and the changes and decisions read as
context are unchanged, and the thinker has the same version and the same models.

The verdict cites its basis by note id. The write gate checks these ids against the pack: the
drift item and the context.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from functools import partial
from typing import Any

from checky.board.model import Note, canonical
from checky.llm.gateway import ModelRefused, ModelResult
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers.model_support import answer_of, compact, earlier, input_key, module_refs

MAX_CHANGES = 5
MAX_DECISIONS = 5
INTENDED_FROM = 0.5  # probability from which a change counts as having wanted the difference
AGAINST_FROM = 0.7  # probability from which a stated goal or a decision counts as contradicted
WORDS = {"intended": "intended", "incidental": "incidental", "against_goal": "against a stated goal",
         "goal_unknown": "of unknown intent"}
AGAINST_DRAFT = "against a derived decision, not confirmed"

INTENDED = {
    "type": "noul",
    "instructions": "Does one of the entries in \"changes\" say, in its title or intent, that it wants the "
                    "difference described in \"drift\"?",
    "criteria": {
        "true": "A change names this difference as its purpose, or names the move, split, merge, removal or new "
                "connection of these modules that directly produces it.",
        "false": "No change speaks about this difference. The changes have other purposes, for example a feature, "
                 "a fix, an upgrade or a clean-up, and only touch the same modules.",
    },
}
AGAINST_CHANGE_CRITERIA = {
    "true": "The change states a goal about this dependency or this direction of use, and the difference is the "
            "opposite of it. Example: the change wants one module to stop using another, and the difference is a "
            "new use of it.",
    "false": "The change states no goal that this difference breaks. The difference fits its goal, or the change "
             "says nothing about it. A goal about the size or the content of one module (to shrink it, declutter "
             "it, or move code out of it) is no goal about which modules may use it: a new use of that module does "
             "not go against it. That a difference looks bad is not enough.",
}
AGAINST_DECISION_CRITERIA = {
    "true": "The decision forbids or wants to remove what the difference adds, or it requires what the difference "
            "removes. The text of the decision speaks about these modules or this kind of dependency.",
    "false": "The decision is about something else, or the difference fits it, or the decision is too general to "
             "tell. That a difference looks bad is not enough.",
}


def names_module(text: str, modules: list[str]) -> bool:
    """True when the text names one of the modules as a whole word."""
    return any(re.search(rf"(?<![\w-]){re.escape(m)}(?![\w-])", text, re.IGNORECASE) for m in modules)


def item_modules(item: Note) -> set[str]:
    modules = set(item.payload.get("modules", []))
    measures = item.payload.get("measures", {})
    if measures.get("metric") == "repo.modules":
        modules.update(measures.get("added_modules", []))
        modules.update(measures.get("removed_modules", []))
    return modules


def changes_for(item: Note, changes: list[Note], date_from: str, date_to: str) -> list[Note]:
    """Changes merged after the first and up to the second snapshot that touch the item's modules.

    A change the item names itself always counts. Order: named by the item, title or intent names a
    module of the item, most shared modules, most files, id. The first MAX_CHANGES are used.
    """
    modules, named = item_modules(item), set(item.payload.get("changes", []))
    found = []
    for change in changes:
        p = change.payload
        merged = p.get("merged_at") or change.valid_from
        overlap = len(modules & set(p.get("modules", [])))
        is_named = p["change_id"] in named
        if is_named or (overlap and date_from < merged <= date_to):
            speaks = names_module(f"{p['title']} {p.get('intent', '')}", sorted(modules))
            found.append((not is_named, not speaks, -overlap, -int(p.get("files", 0)), change.id, change))
    return [entry[-1] for entry in sorted(found, key=lambda e: e[:-1])[:MAX_CHANGES]]


def dated_after(date: str, end: str) -> bool:
    if len(date) <= 10 or len(end) <= 10:
        return date[:10] > end[:10]

    def timestamp(value: str) -> datetime:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.replace(tzinfo=parsed.tzinfo or UTC)

    return timestamp(date) > timestamp(end)


def decisions_for(item: Note, decisions: list[Note], date_to: str = "") -> list[Note]:
    """Decisions in force at ``date_to`` that state a decision and whose text or subject names a module
    of the item, oldest first. Not in force: superseded, rejected, or dated after ``date_to``."""
    modules = sorted(item_modules(item))
    found = []
    for adr in decisions:
        p = adr.payload
        if p.get("adr_status") in ("superseded", "rejected") or not str(p.get("decision") or "").strip():
            continue
        date = p.get("date") or adr.valid_from
        if date_to and dated_after(date, date_to):
            continue
        text = " ".join(str(p.get(f, "")) for f in ("title", "context", "decision", "consequences"))
        if set(modules) & set(module_refs(adr)) or names_module(text, modules):
            found.append((date, adr.id, adr))
    return [entry[-1] for entry in sorted(found, key=lambda e: e[:-1])[:MAX_DECISIONS]]


def drift_state(item: Note, changes: list[Note], decisions: list[Note],
                date_from: str, date_to: str, series: list[dict[str, Any]] | None = None) -> str:
    """What the decision model reads: the dates of the pair, the drift item, the change intents and the decision texts."""
    p = item.payload
    state = compact({
        "pair": {"from": date_from[:10], "to": date_to[:10]},
        "drift": {"type": p["type"], "title": p["title"], "direction": p.get("direction", "neutral"),
                  "measures": p.get("measures", {}), "modules": sorted(item_modules(item))},
        "changes": [{"change": c.payload["change_id"], "title": c.payload["title"], "intent": c.payload.get("intent", ""),
                     "merged": (c.payload.get("merged_at") or c.valid_from)[:10],
                     "modules": c.payload.get("modules", [])} for c in changes],
        "decisions": [{"adr": d.payload["adr_id"], "title": d.payload["title"], "origin": d.payload["origin"],
                       "date": d.payload.get("date"), "decision": d.payload.get("decision", ""),
                       "context": d.payload.get("context", "")}
                      for d in decisions],
    })
    if series is not None:
        state["drift"]["series"] = series
    return canonical(state)


def questions_for(changes: list[Note], decisions: list[Note], has_series: bool = False) -> dict[str, dict[str, Any]]:
    """The yes/no questions of one item: whether a change wanted it, and one per change and per decision
    whether the difference goes against it."""
    questions: dict[str, dict[str, Any]] = {}
    if changes:
        questions["intended"] = INTENDED
    for index, change in enumerate(changes):
        questions[f"against_change_{index}"] = {
            "type": "noul",
            "instructions": f"Does the difference described in \"drift\" go against a goal that the change "
                            f"{change.payload['change_id']} (changes[{index}]) states in its title or intent?",
            "criteria": AGAINST_CHANGE_CRITERIA,
        }
    for index, decision in enumerate(decisions):
        questions[f"against_decision_{index}"] = {
            "type": "noul",
            "instructions": f"Does the difference described in \"drift\" go against the decision "
                            f"{decision.payload['adr_id']} (decisions[{index}])?",
            "criteria": AGAINST_DECISION_CRITERIA,
        }
    if has_series:
        timing = " The drift series shows when the metric moved. Use the merge dates to match changes to those movements."
        questions = {name: {**question, "instructions": question["instructions"] + timing}
                     for name, question in questions.items()}
    return questions


def verdict_of(probabilities: dict[str, float], changes: list[Note],
               decisions: list[Note]) -> tuple[str, float, list[Note], bool]:
    """(verdict, confidence, basis, against a draft only) from the probabilities of the answers."""
    intended = probabilities.get("intended", 0.0)

    def contradicted(name: str) -> bool:  # clearly, and more likely than that a change wanted the difference
        return probabilities[name] >= AGAINST_FROM and probabilities[name] > intended

    broken = [d for i, d in enumerate(decisions) if contradicted(f"against_decision_{i}")]
    goals = [c for i, c in enumerate(changes) if contradicted(f"against_change_{i}")]
    if broken or goals:
        passed = [p for name, p in probabilities.items() if name.startswith("against_") and contradicted(name)]
        only_drafts = not goals and all(d.payload["origin"] == "derived" for d in broken)
        return "against_goal", max(passed), [*goals, *broken], only_drafts
    context = [*changes, *decisions]
    if intended >= INTENDED_FROM:
        return "intended", intended, context, False
    return "incidental" if changes else "goal_unknown", 1.0 - max(probabilities.values()), context, False


def _fake(item: Note, questions: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Leave every contradiction question below the threshold."""
    worse = item.payload.get("direction") == "worse"
    answers = {}
    for name in questions:
        yes = name == "intended" and not worse
        answers[name] = {"noul": 0.7 if yes else 0.1}
    return answers


class ClassifyDrift(Thinker):
    id = "classify.drift"
    version = "2.5.0"  # 2.5.0: a goal about the size of a module is no goal about its users (docs/adr/0246)
    type = "decision_model"
    level = 3
    stage = 3
    frame = "pair"
    consumes = needs("drift.item") + optional("change", "adr", "metric.value")
    produces = ("drift.verdict",)
    budget_tokens = 600_000
    model_use = (
        "Answers yes or no per large difference between two snapshots: did a merged change intend it, or go "
        "against a stated goal? That depends on what the texts mean, so a rule cannot decide it."
    )

    def _top_items(self, ctx: RunContext) -> list[Note]:
        items = sorted((n for n in ctx.inputs("drift.item") if n.payload["type"] != "api_path_unresolved"),
                       key=lambda n: (-float(n.payload.get("magnitude", 0.0)), n.id))
        return items[:ctx.repo.limit("classify_top_n", 40)]

    @staticmethod
    def _metric_series(ctx: RunContext, items: list[Note]) -> dict[str, list[dict[str, Any]]]:
        keys = {}
        for item in items:
            if item.payload["type"] == "metric_delta" and (metric := item.payload["measures"].get("metric")):
                who = item.subject[0]
                keys[item.id] = (metric, who["type"], who["ref"])
        if not keys:
            return {}
        snapshots = ctx.snapshot_frames()
        positions = {(frame.commit, frame.label): i for i, frame in enumerate(snapshots)}
        start = positions[ctx.frame.commit_from, ctx.frame.label_from]
        end = positions[ctx.frame.commit, ctx.frame.label_to]
        frames = snapshots[start:end + 1]
        frame_keys = [frame.key for frame in frames]
        values = {}
        wanted = set(keys.values())
        for type_, ref in sorted({(type_, ref) for _, type_, ref in wanted}):
            for note in ctx.board.notes("metric.value", frames=frame_keys, subject=(type_, ref)):
                p = note.payload
                key = (p["metric"], type_, ref)
                if key in wanted and p.get("details", {}).get("defined") is not False:
                    values[key, note.frame] = p.get("value")
        return {item_id: [{"label": frame.label, "date": frame.date, "value": values.get((key, frame.key))}
                          for frame in frames] for item_id, key in keys.items()}

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"top_n": ctx.repo.limit("classify_top_n", 40),
                "series": self._metric_series(ctx, self._top_items(ctx))}

    def run(self, ctx: RunContext) -> None:
        items = self._top_items(ctx)
        series_by_item = self._metric_series(ctx, items)
        changes, decisions = ctx.inputs("change"), ctx.inputs("adr")
        asked = kept = unknown = 0
        with_context = []
        # First the verdicts that need no model. They do not depend on the models in use, and mode off has them too.
        for item in items:
            used_changes = changes_for(item, changes, ctx.frame.date_from or "", ctx.frame.date or "")
            used_decisions = decisions_for(item, decisions, ctx.frame.date or "")
            if used_changes or used_decisions:
                key = input_key(ctx, [item, *used_changes, *used_decisions], sent=series_by_item.get(item.id))
                old = earlier(ctx, item, key)
                if old:
                    ctx.keep(old[0])
                    kept += 1
                else:
                    with_context.append((item, used_changes, used_decisions, key))
                continue
            unknown += 1
            self._emit(ctx, item, "goal_unknown", None, [], [], False, None, input_key(ctx, [item], model=False))
        if with_context and ctx.models.mode == "off":
            missing = f"{len(with_context)} drift items with changes or decisions were not classified"
            ctx.reject("model", f"models are switched off: {missing}", "drift.verdict")
            ctx.log(f"{unknown} verdicts without context written, models are switched off: {missing}")
            return
        ctx.models.jev_ahead([
            (drift_state(item, used_changes, used_decisions, ctx.frame.date_from or "", ctx.frame.date or "",
                         series_by_item.get(item.id)),
             questions_for(used_changes, used_decisions, series_by_item.get(item.id) is not None))
            for item, used_changes, used_decisions, _ in with_context])
        for item, used_changes, used_decisions, key in with_context:
            context = [*used_changes, *used_decisions]
            title = item.payload["title"]
            series = series_by_item.get(item.id)
            questions = questions_for(used_changes, used_decisions, series is not None)
            try:
                result = ctx.models.jev(state=drift_state(item, used_changes, used_decisions, ctx.frame.date_from or "",
                                                          ctx.frame.date or "", series),
                                        questions=questions, fake=partial(_fake, item, questions))
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "drift.verdict", title)
                continue
            asked += 1
            probabilities = {name: answer_of(result, name).get("noul") for name in questions}
            lacking = sorted(n for n, p in probabilities.items() if isinstance(p, bool) or not isinstance(p, int | float))
            if lacking:
                ctx.reject("note", f"the answer has no probability for {lacking[0]}", "drift.verdict", title)
                continue
            verdict, confidence, basis, only_drafts = verdict_of(probabilities, used_changes, used_decisions)
            self._emit(ctx, item, verdict, round(float(confidence), 4), basis, context, only_drafts, result, key,
                       {name: round(float(p), 4) for name, p in probabilities.items()})
        ctx.log(f"{asked} drift items classified, {kept} kept from an earlier run, {unknown} without context")

    @staticmethod
    def _emit(ctx: RunContext, item: Note, verdict: str, confidence: float | None, basis: list[Note],
              context: list[Note], against_derived: bool, result: ModelResult | None, key: str,
              probabilities: dict[str, float] | None = None) -> None:
        words = AGAINST_DRAFT if against_derived else WORDS[verdict]
        payload = {"drift_item": item.id, "verdict": verdict, "confidence": confidence,
                   "basis": [n.id for n in basis], "against_derived_adr": against_derived,
                   "model": result.model if result else "", "input_key": key}
        if probabilities is not None:
            payload["probabilities"] = probabilities  # the answers the verdict was drawn from
        ctx.emit(
            ctx.note("drift.verdict", f"Drift \"{item.payload['title']}\" is {words}.", item.subject, payload,
                     confidence=confidence),
            sources=[item, *context], pack=[item, *context],  # the gate checks that the basis is in the pack
        )
