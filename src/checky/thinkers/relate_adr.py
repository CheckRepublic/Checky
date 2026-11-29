"""relate.adr: proposes how architecture decisions relate to each other.

Two decisions form a pair when they share a module, a keyword of the title or a cited source, or when
a draft derived from the history and a decision the team wrote are dated within 45 days of each other.
A draft that names another decision in ``continues`` (adr.retro) forms a pair with it that comes before all others.
Pairs that share more of these come first, and a pair from the same period (dated within 120 days) comes
before one that shares as much across years. So with many drafts the limit ``relate_max_pairs`` (1000) keeps
the pairs within the same module and period and cuts the weakest. For each pair the
decision model picks one of: supersedes (the newer replaces the older), patches (the newer changes
a part of the older), relates_to, unrelated. When one of the two is a draft there is one more
choice, same_decision: the draft restates the other decision, a record the team wrote or a draft that
another occasion gave. It is written as relates_to with the selector "same decision", and a view folds
the newer draft into the older decision (docs/adr/0235 and 0269). The thinker writes relations only, from the newer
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
from datetime import date
from functools import partial
from typing import Any

from checky.board.model import Note, canonical
from checky.llm.gateway import ModelRefused
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers.model_support import answer_of, compact, module_refs

MAX_PAIRS = 1000  # the default of the limit relate_max_pairs
PERIOD_DAYS = 120  # two decisions this close in time are from the same period
OPTIONS = {
    "supersedes": "The newer decision replaces the older one as a whole.",
    "patches": "The newer decision changes or refines a part of the older one. The rest of the older one still holds.",
    "relates_to": "Both are about the same part of the system, and neither changes the other.",
    "unrelated": "The decisions have nothing to do with each other.",
}
SAME = "same_decision"
SAME_TEXT = ("Both state the same decision: the same choice about the same part of the system. One of them is a "
             "draft derived from the history, the other is a record the team wrote or a second draft.")
SAME_SELECTOR = "same decision"
NEAR_DAYS = 45  # a draft and a written decision this close in time may be about the same change
RELATIONS = ("supersedes", "patches", "relates_to")
INSTRUCTIONS = "How does the newer architecture decision relate to the older one?"


def question(older: Note, newer: Note) -> dict[str, Any]:
    """The choice question of one pair. Only a draft can restate another decision."""
    draft = "derived" in (older.payload["origin"], newer.payload["origin"])
    return {"type": "choice", "criteria": {**OPTIONS, SAME: SAME_TEXT} if draft else OPTIONS,
            "instructions": INSTRUCTIONS}
STOPWORDS = frozenset(
    "about adopt after also architecture before between decision decisions derived draft from have into module "
    "modules must only other over restructure shall should than that their them then these this through "
    "under use uses using when where which will with without".split())


def keywords(title: str) -> set[str]:
    """Words of a title that can link two decisions: four letters or more, no filler words."""
    return {w for w in re.findall(r"[a-z][a-z0-9_-]{3,}", title.lower()) if w not in STOPWORDS}


def dated(note: Note) -> str:
    return note.payload.get("date") or note.valid_from


def days_apart(older: Note, newer: Note) -> int | None:
    try:
        return (date.fromisoformat(dated(newer)[:10]) - date.fromisoformat(dated(older)[:10])).days
    except ValueError:
        return None


def near(older: Note, newer: Note) -> bool:
    """A draft and a written decision dated within NEAR_DAYS of each other."""
    if (older.payload["origin"] == "documented") == (newer.payload["origin"] == "documented"):
        return False
    days = days_apart(older, newer)
    return days is not None and days <= NEAR_DAYS


def decision_pairs(decisions: list[Note], limit: int = MAX_PAIRS) -> list[tuple[Note, Note]]:
    """Pairs (older, newer) that share a module, a title keyword or a source, or are a draft and a written
    decision close in time. Pairs with more of these in common come first, of two that share as much the one
    from the same period, then older decisions first."""
    ordered = sorted(decisions, key=lambda n: (dated(n), n.payload["adr_id"], n.id))
    traits = {n.id: (set(module_refs(n)), keywords(n.payload["title"]), set(n.payload.get("sources") or []))
              for n in ordered}
    pairs = []
    for i, older in enumerate(ordered):
        for newer in ordered[i + 1:]:
            shared = sum(bool(a & b) for a, b in zip(traits[older.id], traits[newer.id], strict=True))
            shared += near(older, newer)
            # a draft that says it continues the other decision: this pair is always asked
            shared += 3 * (older.payload["adr_id"] == newer.payload.get("continues")
                           or newer.payload["adr_id"] == older.payload.get("continues"))
            if shared:
                days = days_apart(older, newer)
                pairs.append((-shared, days is None or days > PERIOD_DAYS, len(pairs), older, newer))
    return [(older, newer) for *_, older, newer in sorted(pairs, key=lambda p: p[:3])[:limit]]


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
    version = "1.4.0"
    type = "decision_model"
    level = 3
    stage = 3
    frame = "repo"
    consumes = needs("adr")
    produces = ()
    budget_tokens = 1_000_000  # a pair is about 800 tokens
    model_use = (
        "Says whether a newer decision supersedes, patches or only relates to an older one. A rule pairs "
        "them, but only their texts say which."
    )

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"max_pairs": ctx.repo.limit("relate_max_pairs", MAX_PAIRS)}

    def run(self, ctx: RunContext) -> None:
        decisions = ctx.inputs("adr")
        if len(decisions) < 2:
            return
        asked = known = written = 0
        open_pairs = []
        # first the pairs with an answer, which cost nothing: they stay when the token budget ends later
        for older, newer in decision_pairs(decisions, ctx.repo.limit("relate_max_pairs", MAX_PAIRS)):
            # also relations of replaced runs: the answer of the same models for two unchanged notes still holds
            answered = [r for r in ctx.board.outgoing(newer.id, current_only=False, models=ctx.models.run_identity)
                        if r.dst == older.id and r.type in RELATIONS]
            for relation in answered:
                ctx.relate(newer, older, relation.type, relation.selector, relation.confidence)
            if answered:
                known += 1
            else:
                open_pairs.append((older, newer))
        ctx.models.jev_ahead([(pair_state(older, newer), {"relation": question(older, newer)})
                              for older, newer in open_pairs])
        for older, newer in open_pairs:
            try:
                result = ctx.models.jev(state=pair_state(older, newer), questions={"relation": question(older, newer)},
                                        fake=partial(_fake, older, newer))
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "relates_to", f"{newer.id} -> {older.id}")
                continue
            asked += 1
            answer = answer_of(result, "relation")
            choice = answer.get("choice")
            if choice == SAME and SAME in question(older, newer)["criteria"]:
                ctx.relate(newer, older, "relates_to", SAME_SELECTOR,
                           confidence if isinstance(confidence := answer.get("confidence"), int | float) else None)
                written += 1
            elif choice not in OPTIONS:
                ctx.reject("relation", f"the answer {choice!r} is not one of the options", "relates_to",
                           f"{newer.id} -> {older.id}")
            elif choice in RELATIONS:
                confidence = answer.get("confidence")
                ctx.relate(newer, older, choice, confidence=confidence if isinstance(confidence, int | float) else None)
                written += 1
        ctx.log(f"{asked} pairs asked, {written} relations proposed, {known} relations stated again")
