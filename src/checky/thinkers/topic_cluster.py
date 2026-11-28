"""topic.cluster: groups the judgments and decisions of a snapshot under a few headings.

One call per snapshot. The model gets every judgment (id, verdict, claim, modules) and every
decision (id, title, decision, origin, modules) and returns at most six topics. Each topic names
its members by note id. The thinker refuses a topic with a member outside the pack or with an
unknown dimension. The write gate checks title and description like every model text, and the
members against the pack.

Same input (the model is not asked again): the judgments and decisions of the pack are unchanged,
and the thinker has the same version and the same models.
"""

from __future__ import annotations

import json
from functools import partial
from typing import Any

from checky.board.model import Note, subject
from checky.llm.gateway import ModelRefused
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers.model_support import compact, earlier, in_model_snapshots, input_key, module_refs

MAX_TOPICS = 6
DIMENSIONS = ("architecture", "change_risk", "testing", "security", "decisions")

SYSTEM = """You group insights about a codebase into topics for a reader who wants an overview.
You get a JSON list of notes: judgments of findings (with a claim and the modules they are about) and
architecture decisions. The list is all you know.

Rules:
- At most 6 topics. A topic has at least one member. Notes that belong together go into the same topic.
- "members" lists note ids from the list, nothing else.
- "title" is a short heading. "description" is exactly two sentences and says what the members have in common.
- Name no file, symbol, pull request or commit that is not in the list.
- "dimension" is one of: architecture, change_risk, testing, security, decisions."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["topics"],
    "properties": {
        "topics": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["title", "description", "members", "dimension"],
                "properties": {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "members": {"type": "array", "items": {"type": "string"}},
                    "dimension": {"type": "string", "enum": list(DIMENSIONS)},
                },
            },
        },
    },
}


def entries(judgments: list[Note], decisions: list[Note]) -> list[dict[str, Any]]:
    """What the model reads: one short entry per judgment and per decision."""
    out = [{"id": j.id, "kind": j.kind, "verdict": j.payload["verdict"], "claim": j.payload["claim"],
            "modules": module_refs(j)} for j in judgments]
    out += [{"id": d.id, "kind": d.kind, "title": d.payload["title"], "decision": d.payload.get("decision", ""),
             "origin": d.payload["origin"], "modules": module_refs(d)} for d in decisions]
    return [compact(entry) for entry in out]


def _fake(judgments: list[Note], decisions: list[Note]) -> dict[str, Any]:
    groups: dict[str, list[str]] = {}
    for judgment in judgments:
        groups.setdefault((module_refs(judgment) or ["the repository"])[0], []).append(judgment.id)
    largest = sorted(groups.items(), key=lambda g: (-len(g[1]), g[0]))[: MAX_TOPICS - 1]
    topics = [{"title": f"Findings in {name}", "members": members, "dimension": "architecture",
               "description": f"These judgments are about {name}. Read them together before you change it."}
              for name, members in largest]
    if decisions:
        topics.append({"title": "Architecture decisions", "members": [d.id for d in decisions[:20]],
                       "dimension": "decisions",
                       "description": "These are the decisions on the board. Some are drafts derived from history."})
    return {"topics": topics}


class TopicCluster(Thinker):
    id = "topic.cluster"
    version = "1.0.0"
    type = "llm"
    level = 4
    stage = 5
    frame = "snapshot"
    consumes = needs("judgment", "adr")
    produces = ("topic",)
    budget_tokens = 100_000

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"snapshots": ctx.repo.limit("model_snapshots", ["head"])}

    def run(self, ctx: RunContext) -> None:
        if not in_model_snapshots(ctx):
            return
        judgments = [n for n in ctx.inputs("judgment") if n.frame == ctx.frame.key]
        if len(judgments) < 2:
            return
        decisions = ctx.inputs("adr")
        pack = [*judgments, *decisions]
        by_id = {n.id: n for n in pack}
        key = input_key(ctx, pack)
        old = {n.id: n for member in pack for n in earlier(ctx, member, key)}
        if old:
            for note_id in sorted(old):
                ctx.keep(old[note_id])
            ctx.log(f"{len(old)} topics kept from an earlier run")
            return
        try:
            result = ctx.models.claude(
                system=SYSTEM, user=json.dumps({"notes": entries(judgments, decisions)}, ensure_ascii=False),
                schema=SCHEMA, fake=partial(_fake, judgments, decisions), max_tokens=3000)
        except ModelRefused as err:
            ctx.reject("answer", str(err), "topic")
            return
        written = refused = 0
        topics = result.data.get("topics")
        for topic in [t for t in (topics if isinstance(topics, list) else []) if isinstance(t, dict)][:MAX_TOPICS]:
            title = str(topic.get("title", ""))
            members = sorted({m for m in topic.get("members") or [] if isinstance(m, str)})
            outside = [m for m in members if m not in by_id]
            if not members or outside or topic.get("dimension") not in DIMENSIONS:
                reason = (f"member {outside[0]} is not in the pack" if outside
                          else "the topic has no members" if not members else "unknown dimension")
                ctx.reject("note", reason, "topic", title)
                refused += 1
                continue
            modules = sorted({m for member in members for m in module_refs(by_id[member])})
            note = ctx.emit(
                ctx.note("topic", f"Topic: {title}",
                         [subject("module", m) for m in modules] or [subject("repo", ctx.repo.name)],
                         {"title": title, "description": topic.get("description"), "members": members,
                          "dimension": topic["dimension"], "model": result.model, "input_key": key}),
                sources=members, pack=pack)
            if note is None:
                refused += 1
                continue
            written += 1
            for member in members:
                ctx.relate(note, member, "relates_to")
        ctx.log(f"{written} topics written, {refused} refused before the gate")
