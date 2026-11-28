"""adr.retro: writes the draft of an architecture decision for a time window with a large restructuring.

Nobody wrote the decision down when it was made. For the changepoints with the highest score a
model reads the drift items of the window and the changes merged in it, and writes what the team
seems to have decided: title, context, decision, consequences, sources.

The result is a reasoned guess. It has origin "derived" and status "proposed". A derived decision
never causes a rule violation. Only a documented decision, or a derived one that a human confirmed,
may do that. Drift against a derived decision stays visible as a weaker signal (see classify.drift).

A draft can name only notes of its pack as sources: the answer schema of each call lists the ids of
that pack as the only values of ``sources``, at least one (docs/adr/0186). The request lists the pull
request and issue numbers of the pack. Before a draft is emitted the thinker runs the check of the
write gate on its text (``check_references``): every pull request, issue, commit and back-ticked name
must be in the pack, by type. When a check fails the model is asked once more with the reason. When the
second answer fails too, it is recorded as refused. A refused call costs only its own changepoint.

Same input (the model is not asked again): the changepoint, its drift items and the changes of the
pack are unchanged, and the thinker has the same version and the same models.

Changepoints are found over all steps of the history, so they sit in the repo frame. The thinker
runs once per repo and reads all current changepoints.
"""

from __future__ import annotations

import json
from functools import partial
from typing import Any

from checky.board.gate import check_code_mentions, check_references
from checky.board.model import Note, content_hash, subject
from checky.llm.gateway import ModelRefused
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers.model_support import (
    ask_checked,
    earlier,
    id_enum,
    input_key,
    pack_entry,
    pull_requests,
)

MAX_ITEMS = 20  # drift items per changepoint
MAX_CHANGES = 8

TEXT_FIELDS = ("title", "context", "decision", "consequences")

SYSTEM = """You write the draft of an architecture decision record for a codebase, after the fact.
You get an evidence pack: a JSON list of notes, each with id, kind, summary and payload. It holds one
changepoint (a time window in which the module structure changed a lot), the measured differences and the
changes merged in that window. The pack is all you know.

The draft is a reasoned guess, and a reader must see that:
- "decision" starts with "The changes suggest that the team decided ..." and says what was decided about the
  structure: which modules were split, merged, moved or connected.
- "context" says what the measured differences show. "consequences" says what follows for later changes.
- State a reason only when a change in the pack states it, and name that change. Invent no motive.
- Two to four sentences each for context, decision and consequences. "title" is a short phrase.

Rules. A program checks them, and an answer that breaks one is discarded:
- Pull requests and issues: cite only numbers from "pull_requests" and "issues" in the request. Write a pull
  request as "PR #123" and an issue as "issue #123". A number that stands in a title is no pull request of its
  own. When both lists are empty, cite no number.
- Names: name only modules, files and classes that occur in the pack, spelled exactly as there. Back-ticks
  are only for such a name. Put nothing else in back-ticks. Cite no commit hash that is not in the pack.
- Numbers: copy measurements from the pack as they stand. Do not compute new ones.
- "sources" lists the ids of the pack notes the draft rests on: the changepoint and the changes and
  differences you used."""

RETRY_ADVICE = ("Cite a pull request only when its number is in \"pull_requests\", an issue only when its number is in "
                "\"issues\". Use back-ticks only for names that occur in the pack. Change nothing else without need.")


def answer_schema(pack: list[Note]) -> dict[str, Any]:
    """The answer schema of one call. A source can only be the id of a note of this pack."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["title", "context", "decision", "consequences", "sources"],
        "properties": {
            "title": {"type": "string"},
            "context": {"type": "string"},
            "decision": {"type": "string"},
            "consequences": {"type": "string"},
            "sources": {"type": "array", "minItems": 1, "items": id_enum(pack)},
        },
    }


def read_sources(answer: dict[str, Any]) -> list[str]:
    return sorted({s for s in answer.get("sources") or [] if isinstance(s, str)})


def issues(pack: list[Note]) -> list[str]:
    """The issue numbers the changes of a pack link, as "#123", sorted by number."""
    numbers = {int(i) for n in pack if n.kind == "change" for i in n.payload.get("issue_numbers") or []}
    return [f"#{number}" for number in sorted(numbers)]


def answer_problem(pack: list[Note], answer: dict[str, Any]) -> str | None:
    """Why this answer cannot become a draft, or None. The last step is the check of the write gate."""
    sources = read_sources(answer)
    if not sources:
        return "the answer names no sources"
    outside = sorted(set(sources) - {n.id for n in pack})
    if outside:
        return f"cited note {outside[0]} is not in the evidence pack"
    texts = [str(answer.get(field) or "") for field in TEXT_FIELDS]
    return check_references(texts, pack) or check_code_mentions(texts, pack)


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
    version = "1.2.0"
    type = "llm"
    level = 3
    stage = 3
    frame = "repo"
    consumes = needs("drift.changepoint", "change")
    produces = ("adr",)
    budget_tokens = 200_000
    model_use = (
        "Drafts the architecture decision nobody wrote down behind a large restructuring, from the pull "
        "requests of that time. What the team wanted is only in those texts, and a rule cannot read them."
    )

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"max_changepoints": ctx.repo.limit("adr_max_changepoints", 4)}

    def run(self, ctx: RunContext) -> None:
        changepoints = sorted(ctx.inputs("drift.changepoint"), key=lambda n: (-float(n.payload["score"]), n.id))
        changes = ctx.inputs("change")
        asked = kept = refused = 0
        pending = []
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
            pending.append((changepoint, pack, key, pack[1 + len(items):]))
        for changepoint, pack, key, used_changes in pending:
            user = json.dumps({"pack": [pack_entry(n) for n in pack], "pull_requests": pull_requests(pack),
                               "issues": issues(pack)}, ensure_ascii=False)
            ask = partial(self._ask, ctx, user, answer_schema(pack), partial(_fake, changepoint, used_changes))
            try:
                result, problem = ask_checked(ask, partial(answer_problem, pack), RETRY_ADVICE)
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "adr", changepoint.summary)
                refused += 1
                continue
            asked += 1
            answer = result.data
            title = str(answer.get("title", ""))
            if problem:
                ctx.reject("note", f"refused after one more request: {problem}", "adr", title)
                refused += 1
                continue
            sources = read_sources(answer)
            adr_id = "derived-" + content_hash(changepoint.id, 8)
            modules = sorted(changepoint.payload.get("modules", []))
            note = ctx.emit(
                ctx.note("adr", f"Derived decision (draft): {title}",
                         [subject("adr", adr_id), *(subject("module", m) for m in modules)],
                         {"adr_id": adr_id, "title": title, "origin": "derived", "adr_status": "proposed",
                          "date": changepoint.payload["window_to"], "context": answer.get("context"),
                          "decision": answer.get("decision"), "consequences": answer.get("consequences"),
                          "sources": sources, "model": result.model, "changepoint": changepoint.id,
                          "input_key": key},
                         valid_from=changepoint.payload["window_to"], status="proposed"),
                sources=pack, pack=pack)
            if note is None:
                refused += 1
                continue
            for cited in sources:
                ctx.relate(note, cited, "evidence")
        ctx.log(f"{asked} drafts written, {kept} kept from an earlier run, {refused} answers refused before the gate")

    @staticmethod
    def _ask(ctx: RunContext, user: str, schema: dict[str, Any], fake: Any, extra: str) -> Any:
        return ctx.models.claude(system=SYSTEM, user=user + extra, schema=schema, fake=fake, max_tokens=8000)
