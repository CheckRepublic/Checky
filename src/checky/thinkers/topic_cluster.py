"""topic.cluster: groups the judgments and decisions of a snapshot under a few headings.

One call per snapshot. The model gets every judgment (id, verdict, claim, modules) and every
decision (id, title, decision, origin, modules) and returns at most six topics. Each topic names
its members by note id. The answer schema of the call lists the ids of the pack as the only values
of ``members``, at least one, so a topic cannot name another note (docs/adr/0186). Before the topics
are emitted the thinker runs the check of the write gate on title and description
(``check_references``), and one more: a file with a line, a file path or a name that only code has
("InvoiceMailer", "send_invoice", "send()") must come from the pack, also without back-ticks
(``check_code_mentions``, docs/adr/0181). When a check fails the model is asked once more with the
reasons. A topic that fails again, or has an unknown dimension, is recorded as refused.

On a snapshot that is not the newest, decisions dated after the snapshot are left out of the pack.
Decisions are an optional input: a repository without any decision has topics of its judgments alone.

Same input (the model is not asked again): the judgments and decisions of the pack are unchanged,
and the thinker has the same version and the same models.
"""

from __future__ import annotations

import json
from datetime import datetime
from functools import partial
from typing import Any

from checky.board.gate import check_code_mentions, check_references, pack_refs
from checky.board.model import Note, subject
from checky.llm.gateway import ModelRefused
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers.model_support import (
    ask_checked,
    compact,
    earlier,
    id_enum,
    in_model_snapshots,
    input_key,
    module_refs,
)

MAX_TOPICS = 6
DIMENSIONS = ("architecture", "change_risk", "testing", "security", "decisions")

SYSTEM = """You group insights about a codebase into topics for a reader who wants an overview.
You get a JSON list of notes: judgments of findings (with a claim and the modules they are about) and
architecture decisions. The list is all you know.

A topic is useful when it tells the reader what to do or to watch, not when it only names a category:
- At most 6 topics, fewer when the notes are few. Notes that have one cause or one remedy in common go into
  the same topic. A topic has at least one member, and a note may be a member of one topic only.
- "title" is a short heading that names the subject, for example the module or the kind of risk.
- "description" is exactly two sentences: what the members have in common, and what follows from it.
- "dimension" is one of: architecture, change_risk, testing, security, decisions.
- "members" lists the ids of the notes of the topic.

Rules. A program checks them, and a topic that breaks one is discarded:
- Name modules and kinds of problems, not code. Name no file, line, class or function, unless it is spelled
  exactly so in the list. Back-ticks are only for such a name. Put nothing else in back-ticks.
- Cite no pull request number and no commit hash that is not in the list.
- Numbers: copy them from the list as they stand. Do not count or compute new ones.

Say only what the notes say:
- Keep apart what the notes keep apart. Two cycles are two cycles, also when both are members of one topic:
  do not write that they form one cycle or that their modules reach each other.
- Add no word of degree that no note has, such as "nearly every", "most", "all" or "the largest".
- A decision with the origin "derived" is a draft written from the history. Call it a draft decision, and do
  not write that the team decided it."""

RETRY_ADVICE = ("Name modules, not code: no file, line, class or function that is not spelled so in the list. Use "
                "back-ticks only for names of the list, and cite no pull request or commit that is not in it. Change "
                "nothing else without need.")


def _later(when: str, snapshot: str) -> bool:
    """True when a decision dated ``when`` came after the snapshot. A date without a time counts by the day,
    a full timestamp by the instant: two snapshots of one day may lie minutes apart."""
    if len(when) <= 10:
        return when > snapshot[:10]
    try:
        return datetime.fromisoformat(when.replace("Z", "+00:00")) > datetime.fromisoformat(snapshot.replace("Z", "+00:00"))
    except (ValueError, TypeError):  # a time without a zone against one with a zone, or no date at all: by the day
        return when[:10] > snapshot[:10]


def answer_schema(pack: list[Note]) -> dict[str, Any]:
    """The answer schema of one call. A member can only be the id of a note of this pack."""
    return {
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
                        "members": {"type": "array", "minItems": 1, "items": id_enum(pack)},
                        "dimension": {"type": "string", "enum": list(DIMENSIONS)},
                    },
                },
            },
        },
    }


def read_topics(answer: dict[str, Any]) -> list[dict[str, Any]]:
    topics = answer.get("topics")
    return [t for t in (topics if isinstance(topics, list) else []) if isinstance(t, dict)][:MAX_TOPICS]


def read_members(topic: dict[str, Any]) -> list[str]:
    return sorted({m for m in topic.get("members") or [] if isinstance(m, str)})


def topic_problem(pack: list[Note], topic: dict[str, Any]) -> str | None:
    """Why this topic cannot become a note, or None. The checks of the write gate, and code citations in prose."""
    members = read_members(topic)
    if not members:
        return "the topic has no members"
    outside = sorted(set(members) - {n.id for n in pack})
    if outside:
        return f"member {outside[0]} is not in the evidence pack"
    if topic.get("dimension") not in DIMENSIONS:
        return "unknown dimension"
    refs, texts = pack_refs(pack), [str(topic.get("title") or ""), str(topic.get("description") or "")]
    return check_references(texts, refs) or check_code_mentions(texts, refs)


def answer_problem(pack: list[Note], answer: dict[str, Any]) -> str | None:
    """The problems of all topics of an answer as one text, or None."""
    problems = [f"topic \"{str(t.get('title', ''))[:80]}\": {problem}"
                for t in read_topics(answer) if (problem := topic_problem(pack, t))]
    return "; ".join(problems) or None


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
    version = "1.3.0"
    type = "llm"
    level = 4
    stage = 5
    frame = "snapshot"
    # A repository without any decision, documented or derived, still has topics of its judgments (docs/adr/0195).
    consumes = needs("judgment") + optional("adr")
    produces = ("topic",)
    budget_tokens = 100_000
    model_use = (
        "Groups the judgments and decisions of a snapshot under at most six named headings. Grouping free "
        "text by meaning has no fixed rule."
    )

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"snapshots": ctx.repo.limit("model_snapshots", ["head"])}

    def run(self, ctx: RunContext) -> None:
        if not in_model_snapshots(ctx):
            return
        judgments = [n for n in ctx.inputs("judgment") if n.frame == ctx.frame.key]
        if len(judgments) < 2:
            return
        decisions = ctx.inputs("adr")
        snapshots = sorted((f for f in ctx.frames if f.type == "snapshot"), key=lambda f: f.date)
        if snapshots and ctx.frame.key != snapshots[-1].key and ctx.frame.date:
            # an earlier snapshot: a decision taken later cannot be part of its picture
            decisions = [d for d in decisions if not _later(d.payload.get("date") or d.valid_from, ctx.frame.date)]
        pack = [*judgments, *decisions]
        by_id = {n.id: n for n in pack}
        key = input_key(ctx, pack)
        old = {n.id: n for member in pack for n in earlier(ctx, member, key)}
        if old:
            for note_id in sorted(old):
                ctx.keep(old[note_id])
            ctx.log(f"{len(old)} topics kept from an earlier run")
            return
        user = json.dumps({"notes": entries(judgments, decisions)}, ensure_ascii=False)
        fake = partial(_fake, judgments, decisions)
        try:
            result, _problem = ask_checked(partial(self._ask, ctx, user, answer_schema(pack), fake),
                                           partial(answer_problem, pack), RETRY_ADVICE)
        except ModelRefused as err:
            ctx.reject("answer", str(err), "topic")
            return
        written = refused = 0
        for topic in read_topics(result.data):
            title = str(topic.get("title", ""))
            problem = topic_problem(pack, topic)
            if problem:  # the other topics of the answer stay
                ctx.reject("note", f"refused after one more request: {problem}", "topic", title)
                refused += 1
                continue
            members = read_members(topic)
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

    @staticmethod
    def _ask(ctx: RunContext, user: str, schema: dict[str, Any], fake: Any, extra: str) -> Any:
        return ctx.models.claude(system=SYSTEM, user=user + extra, schema=schema, fake=fake, max_tokens=8000)
