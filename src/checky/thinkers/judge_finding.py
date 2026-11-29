"""judge.finding: a model judges the top findings of a snapshot from an evidence pack.

The pack holds the candidate, the code spans the candidate points to, the dependency graph note,
the triage note and the drift verdicts that share a module with the finding. The ranked notes only
choose which findings are judged: the model reads no rank, so a finding that moves to another rank
keeps its judgment, and the judgment is derived from the candidate (docs/adr/0246). Whole files and
attachments are never sent. The answer is a judgment next to the finding. Rank and score stay as
they are.

What the model sees of a pack note (``model_support.quote_entry``): "quotable", the only texts a
quote may be copied from, "payload", the fields as data, and "pointers", navigation data that is
no text of the note (the selectors of graph edges). Every line of a quotable text stands in the
text the write gate searches, so a quote copied from the request passes the gate.

The caller decides what an answer is about. The answer schema of each call allows one value for
``finding`` (the candidate of that call) and the ids of that pack for ``evidence[].note``. Before
a judgment is emitted the thinker checks the answer itself, with the checks of the write gate
(``model_support.gate_problem``): the finding is the one asked about, each quote stands word for
word in the cited note, and each pull request number, commit and back-ticked name occurs in the
pack. When a check fails the model is asked once more with the reason. When the second answer
fails too, it is recorded as refused. The finding stays with its facts.

Same input (the model is not asked again): what was sent for the finding is the same, entry by
entry and in the same order, and the thinker has the same version and the same model.
"""

from __future__ import annotations

import json
from functools import partial
from typing import Any

from checky.board.model import Note, content_hash
from checky.llm.gateway import ModelRefused
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers.model_support import (
    ask_checked,
    earlier,
    gate_problem,
    id_enum,
    in_model_snapshots,
    input_key,
    module_refs,
    quote_entry,
    span_entry,
    top_ranked,
)

MAX_SPANS = 8  # code spans per finding
MAX_DRIFT_VERDICTS = 5
VERDICTS = ("confirmed", "disputed", "needs_context")
CONFIDENCES = ("high", "medium", "low")

SYSTEM = """You judge one finding of a static code analysis for the people who maintain the code. The request names
the finding and holds an evidence pack. The pack is all you know about the codebase.

The pack is a JSON list of notes. Each note has:
- "id" and "kind".
- "quotable": a list of texts. These are the only texts you may quote. The first one is the summary of the note.
  For a code.span the last one is the code, and its first line is line "start" of the file.
- "payload": the fields of the note as data. Read measurements and names there. It is not text to quote.
- "pointers" (some notes): navigation data, for example "selectors" that name edges of the dependency graph as
  "from->to". A pointer is no text of the note and no name. Never quote it and never put it in back-ticks.

What the pack holds: the finding (kind finding.candidate: measures, modules, files, locations, details) and the
code at its locations (kind code.span). The order of the findings is not part of the pack. Where they exist also the dependency graph,
a triage and drift verdicts for the same modules. For a module cycle the measures of the candidate name the
dependency with the fewest references ("weakest_edge") and a code span shows its import lines. For a hotspot the
measures name the size of the file: its non-blank lines, its functions, the complexity of its most complex function,
and "complexity", which counts the functions of the file plus its decision points: call it functions plus decision
points. The locations name functions of the file with their complexity, which is 1 plus the decision points of
that function.

Your answer keeps the measurement, your interpretation and your proposal apart:
- "finding": the id of the finding, as the request gives it.
- "claim" is your interpretation of the measurement, one statement a reader can check against the pack.
  Say what the measurement means for this code. Do not repeat the title of the finding.
- "impact" says what this means for the next person who changes this code.
- "action" is your proposal for the next step. Phrase it as a proposal ("Consider ...", "Check whether ...").
  Name the dependency, file or function from the pack to look at first.
- "verdict":
  - "confirmed": the pack shows the problem, and nothing in the pack weakens it.
  - "disputed": the pack shows that the measurement misleads here. For example test code or generated code;
    a high churn percentile behind few commits; a large file of many small functions with no complex one;
    an import or dependency that only a comment or Javadoc uses; a structure that the pack shows as the
    intended design.
  - "needs_context": the measurement is right, but whether it is a problem depends on facts the pack does not
    hold.
  If your claim names a reason that weakens the finding, the verdict is not "confirmed".
- "evidence": one to three pack notes that support the claim. "note" is the id of the pack note. "quote" is
  optional: one line, or a part of one line, copied character for character from one text in "quotable" of
  that note. Use null when you have no exact quote.

Rules. A program checks them, and an answer that breaks one is discarded:
- Numbers: copy every measurement from the pack as it stands. Do not compute, round or estimate a number.
- Names: name only modules, files, classes and functions that occur in the pack, and write each of them in
  back-ticks, spelled exactly as in the pack. Back-ticks hold one such name and nothing else: no code of your
  own, no number, no shortened name, no two names joined, no pointer. Write a dependency in words, for example
  "from `orders` to `billing`".
- Pull request numbers ("#123") and commit hashes: only those that occur in the pack.
- Say nothing about what the team intended, unless a note in the pack says it.
- One or two sentences per field."""

RETRY_ADVICE = ("Copy each quote character for character from one text in \"quotable\" of the note it cites, "
                "or set \"quote\" to null. Use back-ticks only for names that occur in the pack. "
                "Change nothing else without need.")


def answer_schema(candidate: Note, pack: list[Note]) -> dict[str, Any]:
    """The answer schema of one call. ``finding`` can only be the candidate of the call, and
    ``evidence[].note`` only the id of a note of its pack."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["finding", "verdict", "claim", "impact", "action", "confidence", "evidence"],
        "properties": {
            "finding": id_enum([candidate]),
            "verdict": {"type": "string", "enum": list(VERDICTS)},
            "claim": {"type": "string"},
            "impact": {"type": "string"},
            "action": {"type": "string"},
            "confidence": {"type": "string", "enum": list(CONFIDENCES)},
            "evidence": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["note", "quote"],
                    "properties": {"note": id_enum(pack), "quote": {"anyOf": [{"type": "string"}, {"type": "null"}]}},
                },
            },
        },
    }


def read_evidence(answer: dict[str, Any]) -> list[dict[str, Any]]:
    """The evidence list of an answer as the note stores it: note id and quote, or None for no quote."""
    return [{"note": str(e.get("note", "")), "quote": e.get("quote") or None}
            for e in answer.get("evidence") or [] if isinstance(e, dict)]


def answer_problem(candidate: Note, pack: list[Note], answer: dict[str, Any]) -> str | None:
    """Why this answer cannot become a judgment of ``candidate``, or None. The last step are the checks of the write gate."""
    if answer.get("finding") != candidate.id:
        return f"the answer is about finding {answer.get('finding')!r}, the request was about finding {candidate.id!r}"
    if answer.get("verdict") not in VERDICTS or answer.get("confidence") not in CONFIDENCES:
        return "the answer has an unknown verdict or confidence"
    evidence = read_evidence(answer)
    if not evidence:
        return "the answer cites no evidence"
    return gate_problem(pack, [answer.get(f) for f in ("claim", "impact", "action")],
                        [(e["note"], e["quote"]) for e in evidence])


def _fake(candidate: Note, spans: list[Note]) -> dict[str, Any]:
    title = candidate.payload["title"].rstrip(".")
    evidence: list[dict[str, Any]] = [{"note": candidate.id, "quote": None}]
    if spans:
        first_line = next((line.strip() for line in spans[0].payload["text"].splitlines() if line.strip()), None)
        evidence = [{"note": spans[0].id, "quote": first_line}]
    return {
        "finding": candidate.id, "verdict": "confirmed", "claim": f"{title}.",
        "impact": "A change at this place can have effects in the other places the finding names.",
        "action": "Read the cited code and decide whether this structure is wanted.",
        "confidence": "medium", "evidence": evidence,
    }


class JudgeFinding(Thinker):
    id = "judge.finding"
    # 1.3.0: no rank in the pack, verdicts that weigh the doubts (docs/adr/0246)
    # 1.4.0: the prompt names the size measures of a hotspot (docs/adr/0322)
    version = "1.4.0"
    type = "llm"
    level = 3
    stage = 2
    frame = "snapshot"
    consumes = needs("finding.ranked", "code.span") + optional("finding.triage", "drift.verdict")
    produces = ("judgment",)
    budget_tokens = 300_000
    model_use = (
        "Reads the code and history behind each top finding and writes a judgment that quotes them. Whether a "
        "finding is a real problem cannot be counted, it takes reading the code."
    )

    def fingerprint(self, ctx: RunContext) -> Any:
        top_n = ctx.repo.limit("judge_top_n", 10)
        limits = {"top_n": top_n, "snapshots": ctx.repo.limit("model_snapshots", ["head"])}
        if not in_model_snapshots(ctx):
            return limits
        # A pack follows the evidence relations of its candidate. A relation is no note: when only a relation
        # changes (another span, another selector of a graph edge), the input notes are the same. So the
        # relations are part of the input set, and such a change causes a new run.
        evidence = [[r.src, r.dst, r.selector] for ranked in top_ranked(ctx, top_n)
                    for r in ctx.board.outgoing(ranked.payload["finding"], "evidence")]
        return {**limits, "evidence": content_hash(evidence, 32)}

    def run(self, ctx: RunContext) -> None:
        if not in_model_snapshots(ctx):
            return
        spans = {n.id: n for n in ctx.inputs("code.span")}
        triage = {n.payload["finding"]: n for n in ctx.inputs("finding.triage")}
        drift = self._drift_verdicts(ctx)
        asked = kept = refused = 0
        missing = []
        # keep first, then ask: a stop at one finding must not hide the judgments of the findings after it
        for ranked in top_ranked(ctx, ctx.repo.limit("judge_top_n", 10)):
            candidate = ctx.board.get(ranked.payload["finding"])
            if candidate is None:
                ctx.reject("item", "the finding.candidate of the ranked note is not on the board", "finding.ranked",
                           ranked.summary)
                continue
            if candidate.payload.get("analysis_status") == "not_analysed":
                continue  # the finding only says that a source is missing: nothing to judge
            used_spans, entries, pack = self._pack(ctx, candidate, spans, triage, drift)
            # the key covers what is sent, in its order: a changed selector or a cut text is another input
            key = input_key(ctx, pack, sent=entries)
            old = earlier(ctx, candidate, key)
            if old:
                ctx.keep(old[0])
                kept += 1
            else:
                missing.append((ranked, candidate, used_spans, entries, pack, key))
        asks = []
        for _ranked, candidate, used_spans, entries, pack, _key in missing:
            user = json.dumps({"finding": candidate.id, "pack": entries}, ensure_ascii=False)
            ask = partial(self._ask, ctx, user, answer_schema(candidate, pack), partial(_fake, candidate, used_spans))
            asks.append(partial(ask_checked, ask, partial(answer_problem, candidate, pack), RETRY_ADVICE))
        # the findings are asked at the same time, and their judgments written in the order of the ranking
        for done, ((ranked, candidate, used_spans, _entries, pack, key), answered) in enumerate(
                zip(missing, ctx.models.together(asks), strict=True)):
            ctx.progress(done, len(missing))
            try:
                result, problem = answered()
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "judgment", ranked.summary)
                refused += 1
                continue
            asked += 1
            answer = result.data
            claim = str(answer.get("claim", ""))
            if problem:  # checked before the note is built: the answer never becomes a judgment of this finding
                ctx.reject("answer", f"refused after one more request: {problem}", "judgment", ranked.summary)
                refused += 1
                continue
            evidence = read_evidence(answer)
            note = ctx.emit(
                ctx.note("judgment", f"{answer['verdict'].replace('_', ' ').capitalize()}: {claim}", candidate.subject,
                         {"finding": candidate.id, "verdict": answer["verdict"], "claim": claim,
                          "impact": answer.get("impact"), "action": answer.get("action"),
                          "confidence": answer["confidence"], "evidence": evidence, "model": result.model,
                          "input_key": key}),
                sources=[candidate, *used_spans], pack=pack)
            if note is None:
                refused += 1
                continue
            for cited in sorted({e["note"] for e in evidence}):
                ctx.relate(note, cited, "evidence")
        ctx.log(f"{asked} findings judged, {kept} kept from an earlier run, {refused} answers refused before the gate")

    @staticmethod
    def _ask(ctx: RunContext, user: str, schema: dict[str, Any], fake: Any, extra: str) -> Any:
        return ctx.models.claude(system=SYSTEM, user=user + extra, schema=schema, fake=fake, max_tokens=4000,
                                 effort="low")

    @staticmethod
    def _drift_verdicts(ctx: RunContext) -> list[tuple[float, Note, set[str]]]:
        """Every visible drift verdict with the magnitude and the modules of its drift item."""
        out = []
        for verdict in ctx.inputs("drift.verdict"):
            item = ctx.board.get(verdict.payload["drift_item"])
            modules = set(item.payload.get("modules", [])) if item else set(module_refs(verdict))
            out.append((float(item.payload.get("magnitude", 0.0)) if item else 0.0, verdict, modules))
        return sorted(out, key=lambda t: (-t[0], t[1].id))

    @staticmethod
    def _pack(ctx: RunContext, candidate: Note, spans: dict[str, Note], triage: dict[str, Note],
              drift: list[tuple[float, Note, set[str]]]) -> tuple[list[Note], list[dict[str, Any]], list[Note]]:
        """The evidence pack of one finding: the spans used, the entries the model sees, and the notes behind them."""
        relations = ctx.board.outgoing(candidate.id, "evidence")
        order = {(loc["path"], loc["start"]): i for i, loc in enumerate(candidate.payload.get("locations", []))}
        used_spans = sorted(
            {spans[r.dst].id: spans[r.dst] for r in relations if r.dst in spans}.values(),
            key=lambda s: (order.get((s.payload["path"], s.payload["start"]), len(order)), s.id))[:MAX_SPANS]
        entries = [quote_entry(candidate), *(span_entry(s) for s in used_spans)]
        pack = [candidate, *used_spans]
        graph_ids = sorted({r.dst for r in relations if r.dst not in spans})
        for graph in ctx.board.get_many(graph_ids):
            if graph.kind != "code.dependency_graph":
                continue
            # The graph note stores the two ends of an edge apart, and its payload is too large to send. So its
            # selectors go in as pointers: the model can find the edges, but a selector is no text of the note.
            selectors = {r.selector for r in relations if r.dst == graph.id and r.selector}
            selectors.update(candidate.payload.get("graph_selectors", []))
            entries.append(quote_entry(graph, payload={}, pointers={"selectors": sorted(selectors)}))
            pack.append(graph)
        if candidate.id in triage:
            entries.append(quote_entry(triage[candidate.id]))
            pack.append(triage[candidate.id])
        modules = set(candidate.payload.get("modules", [])) | set(module_refs(candidate))
        for verdict in [d[1] for d in drift if d[2] & modules][:MAX_DRIFT_VERDICTS]:
            entries.append(quote_entry(verdict))
            pack.append(verdict)
        return used_spans, entries, pack
