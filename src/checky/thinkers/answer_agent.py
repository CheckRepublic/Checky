"""answer.agent: builds the view that answers a question.

The agent selects, it does not calculate. It names components, note ids and board queries.
The dashboard fetches every number, graph and line of code from the board. The answer is a
note with relations to everything it shows, so it goes stale when one of those notes is replaced.

Same input, for the rule that saves model calls on a rerun: the same question note, the same
version of the thinker, the same models, and every note the answer shows is still current. Such
an answer is kept and no model is asked. It may be an answer of an earlier run that a later answer
had replaced: when the notes it shows are current again, it is current again.

A question that gets no answer (a model refused, or the view failed the check twice) gets an answer
note without blocks and with ``payload.error``. It is derived from the question and the candidates,
and it follows the same rule: it is kept, and nothing is asked again, until the models, the version or
one of these candidates change (docs/adr/0182). One refusal costs only its own question: the others
are still answered. ``ModelUnavailable`` and ``BudgetExceeded`` pass to the runner, after the answers
written so far.

The scope and the cutoff (``as_of``) of a question bind the final view, also a reused one: they are
written into every query, and a block that names a note outside them is refused (docs/adr/0183).

``checky ask`` runs the agent for its own question only (the setting ``ask_question``). It keeps the other
answers as they are and leaves the rest to the analysis, so several questions can be answered at once, each
in a process of its own, while a round of the analysis runs (docs/adr/0290).

A question from Checky's chat carries ``payload.context``: what the user sees on the page (docs/adr/0300). It goes
to the model in a section of its own, after the input, and a short head of it to the routing. A question without
it gets the same prompt and the same reuse as before, so the version stays.
"""

from __future__ import annotations

import copy
import json
import os
import re
from functools import cache
from typing import Any

from checky.board.model import Note, content_hash
from checky.board.relevance import relevance, upper_bound
from checky.kinds.stage2 import MetricValue
from checky.llm.gateway import ModelRefused
from checky.retrieve import find, in_scope, parse_scope
from checky.runner.manifest import RunContext, Thinker, after, needs
from checky.thinkers.model_support import input_key
from checky.views import (
    PREPARE_GRAMMAR,
    QUERY_GRAMMAR,
    CurrentNotes,
    bind_view,
    bounds_errors,
    catalogue_text,
    check_text,
    graph_frame_keys,
    named_graph_frames,
    named_notes,
    queryable_kinds_text,
    rows_of,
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
    "cto": "leads the project: whether it is better than before, what broke, what to raise with the team",
    "engineer": "works in the code: one area, who uses a module, rules and decisions, how the system hangs together",
}
# the kinds an intent is about. Their newest notes join the candidates, so a question
# like "what should we fix first" finds the ranked findings without naming a word of them
INTENT_KINDS = {
    "briefing": ("briefing", "finding.ranked"),
    "findings": ("finding.ranked",),
    "module": ("finding.ranked",),  # a question about modules also finds the cycles and rule violations
    "drift": ("drift.item", "drift.changepoint"),
    "decisions": ("adr", "rule"),
    "history": ("drift.changepoint",),
}
# The setting of ``checky ask``: the id of its question. Its run answers only that question (docs/adr/0290).
OWN_QUESTION = "ask_question"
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
NO_ANSWER = "No answer could be built for this question"
# A question about one box: the dashboard puts that box first in the context, starting with these words and ending
# at the first blank line. Same text as BOX_MARK in dashboard/src/lib/askRun.ts.
BOX_MARK = "The user asks about the box"
BOX_RETRIEVAL = 600  # of the box, the characters the search gets, as much as the question held before (0300)
PAGE_BRIEF = 300  # of the context, the characters the routing gets to tell two pages apart
PAGE_SECTION = "## What the user sees on the page"
# The last turns of the chat, after the box and before the page. Same text as HISTORY_MARK in
# dashboard/src/lib/askRun.ts.
HISTORY_MARK = "Earlier in this chat"
# The notes the box was built from, as the dashboard names them on the box (docs/adr/0324), in a section of the
# context of its own. Same text as SOURCES_MARK in dashboard/src/lib/askRun.ts.
SOURCES_MARK = "Notes behind the box"
PINNED_LIMIT = 14  # of the candidates, how many the question may name itself: box sources and pull requests
# The notes that hold the measured facts of the repository as lists: one per repository, snapshot or pair. A search
# by words rarely finds them ("Facts of 60 modules ..."), and most questions about numbers are answered from them.
# The newest of each kind is always a candidate, with its lists and their fields (docs/adr/0352).
FACT_KINDS = ("team.harmony", "work.facts", "flow.facts", "module.facts", "insights.facts", "news.facts",
              "cohort.report", "verdict.balance")
# what is known about one pull request, in the order a reader needs it
PR_KINDS = {"change.hotspots": 0, "change": 1, "change.review": 2, "github.pull_request": 3}
_NOTE_ID = re.compile(r"\bn_[0-9a-f]{8,40}\b")
_PR_NUMBER = re.compile(r"(?<![\w/&])#(\d{2,7})\b")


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

## Preparing the rows of a Table, Chart, Cards or Compare

{PREPARE_GRAMMAR}

## Kinds a query can read, with their payload fields

{queryable_kinds_text()}

## Metric names (payload field "metric" of the kind metric.value)

{", ".join(metrics)}

## Rules

- Choose components, note ids and queries. Never compute a number and never state one yourself. The
  components show the numbers. A program checks every visible text: a Text or a MascotCallout may
  repeat a number or a name only when a note it lists contains it, the title only when a note the
  view names or the question contains it, and a tab title only when a note of that tab does.
- Use only note ids from the candidate list, also in a query filter on "id". Module names, snapshot
  labels and pair labels come from the input too. Do not invent any of them.
- Back-ticked names, pull request numbers and commit hashes must occur in these notes too. File paths,
  lines and code symbols need evidence from the listed notes, including in headings.
- The candidates come from all snapshots. "frame" says which one a note belongs to, and "snapshots"
  lists them from the oldest to the latest. Show the latest snapshot, unless the question is about
  the past or about a change.
- ModuleMap and GraphFocus take a snapshot only from "graph_snapshots", DiffGraph a pair only from
  "graph_pairs": only these have a module graph.
- When the input has "scope", show only notes whose subject is that scope. The program adds the scope
  to every query as where.subject. With a module scope, GraphFocus shows that module, ModuleMap
  highlights only it, and DiffGraph is not allowed.
- When the input has "as_of", show nothing that is later. The program gives every query the bound
  "to": as_of. A graph component then needs a snapshot or pair that ends at as_of or before.
- With a scope or as_of, AdrTimeline needs an explicit list of decision note ids.
- At most {MAX_BLOCKS} blocks on the top level. Fewer are better when they answer the question.
- Prefer FindingList, GraphFocus, AdrTimeline and CodeExcerpt when they fit the question. Use the
  generic components for everything else.
- Put one MascotCallout on the single most important note of the view. Leave it out when the Text
  already lists that note: the same sentence twice is noise. It never points at a note that no other
  block of the view shows.
- For a question about how the system hangs together, start with the ModuleMap.
- A candidate may carry "data": what its payload holds. "values" are its single values by field name (a dot
  goes into an object). "lists" are the lists inside it: how many entries, and the fields of an entry with the
  texts they take or one example number. To show a list, give a Table or a Chart the prop "rows" with the name
  of the list (for example "signals" or "mix.rows") and name fields of an entry in columns, x, y and color
  ("label", "latest.value"). Pick the few fields a reader needs, in a good order, names first.
- A column, x, y or color is always one value. Never name a field that holds a list or an object there.
- Build the view like a good slide, from the top: one Text that answers in two or three sentences. Then
  the few numbers that carry the answer as Cards, with "compare" when there is a baseline or a before. Then
  one picture: Compare for before and after, a Chart for a course over time or a ranking. Then a Table for
  the detail. Leave out a step the data does not have. Do not show the same data twice.
- Shape the data with "prepare". A table of everything is no answer: sort by what the question asks for,
  keep the top rows with "limit", filter to the group asked about, and derive the change ("pct_change") when
  two numbers are set against each other. In a Table, "show" draws the main number as a "bar", a word of few
  values as a "badge" and a derived change as a "delta".
- Several measures over the same time are one Chart with a list in "y": small charts side by side.
- Put two or three small blocks side by side with Columns, and group a long view with Section. Blocks
  inside Columns, Section, Stack and Tabs do not count toward the limit of top-level blocks.
- Give every Table, Chart, Cards and Compare a "title": a few plain words that say what it shows, without a number.
- A value over time (months, quarters) is a line Chart over that list. A ranking is a bar Chart. Many entries
  with several values are a Table. A handful of things that each have a name and one statement or one number
  (themes, areas, totals) are Cards. Cards also take "rows".
- For "why", "explain" or "what does this mean": start with a Text in plain words that answers, list the
  notes it rests on, then show the data behind it. Never show the same data twice.
- When the question is about one thing (one pull request, one file, one module), show only what is about
  that thing: pick its notes, or filter the query with "where". A table of every hotspot does not answer
  which hotspots one pull request touched.
- When the candidates do not answer the question, the view is one Text block that says so and names the
  nearest fact the candidates do hold. Nothing else: no table, chart or list of other things beside the
  point, and no MascotCallout.
"""


class AnswerAgent(Thinker):
    id = "answer.agent"
    version = "1.6.1"  # raised with every change of the text rules, so kept answers are checked again
    type = "llm"
    level = 4
    stage = 4
    frame = "repo"
    # The agent finds its notes through retrieval, not through these inputs. The other kinds are
    # the ends of the catalogue: they place the agent behind every other thinker in a run, and a
    # change in them makes it run again, so stale answers are rebuilt. It does not read them, so
    # the runner loads only their ids.
    consumes = needs("question") + after(
        "briefing", "topic", "cohort.report", "finding.ranked", "judgment", "drift.item", "drift.verdict",
        "drift.changepoint", "adr", "rule",
    )
    produces = ("answer",)
    trigger = "on_question"
    budget_tokens = 200000
    model_use = (
        "Picks the views that answer a free question, and asks the decision model to route it. A question in "
        "plain words has no fixed form for a rule to parse. The numbers shown come from the analysis."
    )

    def fingerprint(self, ctx: RunContext) -> Any:
        """The replaced notes shown by earlier answers, and the key frames for historical questions.

        An answer may show notes of any kind, also of kinds that are no input of the agent. When
        such a note is replaced, the input notes are the same and the answer is stale all the same.
        Old answers count too, so the relations are read with their history. This value changes
        when a shown note is replaced and does not change through the agent's own run: one question
        or one replaced note causes one run. When the replaced notes come back, the value is the one
        of an earlier run, and the runner selects that run with its answers again.
        """
        questions = ctx.inputs("question")
        answers = _Answers(ctx, self.id)
        ever = [a for q in questions for a in answers.ever(q.id)]
        replaced = {i for a in ever for i in answers.stale(a)}
        # Record the available labels even before the first answer names one.
        frames = answers.frames if any(q.payload.get("as_of") for q in questions) else {}
        own = ctx.settings.get(OWN_QUESTION)
        if not own:
            return [sorted(replaced), frames]
        # A run of checky ask: its output also depends on the answers that other questions got meanwhile, in
        # processes of their own. With them in the input, the run after the answer takes them over, so the
        # last of several questions asked at once leaves every answer current (docs/adr/0290).
        return [sorted(replaced), frames, own, sorted({a.id for a in ever})]

    def run(self, ctx: RunContext) -> None:
        answers = _Answers(ctx, self.id)
        own = ctx.settings.get(OWN_QUESTION)
        open_questions = []
        for question in ctx.inputs("question"):
            # the current answer first, then the ones a later answer replaced
            written = sorted(answers.ever(question.id), key=lambda a: (a.id not in answers.own, a.id))
            fresh = next((a for a in written if _same_input(ctx, a) and answers.fresh(a, question)), None)
            if fresh:
                ctx.keep(fresh)
            elif (own and question.id != own) or (not own and not question.payload.get("saved")):
                # checky ask answers only its own question. A run of the analysis answers only saved questions
                # again: a typed question belongs to one login, and its answer is rebuilt when that login asks
                # again (docs/adr/0295). Until then its current answer stays, also a stale one.
                current = next((a for a in written if a.id in answers.own), None)
                if current:
                    ctx.keep(current)
                elif not own:
                    # a typed question nobody answered yet, for example because its command was stopped: once
                    open_questions.append(question)
            else:
                open_questions.append(question)
        # newest first: when the token budget ends, the question just asked has its answer
        for question in sorted(open_questions, key=lambda n: (n.valid_from, n.id), reverse=True):
            self._answer(ctx, answers, question)

    def _answer(self, ctx: RunContext, answers: _Answers, question: Note) -> None:
        asked = question.payload
        text = asked.get("text") or _implicit_question(ctx, asked.get("persona") or "")
        intent, persona, candidates = "", asked.get("persona") or "", []
        try:
            similar = [
                a for a in ctx.board.search(text, limit=50, kinds=["answer"])
                if a.id in answers.own and a.payload["question"] != question.id and not a.payload.get("error")
                and _same_input(ctx, a) and answers.fresh(a, ctx.board.get(a.payload["question"]))
                and _reusable(ctx.board.get(a.payload["question"]))
                and (bool(asked.get("context")) or not _has_context(ctx.board.get(a.payload["question"])))
            ][:REUSE_CANDIDATES]
            intent, persona, reused = _route(ctx, asked, text, similar)
            if reused is not None:
                spec = {"title": reused.payload["title"], "blocks": copy.deepcopy(reused.payload["blocks"])}
                errors = _check_view(ctx, spec, question, None)
                if not errors:  # the earlier view, bound to the scope and the cutoff of this question
                    shown = ctx.board.get_many(named_notes(spec))
                    self._emit(ctx, question, text, spec["title"], spec["blocks"], persona, intent, "reused", shown,
                               [*shown, reused, question])
                    return
                ctx.log(f"the fitting earlier answer does not hold for this question: {errors[0]}")

            candidates = _candidates(ctx, text, asked, intent)
            by_id = {c.id: c for c in candidates}
            user = _user_message(ctx, text, persona, asked, intent, candidates)
            prompt, spec, errors, model = user, None, [], ""
            for _attempt in range(2):  # the request and one retry with the list of errors
                result = ctx.models.claude(
                    system=system_prompt(), user=prompt, schema=ANSWER_SCHEMA, max_tokens=4000,
                    fake=lambda: fake_view(ctx, text, intent, candidates, asked, [question]))
                model = result.model
                spec, errors = _read_view(ctx, result.data, by_id, question)
                if not errors:
                    break
                last = result.data.get("view")
                prompt = (f"{user}\n\nYour last view was refused. Correct these errors and return the whole view again:\n"
                          + "\n".join(f"- {e}" for e in errors)
                          + f"\n\nYour last view:\n{last if isinstance(last, str) else json.dumps(last)}")
        except ModelRefused as err:  # one unusable answer must not cost the others
            self._fail(ctx, question, text, persona, intent, f"the model gave no usable answer: {err}", candidates)
            return
        if errors:
            self._fail(ctx, question, text, persona, intent,
                       "the view spec failed the check twice: " + "; ".join(errors)[:1500], candidates)
            return
        shown = [by_id[i] for i in named_notes(spec)]
        self._emit(ctx, question, text, spec["title"], spec["blocks"], persona, intent, model, shown,
                   [*candidates, question])

    def _fail(self, ctx: RunContext, question: Note, text: str, persona: str, intent: str, reason: str,
              candidates: list[Note]) -> None:
        """Remember on the board that this question got no answer, so it is not asked again for nothing.

        The note has no blocks and names the reason in ``error``. It is derived from the question and the
        candidates: when one of them is replaced, or the models change, the question is asked again.
        """
        ctx.reject("answer", reason, "answer", f"Question: {text}")
        payload = {"question": question.id, "title": NO_ANSWER, "blocks": [], "persona": persona, "intent": intent,
                   "model": "", "error": reason, "input_key": input_key(ctx, [question]),
                   "candidate_key": content_hash(sorted(n.id for n in candidates))}
        note = ctx.emit(ctx.note("answer", f'No answer to "{text[:160]}": {reason[:200]}', question.subject, payload,
                                 valid_from=question.valid_from),
                        sources=[question, *candidates], pack=[question])
        if note is not None:
            ctx.relate(note, question, "answers")

    def _emit(self, ctx: RunContext, question: Note, text: str, title: str, blocks: list[dict[str, Any]],
              persona: str, intent: str, model: str, shown: list[Note], pack: list[Note]) -> None:
        payload = {"question": question.id, "title": title, "blocks": blocks, "persona": persona, "intent": intent,
                   "model": model, "input_key": input_key(ctx, [question])}
        if question.payload.get("as_of"):
            bindings = named_graph_frames(payload, graph_frame_keys(ctx.frames))
            if bindings:
                payload["graph_frames"] = bindings
        # the summary carries the question, so the full-text search finds the answer for a similar question
        summary = f'Answer to "{text[:160]}": {title}'
        note = ctx.emit(ctx.note("answer", summary, question.subject, payload, valid_from=question.valid_from),
                        sources=[question, *shown], pack=pack)
        if note is None:
            return
        ctx.relate(note, question, "answers")
        for target in shown:
            ctx.relate(note, target, "relates_to")


def _reusable(question: Note | None) -> bool:
    """Whether the answer to this earlier question may be offered for reuse.

    On the public dashboard (CHECKY_REUSE_SAVED_ONLY=1) only saved questions qualify: a typed question
    belongs to the login that asked it, and its text must not reach the routing of another login's
    question (docs/adr/0228). The setting changes no answer that exists, so it is not part of the version.
    """
    if os.environ.get("CHECKY_REUSE_SAVED_ONLY", "") != "1":
        return True
    return question is not None and question.payload.get("saved") is True


def _has_context(question: Note | None) -> bool:
    """An answer to such a question may be shaped by its page, so a question without one does not reuse it."""
    return question is not None and bool(question.payload.get("context"))


def _box_of(asked: dict[str, Any]) -> str:
    """The box a question is about, from the head of its context, or ""."""
    context = asked.get("context") or ""
    return context.split("\n\n", 1)[0][:BOX_RETRIEVAL] if context.startswith(BOX_MARK) else ""


def _page_brief(asked: dict[str, Any]) -> str:
    """The head of the context: the box asked about, else the page and its first box in view."""
    return " ".join((asked.get("context") or "")[:PAGE_BRIEF].split())


def _page_section(asked: dict[str, Any]) -> str:
    """The context for the model, after the input. Empty without one, so such a prompt stays as it was."""
    context = asked.get("context") or ""
    if not context:
        return ""
    return (
        f"\n\n{PAGE_SECTION}\n\n"
        "The user asked from a page of the dashboard. This is that page as text: its name and address, then its "
        "boxes with their visible lines and the data of their charts, the boxes in view first. When the question "
        "refers to it (\"this\", \"here\", \"the chart\", a box), relate the answer to what the user sees: show the "
        "notes behind it. When it does not, answer the question alone. Note ids still come only from the candidates. "
        f"A section that starts with \"{HISTORY_MARK}\" holds the last turns of the chat, newest last: a question may "
        "refer to them, so resolve \"this\", \"it\", \"the second one\" from them first. "
        f"A section that starts with \"{SOURCES_MARK}\" names the notes the box was built from. They are among the "
        "candidates: look there first.\n\n"
        + context
    )


def _same_input(ctx: RunContext, answer: Note) -> bool:
    """True when this version of the thinker wrote the answer with the models in use now.
    An answer of the fake gateway is not kept or reused in a live run, and the other way round."""
    return answer.payload.get("input_key") == input_key(ctx, [answer.payload["question"]])


class _Answers:
    """The answers of this thinker, and whether what they show is still current."""

    def __init__(self, ctx: RunContext, thinker_id: str):
        self.board, self.thinker_id = ctx.board, thinker_id
        self.frames = graph_frame_keys(ctx.frames)
        self.current = CurrentNotes(self.board)
        self.own = {n.id: n for n in self.board.notes("answer") if n.thinker == thinker_id}  # the current ones

    def fresh(self, answer: Note, question: Note | None) -> bool:
        if question is None or self.stale(answer):
            return False
        if not question.payload.get("as_of"):
            return True
        return answer.payload.get("graph_frames", {}) == named_graph_frames(answer.payload, self.frames)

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
        """Ids of the shown notes that are not current any more. Empty: the answer is fresh.

        An answer without blocks (``error``) shows nothing. It counts the candidates it was derived from."""
        notes = self.shown(answer)
        if answer.payload.get("error"):
            relations = self.board.outgoing(answer.id, "derived_from", current_only=False)
            notes = self.board.get_many(r.dst for r in relations if r.dst != answer.payload["question"])
        return [n.id for n in notes if not self.current(n)]


def _implicit_question(ctx: RunContext, persona: str) -> str:
    """A question without text is the standing question of its persona."""
    notes = ctx.board.notes("persona", subject=("persona", persona)) if persona else []
    return notes[0].payload["implicit_question"] if notes else "What matters in this repository now?"


def _route(ctx: RunContext, asked: dict[str, Any], text: str, similar: list[Note]) -> tuple[str, str, Note | None]:
    """One call to Jev: the intent, the persona when the question has none, and whether an existing
    answer already fits. Returns (intent, persona, answer to reuse or None)."""
    mine = {"text": text, "persona": asked.get("persona") or "", "scope": asked.get("scope") or "",
            "as_of": asked.get("as_of")}
    same = "It was built for a question with the same meaning, scope and point in time."
    if asked.get("context"):  # only then: a question without one sends what it always sent
        mine["page"] = _page_brief(asked)
        same += ' When the question refers to the page, "page" of both is the same box or part of the page.'
    existing = []
    for answer in similar:
        earlier = ctx.board.get(answer.payload["question"])
        entry = {"title": answer.payload["title"], "persona": answer.payload.get("persona", ""),
                 "text": earlier.payload.get("text") if earlier else None,
                 "scope": earlier.payload.get("scope", "") if earlier else "",
                 "as_of": earlier.payload.get("as_of") if earlier else None}
        if _has_context(earlier):
            entry["page"] = _page_brief(earlier.payload)
        existing.append(entry)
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
            "criteria": {"true": same,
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
    try:
        cutoff = upper_bound(as_of) if as_of else None
    except ValueError:
        return []
    wanted = parse_scope(scope)
    seeds = [n for kind in INTENT_KINDS.get(intent, ()) for n in ctx.board.notes(kind)
             if in_scope(n, wanted) and relevance(n, cutoff or n.valid_from) > 0]
    seeds = _newest_by_rank(seeds)[:SEED_LIMIT]
    # A question about a box searches with the box, as it did when the box text was part of the question. The rest
    # of the page is left out: every module name on it would be an exact hit and crowd out the question.
    box = _box_of(asked)
    pinned = [n for n in _pinned(ctx, text, asked)
              if in_scope(n, wanted) and not (as_of and n.valid_from[: len(as_of)] > as_of)]
    found = find(ctx.board, f"{text} {box}" if box else text, scope=scope, as_of=as_of,
                 limit=CANDIDATE_LIMIT - len(seeds))
    facts = [n for n in _facts(ctx) if in_scope(n, wanted) and not (as_of and n.valid_from[: len(as_of)] > as_of)]
    out: dict[str, Note] = {n.id: n for n in [*pinned, *found, *seeds, *facts]}
    return list(out.values())


def _facts(ctx: RunContext) -> list[Note]:
    """The newest note of each facts kind. A kind with a note per pair gives the one of the longest pair too."""
    notes: list[Note] = []
    for kind in FACT_KINDS:
        current = sorted(ctx.board.notes(kind), key=lambda n: (n.valid_from, n.id))
        if not current:
            continue
        newest = [n for n in current if n.valid_from == current[-1].valid_from]
        notes += newest[:3]
    return notes


def _pinned(ctx: RunContext, text: str, asked: dict[str, Any]) -> list[Note]:
    """The notes a question points at itself: the notes behind the box it is about, and what the board holds
    about a pull request that the question or the box names (docs/adr/0351).

    A search by words does not find them: a facts note says "294 merged changes", not the title of the box built
    from it, and the notes of one pull request rank below every note that shares a word with the question.
    """
    context = asked.get("context") or ""
    ids: list[str] = []
    for section in context.split("\n\n"):
        if section.startswith(SOURCES_MARK):
            ids = list(dict.fromkeys(_NOTE_ID.findall(section)))
    notes = [n for n in ctx.board.get_many(ids) if ctx.board.is_current(n.id)]
    for number in list(dict.fromkeys(_PR_NUMBER.findall(f"{text} {_box_of(asked)}")))[:3]:
        about = [n for n in ctx.board.notes(subject=("pr", number)) if n.kind in PR_KINDS]
        notes += sorted(about, key=lambda n: (PR_KINDS[n.kind], n.id))
    private = {"question", "answer", "persona"}
    return [n for n in notes if n.kind not in private][:PINNED_LIMIT]


STANDING_FROM = 16  # a facts note behind this place among the candidates gets the short form of its data
STANDING_CHARS = 2600
DATA_CHARS = 7000  # of one candidate, the most its data may take in the prompt
DATA_TOTAL = 60000  # of all candidates together


def _short(value: Any, length: int = 80) -> Any:
    return value if not isinstance(value, str) or len(value) <= length else value[: length - 3] + "..."


def _flat_row(row: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """The single values of an entry by dotted name. A list inside an entry is left out."""
    out: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, dict):
            out.update(_flat_row(value, f"{prefix}{key}."))
        elif not isinstance(value, list):
            out[f"{prefix}{key}"] = value
    return out


def _list_outline(rows: list[dict[str, Any]], texts: int) -> dict[str, Any]:
    seen: dict[str, list[Any]] = {}
    for row in rows[:300]:
        for key, value in _flat_row(row).items():
            values = seen.setdefault(key, [])
            if value not in values and len(values) <= texts:
                values.append(value)
    fields: dict[str, Any] = {}
    for key, values in seen.items():
        if values and all(isinstance(v, str) for v in values):
            fields[key] = [_short(v, 60) for v in values[:texts]] + (["..."] if len(values) > texts else [])
        else:
            fields[key] = values[0] if values else None
    return {"entries": len(rows), "fields": fields}


def _collect(value: dict[str, Any], prefix: str, values: dict[str, Any], lists: dict[str, Any], texts: int) -> None:
    for key, inner in value.items():
        path = f"{prefix}{key}"
        if isinstance(inner, list):
            if any(isinstance(v, dict) for v in inner):
                lists[path] = _list_outline([v for v in inner if isinstance(v, dict)], texts)
            else:
                values[path] = [_short(v) for v in inner[:4]] + ([f"... {len(inner)} in all"] if len(inner) > 4 else [])
        elif isinstance(inner, dict):
            plain = all(not isinstance(v, dict | list) for v in inner.values())
            if inner and all(isinstance(v, dict) for v in inner.values()) or (plain and len(inner) > 8):
                lists[path] = _list_outline(rows_of({"x": inner}, "x"), texts)
            else:
                _collect(inner, f"{path}.", values, lists, texts)
        else:
            values[path] = _short(inner)


def _data(note: Note, room: int = DATA_CHARS) -> dict[str, Any] | None:
    """What the payload of a candidate holds, short enough for the prompt: the model sees what it can show."""
    for texts in (14, 6, 3):
        values: dict[str, Any] = {}
        lists: dict[str, Any] = {}
        _collect(note.payload, "", values, lists, texts)
        out = {k: v for k, v in (("values", values), ("lists", lists)) if v}
        if len(json.dumps(out, ensure_ascii=False)) <= room:
            return out or None
    return {"lists": {k: {"entries": v["entries"], "fields": sorted(v["fields"])[:40]} for k, v in lists.items()}} if lists else None


def _user_message(ctx: RunContext, text: str, persona: str, asked: dict[str, Any], intent: str,
                  candidates: list[Note]) -> str:
    labels = {f.key: f.label for f in ctx.frames}
    data: dict[str, Any] = {}
    left = DATA_TOTAL
    # the notes that hold lists first: they are the ones a view cannot show without seeing inside
    for note in sorted(candidates, key=lambda n: not any(isinstance(v, list | dict) for v in n.payload.values())):
        if note.kind == "code.span" or left <= 0:
            continue
        # a facts note the search did not rank high is there to be known, not read: its lists and their fields
        standing = note.kind in FACT_KINDS and candidates.index(note) >= STANDING_FROM
        found = _data(note, STANDING_CHARS if standing else DATA_CHARS)
        if found:
            data[note.id] = found
            left -= len(json.dumps(found, ensure_ascii=False))
    return json.dumps({
        "question": text,
        "persona": persona,
        "scope": asked.get("scope") or "",
        "as_of": asked.get("as_of"),
        "intent": intent,
        "snapshots": [f.label for f in ctx.frames if f.type == "snapshot"],  # oldest first
        "pairs": [f.label for f in ctx.frames if f.type == "pair"],
        # only key frames have a module graph on the dashboard
        "graph_snapshots": [f.label for f in ctx.frames if f.type == "snapshot" and f.key_frame],
        "graph_pairs": [f.label for f in ctx.frames if f.type == "pair" and f.key_frame],
        "candidates": [{"id": c.id, "kind": c.kind, "level": c.level, "frame": labels.get(c.frame, c.frame),
                        "summary": c.summary, "subject": [f"{s['type']}:{s['ref']}" for s in c.subject],
                        **({"data": data[c.id]} if c.id in data else {})}
                       for c in candidates],
    }, ensure_ascii=False, indent=1) + _page_section(asked)


def _check_view(ctx: RunContext, spec: Any, question: Note, candidates: dict[str, Note] | None) -> list[str]:
    """Bind a spec to the scope and the cutoff of the question and check it. Returns the errors.

    ``candidates``: the notes the spec may name, or None for a reused spec, which names notes of its own answer.
    """
    asked = question.payload
    scope, as_of = asked.get("scope") or None, asked.get("as_of") or None
    errors = bind_view(spec, scope, as_of)
    errors += validate_view(spec, ctx.board, ctx.frames, context=[question])
    if not isinstance(spec, dict) or not isinstance(spec.get("blocks"), list) or not isinstance(spec.get("title"), str):
        return errors
    if candidates is not None:
        errors += [f"note {i} is not in the candidate list" for i in named_notes(spec) if i not in candidates]
    if not 1 <= len(spec["blocks"]) <= MAX_BLOCKS:
        errors.append(f"the view needs 1 to {MAX_BLOCKS} blocks on the top level")
    return errors + bounds_errors(spec, ctx.board, ctx.frames, scope, as_of)


def _read_view(ctx: RunContext, data: dict[str, Any], candidates: dict[str, Note],
               question: Note) -> tuple[Any, list[str]]:
    """Parse and check what the model returned. Returns (spec, errors)."""
    spec = data.get("view")
    if isinstance(spec, str):
        try:
            spec = json.loads(spec)
        except ValueError as err:
            return None, [f"the view is not valid JSON: {err}"]
    return spec, _check_view(ctx, spec, question, candidates)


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
        ("engineer", {"overview", "together", "structure", "start", "adr", "adrs", "decision", "decisions", "rule",
                      "rules", "deviate", "deviates", "my", "module", "file", "code"}),
    ], "cto")

    def normal(value: str | None) -> str:
        return " ".join((value or "").lower().split())

    out: dict[str, dict[str, Any]] = {"intent": {"choice": intent, "confidence": 1.0}}
    if "persona" in questions:
        out["persona"] = {"choice": persona, "confidence": 1.0}
    for index, other in enumerate(existing):
        same = (normal(other["text"]) == normal(mine["text"]) and other["scope"] == mine["scope"]
                and other["as_of"] == mine["as_of"] and mine["persona"] in ("", other["persona"])
                and other.get("page", "") == mine.get("page", ""))
        out[f"reuse_{index}"] = {"noul": 1.0 if same else 0.0}
    return out


def fake_view(ctx: RunContext, text: str, intent: str, candidates: list[Note], asked: dict[str, Any] | None = None,
              context: list[Note] | None = None) -> dict[str, Any]:
    """The ranked findings of the newest snapshot among the candidates, the instability of the modules,
    and a text without a number. Only candidates inside the scope and the cutoff of the question."""
    asked = asked or {}
    scope, as_of = parse_scope(asked.get("scope") or None), asked.get("as_of")
    candidates = [c for c in candidates if in_scope(c, scope) and not (as_of and c.valid_from[: len(as_of)] > as_of)]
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
    shown = [c for c in candidates if c.id in {i for b in blocks for i in b.get("notes", [])}]
    if not title or check_text(title, shown, context or []):
        title = FAKE_TITLES[intent]
    return {"view": json.dumps({"title": title, "blocks": blocks}, sort_keys=True)}
