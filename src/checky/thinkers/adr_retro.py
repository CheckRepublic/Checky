"""adr.retro: writes the draft of an architecture decision for a time window with a large restructuring.

Nobody wrote the decision down when it was made. For the changepoints with the highest score a
model reads the drift items of the window and the changes merged in it, and writes what the team
seems to have decided: title, context, decision, consequences, sources.

The result is a reasoned guess. It has origin "derived" and status "proposed". A derived decision
never causes a rule violation. Only a documented decision, or a derived one that a human confirmed,
may do that. Drift against a derived decision stays visible as a weaker signal (see classify.drift).

The write gate checks the text and the sources: every pull request number, commit and back-ticked
name must occur in the pack, and every source must be a note of the pack. The thinker itself refuses
a draft that cites a note outside the pack, so the run record names the reason.

Same input (the model is not asked again): the changepoint, its drift items and the changes of the
pack are unchanged, and the thinker has the same version and the same models.

Changepoints are found over all steps of the history, so they sit in the repo frame. The thinker
runs once per repo and reads all current changepoints.
"""

from __future__ import annotations

import json
from functools import partial
from typing import Any

from checky.board.model import Note, content_hash, subject
from checky.llm.gateway import ModelRefused
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers.model_support import earlier, input_key, pack_entry

MAX_ITEMS = 20  # drift items per changepoint
MAX_CHANGES = 8

SYSTEM = """You write the draft of an architecture decision record for a codebase, after the fact.
You get an evidence pack: a JSON list of notes, each with id, kind, summary and payload. It holds one
changepoint (a time window in which the module structure changed a lot), the measured differences and the
changes merged in that window. The pack is all you know.

Rules:
- The draft is a reasoned guess. Phrase it so: "The changes suggest that the team decided ...".
- Cite pull request numbers only from the pack, in the form #123.
- Name no file, symbol or commit that is not in the pack.
- Invent no motives. State a reason only when a change in the pack states it.
- "sources" lists the ids of the pack notes the draft rests on.
- Two to four sentences each for context, decision and consequences."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["title", "context", "decision", "consequences", "sources"],
    "properties": {
        "title": {"type": "string"},
        "context": {"type": "string"},
        "decision": {"type": "string"},
        "consequences": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "string"}},
    },
}


def changes_for(changepoint: Note, changes: list[Note]) -> list[Note]:
    """Changes merged in the window (whole days) that touch the modules of the changepoint.

    Order: with a pull request number and an intent text first, then most shared modules, most
    files, id. The first MAX_CHANGES are used.
    """
    p = changepoint.payload
    modules, start, end = set(p.get("modules", [])), p["window_from"][:10], p["window_to"][:10]
    found = []
    for change in changes:
        merged = (change.payload.get("merged_at") or change.valid_from)[:10]
        overlap = len(modules & set(change.payload.get("modules", [])))
        if start <= merged <= end and (overlap or not modules):
            documented = bool(change.payload.get("pr_number")) and bool(change.payload.get("intent"))
            found.append((not documented, -overlap, -int(change.payload.get("files", 0)), change.id, change))
    return [entry[-1] for entry in sorted(found, key=lambda e: e[:-1])[:MAX_CHANGES]]


def _fake(changepoint: Note, changes: list[Note]) -> dict[str, Any]:
    p = changepoint.payload
    modules = ", ".join(sorted(p.get("modules", []))) or "the codebase"
    return {
        "title": f"Restructure {modules}",
        "context": f"Between {p['window_from'][:10]} and {p['window_to'][:10]} the dependencies of {modules} "
                   "changed more than in other periods.",
        "decision": f"The changes suggest that the team decided to restructure {modules}.",
        "consequences": "Later changes should follow the new structure, or a new decision should replace this draft.",
        "sources": [changepoint.id, *(c.id for c in changes[:3])],
    }


class AdrRetro(Thinker):
    id = "adr.retro"
    version = "1.0.0"
    type = "llm"
    level = 3
    stage = 3
    frame = "repo"
    consumes = needs("drift.changepoint", "change")
    produces = ("adr",)
    budget_tokens = 200_000

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"max_changepoints": ctx.repo.limit("adr_max_changepoints", 4)}

    def run(self, ctx: RunContext) -> None:
        changepoints = sorted(ctx.inputs("drift.changepoint"), key=lambda n: (-float(n.payload["score"]), n.id))
        changes = ctx.inputs("change")
        asked = kept = refused = 0
        for changepoint in changepoints[: ctx.repo.limit("adr_max_changepoints", 4)]:
            items = sorted(ctx.board.get_many(changepoint.payload.get("items", [])),
                           key=lambda n: (-float(n.payload.get("magnitude", 0.0)), n.id))[:MAX_ITEMS]
            pack = [changepoint, *items, *changes_for(changepoint, changes)]
            key = input_key(ctx, pack)
            old = earlier(ctx, changepoint, key)
            if old:
                ctx.keep(old[0])
                kept += 1
                continue
            used_changes = pack[1 + len(items):]
            try:
                result = ctx.models.claude(
                    system=SYSTEM, user=json.dumps({"pack": [pack_entry(n) for n in pack]}, ensure_ascii=False),
                    schema=SCHEMA, fake=partial(_fake, changepoint, used_changes), max_tokens=3000)
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "adr", changepoint.summary)
                refused += 1
                continue
            asked += 1
            answer = result.data
            title = str(answer.get("title", ""))
            sources = [s for s in answer.get("sources") or [] if isinstance(s, str)]
            outside = sorted(set(sources) - {n.id for n in pack})
            if not sources or outside:
                reason = f"cites {outside[0]}, which is not in the evidence pack" if outside else "names no sources"
                ctx.reject("note", reason, "adr", title)
                refused += 1
                continue
            adr_id = "derived-" + content_hash(changepoint.id, 8)
            modules = sorted(changepoint.payload.get("modules", []))
            note = ctx.emit(
                ctx.note("adr", f"Derived decision (draft): {title}",
                         [subject("adr", adr_id), *(subject("module", m) for m in modules)],
                         {"adr_id": adr_id, "title": title, "origin": "derived", "adr_status": "proposed",
                          "date": changepoint.payload["window_to"], "context": answer.get("context"),
                          "decision": answer.get("decision"), "consequences": answer.get("consequences"),
                          "sources": sorted(set(sources)), "model": result.model, "changepoint": changepoint.id,
                          "input_key": key},
                         valid_from=changepoint.payload["window_to"], status="proposed"),
                sources=pack, pack=pack)
            if note is None:
                refused += 1
                continue
            for cited in sorted(set(sources)):
                ctx.relate(note, cited, "evidence")
        ctx.log(f"{asked} drafts written, {kept} kept from an earlier run, {refused} answers refused before the gate")
