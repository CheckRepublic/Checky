"""answer.agent: builds the view that answers a question.

The agent selects, it does not calculate. It names components, note ids and board queries.
The dashboard fetches every number, graph and line of code from the board. The answer is a
note with relations to everything it shows, so it goes stale when one of those notes is replaced.

Same input, for the rule that saves model calls on a rerun: the same question note, the same
version of the thinker, the same models, and every note the answer shows is still current. Such
an answer is kept and no model is asked. It may be an answer of an earlier run that a later answer
had replaced: when the notes it shows are current again, it is current again.
"""

from __future__ import annotations

import json
import re
from functools import cache
from typing import Any

from checky.board.gate import check_model_text, note_text
from checky.board.model import Note
from checky.board.relevance import relevance
from checky.kinds.stage2 import MetricValue
from checky.retrieve import find, in_scope, parse_scope
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers.model_support import input_key
from checky.views import (
    QUERY_GRAMMAR,
    CurrentNotes,
    catalogue_text,
    named_notes,
    queryable_kinds_text,
    validate_view,
)

INTENTS = {
    "briefing": "what matters now, without a narrower topic",
    "findings": "problems, risks or what to fix",
    "module": "one module or file: what it does, what it uses, who uses it",
    "drift": "what changed between two points in time",
    "decisions": "architecture decisions, rules and whether the code follows them",
    "history": "who changed what and when",
    "other": "none of the others",
}
PERSONAS = {
    "cto": "management: what to watch, and whether it gets better or worse",
    "developer": "works in the code: what is going on in one area",
    "newcomer": "new to the team: how the system hangs together",
    "architect": "owns the structure: where the code deviates from the decisions",
}
# the kinds an intent is about. Their newest notes join the candidates, so a question
# like "what should we fix first" finds the ranked findings without naming a word of them
INTENT_KINDS = {
    "briefing": ("briefing", "finding.ranked"),
    "findings": ("finding.ranked",),
    "drift": ("drift.item", "drift.changepoint"),
    "decisions": ("adr", "rule"),
    "history": ("drift.changepoint",),
}
REUSE_THRESHOLD = 0.8  # Jev's probability that an existing answer fits the new question
REUSE_CANDIDATES = 5
CANDIDATE_LIMIT = 40
SEED_LIMIT = 10  # of the candidates, how many may come from the kinds of the intent
MAX_BLOCKS = 6
ANSWER_SCHEMA = {
    "type": "object",
    "properties": {"view": {"type": "string"}},
    "required": ["view"],
    "additionalProperties": False,
}
FAKE_TITLES = {intent: f"View for a question about {intent}" for intent in INTENTS}


@cache
def system_prompt() -> str:
    metrics = sorted(set(re.findall(r"\b(?:module|repo|file)\.[a-z_0-9]+", MetricValue.__doc__ or "")))
    return f"""\
You build one view of a dashboard that explains a Git repository to its team.

The dashboard reads a blackboard of notes: observations from Git, the dependency graph, metrics,
findings, drift between two snapshots and architecture decisions. Every note has an id, a kind, a
level (0 observation, 1 model, 2 signal, 3 insight, 4 topic), a one-sentence summary and a payload.

You get a question, the persona who asks, and the candidate notes a search found for the question.
You answer with a view spec: which components show which notes and which board queries. The
dashboard then fetches every number, graph and line of code from the board itself. So the view
cannot state a wrong fact, and you never have to write one down.

## Output

A JSON object with the single field "view". Its value is the view spec as JSON text:
{{"title": "...", "blocks": [block, ...]}}
A block is an object with "component" and the props of that component. Blocks may nest through
Stack and Tabs, at most three levels deep.

## Components

{catalogue_text()}

## Queries

{QUERY_GRAMMAR}

## Kinds a query can read, with their payload fields

{queryable_kinds_text()}

## Metric names (payload field "metric" of the kind metric.value)

{", ".join(metrics)}

## Rules

- Choose components, note ids and queries. Never compute a number and never state one yourself, not
  in the title either. The components show the numbers. A Text or a MascotCallout may repeat a number
  only when a note it lists contains exactly that number.
- Use only note ids from the candidate list. Module names, snapshot labels and pair labels come from
  the input too. Do not invent any of them.
- A back-ticked name, a pull request number or a commit hash in the title or in a text must occur in
  the notes: in the candidates for the title, in the listed notes for a text.
- The candidates come from all snapshots. "frame" says which one a note belongs to, and "snapshots"
  lists them from the oldest to the latest. Show the latest snapshot, unless the question is about
  the past or about a change. When the input has "as_of", show nothing that is later: take the
  candidates as they are, and give every query a "to" bound.
- At most {MAX_BLOCKS} blocks on the top level. Fewer are better when they answer the question.
- Prefer FindingList, GraphFocus, AdrTimeline and CodeExcerpt when they fit the question. Use the
  generic components for everything else.
- Put one MascotCallout on the single most important note of the view.
- For the persona "newcomer", start with the ModuleMap.
- When the candidates do not answer the question, say so in one Text block. Do not fill the view
  with notes that are beside the point.
"""


class AnswerAgent(Thinker):
    id = "answer.agent"
    version = "1.0.0"
    type = "llm"
    level = 4
    stage = 4
    frame = "repo"
    # The agent finds its notes through retrieval, not through these inputs. The optional kinds
    # are the ends of the catalogue: they place the agent behind every other thinker in a run,
    # and a change in them makes it run again, so stale answers are rebuilt.
    consumes = needs("question") + optional(
        "briefing", "topic", "cohort.report", "finding.ranked", "judgment", "drift.item", "drift.verdict",
        "drift.changepoint", "adr", "rule",
    )
    produces = ("answer",)
    trigger = "on_question"
    budget_tokens = 200000

    def fingerprint(self, ctx: RunContext) -> Any:
        """The replaced notes that answers to these questions have shown.

        An answer may show notes of any kind, also of kinds that are no input of the agent. When
        such a note is replaced, the input notes are the same and the answer is stale all the same.
        Old answers count too, so the relations are read with their history. This value changes
        when a shown note is replaced and does not change through the agent's own run: one question
        or one replaced note causes one run. When the replaced notes come back, the value is the one
        of an earlier run, and the runner selects that run with its answers again.
        """
        answers = _Answers(ctx.board, self.id)
        replaced = {i for q in ctx.inputs("question") for a in answers.ever(q.id) for i in answers.stale(a)}
        return sorted(replaced)

    def run(self, ctx: RunContext) -> None:
        answers = _Answers(ctx.board, self.id)
        open_questions = []
        for question in ctx.inputs("question"):
            # the current answer first, then the ones a later answer replaced
            written = sorted(answers.ever(question.id), key=lambda a: (a.id not in answers.own, a.id))
            fresh = next((a for a in written if _same_input(ctx, a) and not answers.stale(a)), None)
            if fresh:
                ctx.keep(fresh)
            else:
                open_questions.append(question)
        # newest first: when the token budget ends, the question just asked has its answer
        for question in sorted(open_questions, key=lambda n: (n.valid_from, n.id), reverse=True):
            self._answer(ctx, answers, question)

    def _answer(self, ctx: RunContext, answers: _Answers, question: Note) -> None:
        asked = question.payload
        text = asked.get("text") or _implicit_question(ctx, asked.get("persona") or "")
        similar = [
            a for a in ctx.board.search(text, limit=50, kinds=["answer"])
            if a.id in answers.own and a.payload["question"] != question.id and _same_input(ctx, a)
            and not answers.stale(a)
        ][:REUSE_CANDIDATES]
        intent, persona, reused = _route(ctx, asked, text, similar)
        if reused is not None:
            shown = answers.shown(reused)
            self._emit(ctx, question, text, reused.payload["title"], reused.payload["blocks"], persona, intent,
                       "reused", shown, [*shown, reused])
            return

        candidates = _candidates(ctx, text, asked, intent)
        by_id = {c.id: c for c in candidates}
        user = _user_message(ctx, text, persona, asked, intent, candidates)
        prompt, spec, errors, model = user, None, [], ""
        for _attempt in range(2):  # the request and one retry with the list of errors
            result = ctx.models.claude(system=system_prompt(), user=prompt, schema=ANSWER_SCHEMA, max_tokens=4000,
                                       fake=lambda: fake_view(ctx, text, intent, candidates))
            model = result.model
            spec, errors = _read_view(ctx, result.data, by_id)
            if not errors:
                break
            last = result.data.get("view")
            prompt = (f"{user}\n\nYour last view was refused. Correct these errors and return the whole view again:\n"
                      + "\n".join(f"- {e}" for e in errors)
                      + f"\n\nYour last view:\n{last if isinstance(last, str) else json.dumps(last)}")
        if errors:
            ctx.reject("answer", "the view spec failed the check twice: " + "; ".join(errors)[:1500], "answer",
                       f"Question: {text}")
            return
        shown = [by_id[i] for i in named_notes(spec)]
        self._emit(ctx, question, text, spec["title"], spec["blocks"], persona, intent, model, shown, candidates)

    def _emit(self, ctx: RunContext, question: Note, text: str, title: str, blocks: list[dict[str, Any]],
              persona: str, intent: str, model: str, shown: list[Note], pack: list[Note]) -> None:
        payload = {"question": question.id, "title": title, "blocks": blocks, "persona": persona, "intent": intent,
                   "model": model, "input_key": input_key(ctx, [question])}
        # the summary carries the question, so the full-text search finds the answer for a similar question
        summary = f'Answer to "{text[:160]}": {title}'
        note = ctx.emit(ctx.note("answer", summary, question.subject, payload, valid_from=question.valid_from),
                        sources=[question, *shown], pack=pack)
        if note is None:
            return
        ctx.relate(note, question, "answers")
        for target in shown:
            ctx.relate(note, target, "relates_to")


def _same_input(ctx: RunContext, answer: Note) -> bool:
    """True when this version of the thinker wrote the answer with the models in use now.
    An answer of the fake gateway is not kept or reused in a live run, and the other way round."""
    return answer.payload.get("input_key") == input_key(ctx, [answer.payload["question"]])


class _Answers:
    """The answers of this thinker, and whether what they show is still current."""

    def __init__(self, board: Any, thinker_id: str):
        self.board, self.thinker_id = board, thinker_id
        self.current = CurrentNotes(board)
        self.own = {n.id: n for n in board.notes("answer") if n.thinker == thinker_id}  # the current ones

    def ever(self, question_id: str) -> list[Note]:
        """Every answer to a question, also the ones a later answer replaced."""
        relations = self.board.incoming(question_id, "answers", current_only=False)
        return [a for a in self.board.get_many(r.src for r in relations) if a.thinker == self.thinker_id]

    def shown(self, answer: Note) -> list[Note]:
        """The notes an answer names. They follow from its blocks, so the relations of a replaced
        run say the same as those of the current one."""
        relations = self.board.outgoing(answer.id, "relates_to", current_only=False)
        return self.board.get_many(r.dst for r in relations)

    def stale(self, answer: Note) -> list[str]:
        """Ids of the shown notes that are not current any more. Empty: the answer is fresh."""
        return [n.id for n in self.shown(answer) if not self.current(n)]


def _implicit_question(ctx: RunContext, persona: str) -> str:
    """A question without text is the standing question of its persona."""
    notes = ctx.board.notes("persona", subject=("persona", persona)) if persona else []
    return notes[0].payload["implicit_question"] if notes else "What matters in this repository now?"


def _route(ctx: RunContext, asked: dict[str, Any], text: str, similar: list[Note]) -> tuple[str, str, Note | None]:
    """One call to Jev: the intent, the persona when the question has none, and whether an existing
    answer already fits. Returns (intent, persona, answer to reuse or None)."""
    mine = {"text": text, "persona": asked.get("persona") or "", "scope": asked.get("scope") or "",
            "as_of": asked.get("as_of")}
    existing = []
    for answer in similar:
        earlier = ctx.board.get(answer.payload["question"])
        existing.append({"title": answer.payload["title"], "persona": answer.payload.get("persona", ""),
                         "text": earlier.payload.get("text") if earlier else None,
                         "scope": earlier.payload.get("scope", "") if earlier else "",
                         "as_of": earlier.payload.get("as_of") if earlier else None})
    questions: dict[str, dict[str, Any]] = {
        "intent": {"type": "choice", "instructions": "What is the question about?", "criteria": INTENTS}
    }
    if not mine["persona"]:
        questions["persona"] = {"type": "choice", "instructions": "Which reader is most likely to ask this question?",
                                "criteria": PERSONAS}
    for index in range(len(existing)):
        questions[f"reuse_{index}"] = {
            "type": "noul",
            "instructions": f"Does existing_answers[{index}] already answer the new question?",
            "criteria": {"true": "It was built for a question with the same meaning, scope and point in time.",
                         "false": "The new question asks for something else, or for another scope or time."},
        }
    state = {"question": mine, "existing_answers": existing}
    data = ctx.models.jev(state=state, questions=questions, fake=lambda: fake_routing(mine, existing, questions)).data

    def choice(name: str, options: dict[str, str], default: str) -> str:
        value = (data.get(name) or {}).get("choice")
        return value if value in options else default

    def noul(index: int) -> float:
        value = (data.get(f"reuse_{index}") or {}).get("noul")
        return float(value) if isinstance(value, int | float) else 0.0

    best = max(range(len(similar)), key=lambda i: (noul(i), -i), default=None)
    reused = similar[best] if best is not None and noul(best) > REUSE_THRESHOLD else None
    return choice("intent", INTENTS, "other"), mine["persona"] or choice("persona", PERSONAS, "cto"), reused


def _newest_by_rank(notes: list[Note]) -> list[Note]:
    """Newest snapshot first, inside it by rank (where the kind has one), then id."""
    by_rank = sorted(notes, key=lambda n: (n.payload.get("rank") or 0, n.id))
    return sorted(by_rank, key=lambda n: n.valid_from, reverse=True)


def _candidates(ctx: RunContext, text: str, asked: dict[str, Any], intent: str) -> list[Note]:
    scope, as_of = asked.get("scope") or None, asked.get("as_of")
    seeds = [n for kind in INTENT_KINDS.get(intent, ()) for n in ctx.board.notes(kind)
             if in_scope(n, parse_scope(scope)) and relevance(n, as_of or n.valid_from) > 0]
    seeds = _newest_by_rank(seeds)[:SEED_LIMIT]
    found = find(ctx.board, text, scope=scope, as_of=as_of, limit=CANDIDATE_LIMIT - len(seeds))
    known = {n.id for n in found}
    return found + [n for n in seeds if n.id not in known]


def _user_message(ctx: RunContext, text: str, persona: str, asked: dict[str, Any], intent: str,
                  candidates: list[Note]) -> str:
    labels = {f.key: f.label for f in ctx.frames}
    return json.dumps({
        "question": text,
        "persona": persona,
        "scope": asked.get("scope") or "",
        "as_of": asked.get("as_of"),
        "intent": intent,
        "snapshots": [f.label for f in ctx.frames if f.type == "snapshot"],  # oldest first
        "pairs": [f.label for f in ctx.frames if f.type == "pair"],
        "candidates": [{"id": c.id, "kind": c.kind, "level": c.level, "frame": labels.get(c.frame, c.frame),
                        "summary": c.summary, "subject": [f"{s['type']}:{s['ref']}" for s in c.subject]}
                       for c in candidates],
    }, ensure_ascii=False, indent=1)


def _read_view(ctx: RunContext, data: dict[str, Any], candidates: dict[str, Note]) -> tuple[Any, list[str]]:
    """Parse and check what the model returned. Returns (spec, errors)."""
    spec = data.get("view")
    if isinstance(spec, str):
        try:
            spec = json.loads(spec)
        except ValueError as err:
            return None, [f"the view is not valid JSON: {err}"]
    errors = validate_view(spec, ctx.board, ctx.frames)
    if not isinstance(spec, dict) or not isinstance(spec.get("blocks"), list) or not isinstance(spec.get("title"), str):
        return spec, errors
    errors += [f"note {i} is not in the candidate list" for i in named_notes(spec) if i not in candidates]
    if not 1 <= len(spec["blocks"]) <= MAX_BLOCKS:
        errors.append(f"the view needs 1 to {MAX_BLOCKS} blocks on the top level")
    reason = check_model_text([spec["title"]], "\n".join(note_text(c) for c in candidates.values()))
    if reason:
        errors.append(f"title: {reason}")
    return spec, errors


# ---- deterministic answers for tests and runs without a key ----


def fake_routing(mine: dict[str, Any], existing: list[dict[str, Any]],
                 questions: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Routing by key words. An existing answer fits when text, persona, scope and time are the same."""
    words = set(re.findall(r"[a-z]+", mine["text"].lower()))

    def first(rules: list[tuple[str, set[str]]], default: str) -> str:
        return next((name for name, keys in rules if words & keys), default)

    intent = first([
        ("drift", {"drift", "drifted", "changed", "since", "before", "after"}),
        ("decisions", {"adr", "adrs", "decision", "decisions", "rule", "rules", "deviate", "deviates"}),
        ("history", {"who", "when", "history", "author", "authors"}),
        ("findings", {"fix", "wrong", "problem", "problems", "risk", "risks", "finding", "findings", "cycle",
                      "cycles", "hotspot", "hotspots", "watch"}),
        ("module", {"module", "modules", "file", "depend", "depends", "uses"}),
    ], "briefing" if "matters" in words else "other")
    persona = first([
        ("newcomer", {"overview", "together", "structure", "start"}),
        ("architect", {"adr", "adrs", "decision", "decisions", "rule", "rules", "deviate", "deviates"}),
        ("developer", {"my", "module", "file", "code"}),
    ], "cto")

    def normal(value: str | None) -> str:
        return " ".join((value or "").lower().split())

    out: dict[str, dict[str, Any]] = {"intent": {"choice": intent, "confidence": 1.0}}
    if "persona" in questions:
        out["persona"] = {"choice": persona, "confidence": 1.0}
    for index, other in enumerate(existing):
        same = (normal(other["text"]) == normal(mine["text"]) and other["scope"] == mine["scope"]
                and other["as_of"] == mine["as_of"] and mine["persona"] in ("", other["persona"]))
        out[f"reuse_{index}"] = {"noul": 1.0 if same else 0.0}
    return out


def fake_view(ctx: RunContext, text: str, intent: str, candidates: list[Note]) -> dict[str, Any]:
    """The ranked findings of the newest snapshot among the candidates, the instability of the modules,
    and a text without a number."""
    blocks: list[dict[str, Any]] = []
    ranked = _newest_by_rank([c for c in candidates if c.kind == "finding.ranked"])
    ranked = [n for n in ranked if n.valid_from == ranked[0].valid_from][:5]
    if ranked:
        blocks.append({"component": "FindingList", "notes": [n.id for n in ranked]})
    if any(n.payload.get("metric") == "module.instability" for n in ctx.board.notes("metric.value")):
        blocks.append({"component": "Table", "columns": ["subject.ref", "value"],
                       "query": {"kind": "metric.value", "where": {"metric": "module.instability"}}})
    if candidates:
        blocks.append({"component": "Text", "notes": [c.id for c in candidates[:3]],
                       "text": "These notes match the question. Open one to see what it was derived from."})
    else:
        blocks.append({"component": "Text", "text": "No note on the board matches this question."})
    title = " ".join(text.replace("`", "").replace("#", "").split())[:80]
    if not title or check_model_text([title], "\n".join(note_text(c) for c in candidates)):
        title = FAKE_TITLES[intent]
    return {"view": json.dumps({"title": title, "blocks": blocks}, sort_keys=True)}
