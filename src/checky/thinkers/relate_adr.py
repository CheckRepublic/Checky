"""relate.adr: proposes how architecture decisions relate to each other.

Two decisions form a pair when they share a module or a keyword of the title. For each pair the
decision model picks one of: supersedes (the newer replaces the older), patches (the newer changes
a part of the older), relates_to, unrelated. The thinker writes relations only, from the newer
decision to the older one, with the confidence of the model. It writes no notes.

Already answered (the model is not asked again): an earlier run with the same models stated one of
the three relations for the pair. The thinker states that relation again, with the same type and
confidence. The two notes belong to other thinkers, so a relation stays current only while the
current run states it. Note ids are content hashes, so a changed decision is a new note and is asked
again. A relation has no payload, so the board says which models stood behind it: every run records
the model identity it worked with (``ctx.models.run_identity``: the mode and the models this thinker
uses, docs/adr/0153). After a switch to another model or mode for this thinker every pair is asked again.
A pair that was answered "unrelated" leaves no trace and is asked again when the thinker reruns.
"""

from __future__ import annotations

import re
from functools import partial
from typing import Any

from checky.board.model import Note, canonical
from checky.llm.gateway import ModelRefused
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers.model_support import answer_of, compact, module_refs

MAX_PAIRS = 30
OPTIONS = {
    "supersedes": "The newer decision replaces the older one as a whole.",
    "patches": "The newer decision changes or refines a part of the older one. The rest of the older one still holds.",
    "relates_to": "Both are about the same part of the system, and neither changes the other.",
    "unrelated": "The decisions have nothing to do with each other.",
}
RELATIONS = ("supersedes", "patches", "relates_to")
QUESTION = {"type": "choice", "criteria": OPTIONS,
            "instructions": "How does the newer architecture decision relate to the older one?"}
STOPWORDS = frozenset(
    "about adopt after also architecture before between decision decisions derived draft from have into module "
    "modules must only other over restructure shall should than that their them then these this through "
    "under use uses using when where which will with without".split())


def keywords(title: str) -> set[str]:
    """Words of a title that can link two decisions: four letters or more, no filler words."""
    return {w for w in re.findall(r"[a-z][a-z0-9_-]{3,}", title.lower()) if w not in STOPWORDS}


def decision_pairs(decisions: list[Note]) -> list[tuple[Note, Note]]:
    """Pairs (older, newer) that share a module or a title keyword, older decisions first."""
    ordered = sorted(decisions, key=lambda n: (n.payload.get("date") or n.valid_from, n.payload["adr_id"], n.id))
    traits = {n.id: (set(module_refs(n)), keywords(n.payload["title"])) for n in ordered}
    pairs = []
    for i, older in enumerate(ordered):
        for newer in ordered[i + 1:]:
            if traits[older.id][0] & traits[newer.id][0] or traits[older.id][1] & traits[newer.id][1]:
                pairs.append((older, newer))
    return pairs[:MAX_PAIRS]


def pair_state(older: Note, newer: Note) -> str:
    """What the decision model reads: both decisions with date, origin and text."""
    def view(note: Note) -> dict[str, Any]:
        p = note.payload
        return {"adr": p["adr_id"], "title": p["title"], "date": p.get("date"), "origin": p["origin"],
                "modules": module_refs(note), "context": p.get("context", ""), "decision": p.get("decision", "")}

    return canonical(compact({"older": view(older), "newer": view(newer)}))


def _fake(older: Note, newer: Note) -> dict[str, dict[str, Any]]:
    shared = set(module_refs(older)) & set(module_refs(newer))
    return {"relation": {"choice": "relates_to" if shared else "unrelated", "confidence": 0.6}}


class RelateAdr(Thinker):
    id = "relate.adr"
    version = "1.1.0"
    type = "decision_model"
    level = 3
    stage = 3
    frame = "repo"
    consumes = needs("adr")
    produces = ()
    budget_tokens = 200_000
    model_use = (
        "Says whether a newer decision supersedes, patches or only relates to an older one. A rule pairs "
        "them, but only their texts say which."
    )

    def run(self, ctx: RunContext) -> None:
        decisions = ctx.inputs("adr")
        if len(decisions) < 2:
            return
        asked = known = written = 0
        open_pairs = []
        # first the pairs with an answer, which cost nothing: they stay when the token budget ends later
        for older, newer in decision_pairs(decisions):
            # also relations of replaced runs: the answer of the same models for two unchanged notes still holds
            answered = [r for r in ctx.board.outgoing(newer.id, current_only=False, models=ctx.models.run_identity)
                        if r.dst == older.id and r.type in RELATIONS]
            for relation in answered:
                ctx.relate(newer, older, relation.type, relation.selector, relation.confidence)
            if answered:
                known += 1
            else:
                open_pairs.append((older, newer))
        for older, newer in open_pairs:
            try:
                result = ctx.models.jev(state=pair_state(older, newer), questions={"relation": QUESTION},
                                        fake=partial(_fake, older, newer))
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "relates_to", f"{newer.id} -> {older.id}")
                continue
            asked += 1
            answer = answer_of(result, "relation")
            choice = answer.get("choice")
            if choice not in OPTIONS:
                ctx.reject("relation", f"the answer {choice!r} is not one of the options", "relates_to",
                           f"{newer.id} -> {older.id}")
            elif choice in RELATIONS:
                confidence = answer.get("confidence")
                ctx.relate(newer, older, choice, confidence=confidence if isinstance(confidence, int | float) else None)
                written += 1
        ctx.log(f"{asked} pairs asked, {written} relations proposed, {known} relations stated again")
