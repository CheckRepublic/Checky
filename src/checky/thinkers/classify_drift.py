"""classify.drift: says how a difference between two snapshots relates to what the team wanted.

Drift is not bad by itself. For the largest drift items the thinker collects the changes that
were merged between the two snapshots in the same modules, and the decisions that name these
modules. The decision model then picks one of: intended, incidental, against_goal, goal_unknown.
Without any change or decision there is nothing to ask: the verdict is goal_unknown and no
model is called.

A decision with origin "derived" is a draft. When only such drafts stand against a drift item,
the verdict carries ``against_derived_adr``, so a view can show it as a weaker signal.

Same input (the model is not asked again): the drift item and the changes and decisions used as
basis are unchanged, and the thinker has the same version and the same models.

The verdict cites its basis by note id. The write gate checks these ids against the pack: the
drift item and the basis.
"""

from __future__ import annotations

import re
from functools import partial
from typing import Any

from checky.board.model import Note, canonical
from checky.llm.gateway import ModelRefused
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers.model_support import answer_of, compact, earlier, input_key, module_refs

MAX_CHANGES = 5
MAX_DECISIONS = 5
OPTIONS = {
    "intended": "A change says that it wanted exactly this difference.",
    "incidental": "The difference is a side effect of a change that had another goal.",
    "against_goal": "The difference contradicts a stated goal or decision.",
    "goal_unknown": "The changes and decisions do not say whether the difference was wanted.",
}
QUESTION = {"type": "choice", "criteria": OPTIONS,
            "instructions": "How does the drift relate to the stated goals of the changes and to the decisions?"}
WORDS = {"intended": "intended", "incidental": "incidental", "against_goal": "against a stated goal",
         "goal_unknown": "of unknown intent"}


def names_module(text: str, modules: list[str]) -> bool:
    """True when the text names one of the modules as a whole word."""
    return any(re.search(rf"(?<![\w-]){re.escape(m)}(?![\w-])", text, re.IGNORECASE) for m in modules)


def changes_for(item: Note, changes: list[Note], date_from: str, date_to: str) -> list[Note]:
    """Changes merged after the first and up to the second snapshot that touch the item's modules.

    A change the item names itself always counts. Order: named by the item, most shared modules,
    most files, id. The first MAX_CHANGES are used.
    """
    modules, named = set(item.payload.get("modules", [])), set(item.payload.get("changes", []))
    found = []
    for change in changes:
        merged = change.payload.get("merged_at") or change.valid_from
        overlap = len(modules & set(change.payload.get("modules", [])))
        is_named = change.payload["change_id"] in named
        if is_named or (overlap and date_from < merged <= date_to):
            found.append((not is_named, -overlap, -int(change.payload.get("files", 0)), change.id, change))
    return [entry[-1] for entry in sorted(found, key=lambda e: e[:-1])[:MAX_CHANGES]]


def decisions_for(item: Note, decisions: list[Note]) -> list[Note]:
    """Decisions in force whose text or subject names a module of the item, oldest first."""
    modules = sorted(item.payload.get("modules", []))
    found = []
    for adr in decisions:
        p = adr.payload
        if p.get("adr_status") == "superseded":
            continue
        text = " ".join(str(p.get(f, "")) for f in ("title", "context", "decision", "consequences"))
        if set(modules) & set(module_refs(adr)) or names_module(text, modules):
            found.append((p.get("date") or adr.valid_from, adr.id, adr))
    return [entry[-1] for entry in sorted(found, key=lambda e: e[:-1])[:MAX_DECISIONS]]


def drift_state(item: Note, changes: list[Note], decisions: list[Note]) -> str:
    """What the decision model reads: the drift item, the change intents and the decision texts."""
    p = item.payload
    return canonical(compact({
        "drift": {"type": p["type"], "title": p["title"], "direction": p.get("direction", "neutral"),
                  "measures": p.get("measures", {}), "modules": p.get("modules", [])},
        "changes": [{"change": c.payload["change_id"], "title": c.payload["title"], "intent": c.payload.get("intent", ""),
                     "modules": c.payload.get("modules", [])} for c in changes],
        "decisions": [{"adr": d.payload["adr_id"], "title": d.payload["title"], "origin": d.payload["origin"],
                       "date": d.payload.get("date"), "decision": d.payload.get("decision", ""),
                       "context": d.payload.get("context", "")}
                      for d in decisions],
    }))


def _fake(item: Note, changes: list[Note], decisions: list[Note]) -> dict[str, dict[str, Any]]:
    worse = item.payload.get("direction") == "worse"
    if decisions and worse:
        choice = "against_goal"
    elif changes:
        choice = "incidental" if worse else "intended"
    else:
        choice = "goal_unknown"
    return {"verdict": {"choice": choice, "confidence": 0.7}}


class ClassifyDrift(Thinker):
    id = "classify.drift"
    version = "1.0.0"
    type = "decision_model"
    level = 3
    stage = 3
    frame = "pair"
    consumes = needs("drift.item") + optional("change", "adr")
    produces = ("drift.verdict",)
    budget_tokens = 200_000

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"top_n": ctx.repo.limit("classify_top_n", 40)}

    def run(self, ctx: RunContext) -> None:
        items = sorted(ctx.inputs("drift.item"), key=lambda n: (-float(n.payload.get("magnitude", 0.0)), n.id))
        changes, decisions = ctx.inputs("change"), ctx.inputs("adr")
        asked = kept = unknown = 0
        for item in items[: ctx.repo.limit("classify_top_n", 40)]:
            used_changes = changes_for(item, changes, ctx.frame.date_from or "", ctx.frame.date or "")
            used_decisions = decisions_for(item, decisions)
            basis = [*used_changes, *used_decisions]
            title = item.payload["title"]
            if not basis:  # no model is asked, so the note does not depend on the models in use
                unknown += 1
                self._emit(ctx, item, title, "goal_unknown", None, [], False, "", input_key(ctx, [item], model=False))
                continue
            key = input_key(ctx, [item, *basis])
            old = earlier(ctx, item, key)
            if old:
                ctx.keep(old[0])
                kept += 1
                continue
            try:
                result = ctx.models.jev(state=drift_state(item, used_changes, used_decisions),
                                        questions={"verdict": QUESTION},
                                        fake=partial(_fake, item, used_changes, used_decisions))
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "drift.verdict", title)
                continue
            asked += 1
            answer = answer_of(result, "verdict")
            verdict = answer.get("choice")
            if verdict not in OPTIONS:
                ctx.reject("note", f"the answer {verdict!r} is not one of the options", "drift.verdict", title)
                continue
            only_drafts = bool(used_decisions) and all(d.payload["origin"] == "derived" for d in used_decisions)
            self._emit(ctx, item, title, verdict, answer.get("confidence"), basis,
                       verdict == "against_goal" and only_drafts, result.model, key)
        ctx.log(f"{asked} drift items classified, {kept} kept from an earlier run, {unknown} without context")

    @staticmethod
    def _emit(ctx: RunContext, item: Note, title: str, verdict: str, confidence: float | None, basis: list[Note],
              against_derived: bool, model: str, key: str) -> None:
        ctx.emit(
            ctx.note("drift.verdict", f"Drift \"{title}\" is {WORDS[verdict]}.", item.subject,
                     {"drift_item": item.id, "verdict": verdict, "confidence": confidence,
                      "basis": [n.id for n in basis], "against_derived_adr": against_derived, "model": model,
                      "input_key": key},
                     confidence=confidence if isinstance(confidence, int | float) else None),
            sources=[item, *basis], pack=[item, *basis],  # the gate checks that the basis is in the pack
        )
