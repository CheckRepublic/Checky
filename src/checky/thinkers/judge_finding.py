"""judge.finding: a model judges the top findings of a snapshot from an evidence pack.

The pack holds the ranked note, the candidate, the code spans the candidate points to, the
dependency graph note (id, summary and selectors only), the triage note and the drift
verdicts that share a module with the finding. Whole files and attachments are never sent.
The answer is a judgment next to the finding. Rank and score stay as they are.

The write gate checks every judgment: each cited note must be in the pack, each quote must
stand word for word in the cited note, and each pull request number, commit and back-ticked
name must occur in the pack. A judgment that fails is refused. The finding stays with its facts.

Same input (the model is not asked again): every note of the pack is unchanged, and the
thinker has the same version and the same models.
"""

from __future__ import annotations

import json
from functools import partial
from typing import Any

from checky.board.model import Note
from checky.llm.gateway import ModelRefused
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers.model_support import (
    earlier,
    in_model_snapshots,
    input_key,
    module_refs,
    pack_entry,
    span_entry,
    top_ranked,
)

MAX_SPANS = 8  # code spans per finding
MAX_DRIFT_VERDICTS = 5
VERDICTS = ("confirmed", "disputed", "needs_context")
CONFIDENCES = ("high", "medium", "low")

SYSTEM = """You judge one finding of a static code analysis. You get an evidence pack: a JSON list of notes,
each with id, kind, summary and payload. The pack is all you know about the codebase.

Rules:
- Keep three things apart. The measurement is in the pack. "claim" is your interpretation of it, one checkable
  statement. "action" is your proposal for the next step. "impact" says what happens when the code changes.
- "finding" is the id given in the request. "evidence" lists the pack notes that support the claim, at least one.
- Cite only note ids from the pack. A quote must be copied word for word from the note you cite.
- Name no file, symbol, pull request or commit that is not in the pack.
- Say nothing about what the team intended, unless a pull request or issue in the pack says it.
- One or two sentences per field.
- If the evidence does not support a problem, answer "disputed" or "needs_context"."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["finding", "verdict", "claim", "impact", "action", "confidence", "evidence"],
    "properties": {
        "finding": {"type": "string"},
        "verdict": {"type": "string", "enum": list(VERDICTS)},
        "claim": {"type": "string"},
        "impact": {"type": "string"},
        "action": {"type": "string"},
        "confidence": {"type": "string", "enum": list(CONFIDENCES)},
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["note", "quote"],
                "properties": {"note": {"type": "string"}, "quote": {"anyOf": [{"type": "string"}, {"type": "null"}]}},
            },
        },
    },
}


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
    version = "1.0.0"
    type = "llm"
    level = 3
    stage = 2
    frame = "snapshot"
    consumes = needs("finding.ranked", "code.span") + optional("finding.triage", "drift.verdict")
    produces = ("judgment",)
    budget_tokens = 300_000

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"top_n": ctx.repo.limit("judge_top_n", 10), "snapshots": ctx.repo.limit("model_snapshots", ["head"])}

    def run(self, ctx: RunContext) -> None:
        if not in_model_snapshots(ctx):
            return
        spans = {n.id: n for n in ctx.inputs("code.span")}
        triage = {n.payload["finding"]: n for n in ctx.inputs("finding.triage")}
        drift = self._drift_verdicts(ctx)
        asked = kept = refused = 0
        for ranked in top_ranked(ctx, ctx.repo.limit("judge_top_n", 10)):
            candidate = ctx.board.get(ranked.payload["finding"])
            if candidate is None:
                ctx.reject("item", "the finding.candidate of the ranked note is not on the board", "finding.ranked",
                           ranked.summary)
                continue
            if candidate.payload.get("analysis_status") == "not_analysed":
                continue  # the finding only says that a source is missing: nothing to judge
            used_spans, entries, pack = self._pack(ctx, ranked, candidate, spans, triage, drift)
            key = input_key(ctx, pack)
            old = earlier(ctx, ranked, key)
            if old:
                ctx.keep(old[0])
                kept += 1
                continue
            try:
                result = ctx.models.claude(
                    system=SYSTEM, user=json.dumps({"finding": candidate.id, "pack": entries}, ensure_ascii=False),
                    schema=SCHEMA, fake=partial(_fake, candidate, used_spans), max_tokens=2000, effort="low")
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "judgment", ranked.summary)
                refused += 1
                continue
            asked += 1
            answer = result.data
            claim = str(answer.get("claim", ""))
            if answer.get("verdict") not in VERDICTS or answer.get("confidence") not in CONFIDENCES:
                ctx.reject("note", "the answer has an unknown verdict or confidence", "judgment", claim)
                refused += 1
                continue
            evidence = [{"note": str(e.get("note", "")), "quote": e.get("quote") or None}
                        for e in answer.get("evidence") or [] if isinstance(e, dict)]
            if not evidence:
                ctx.reject("note", "the answer cites no evidence", "judgment", claim)
                refused += 1
                continue
            note = ctx.emit(
                ctx.note("judgment", f"{answer['verdict'].replace('_', ' ').capitalize()}: {claim}", candidate.subject,
                         {"finding": candidate.id, "verdict": answer["verdict"], "claim": claim,
                          "impact": answer.get("impact"), "action": answer.get("action"),
                          "confidence": answer["confidence"], "evidence": evidence, "model": result.model,
                          "input_key": key}),
                sources=[ranked, candidate, *used_spans], pack=pack)
            if note is None:
                refused += 1
                continue
            for cited in sorted({e["note"] for e in evidence}):
                ctx.relate(note, cited, "evidence")
        ctx.log(f"{asked} findings judged, {kept} kept from an earlier run, {refused} answers refused before the gate")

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
    def _pack(ctx: RunContext, ranked: Note, candidate: Note, spans: dict[str, Note], triage: dict[str, Note],
              drift: list[tuple[float, Note, set[str]]]) -> tuple[list[Note], list[dict[str, Any]], list[Note]]:
        """The evidence pack of one finding: the spans used, the entries the model sees, and the notes behind them."""
        relations = ctx.board.outgoing(candidate.id, "evidence")
        order = {(loc["path"], loc["start"]): i for i, loc in enumerate(candidate.payload.get("locations", []))}
        used_spans = sorted(
            {spans[r.dst].id: spans[r.dst] for r in relations if r.dst in spans}.values(),
            key=lambda s: (order.get((s.payload["path"], s.payload["start"]), len(order)), s.id))[:MAX_SPANS]
        entries = [pack_entry(ranked), pack_entry(candidate), *(span_entry(s) for s in used_spans)]
        pack = [ranked, candidate, *used_spans]
        graph_ids = sorted({r.dst for r in relations if r.dst not in spans})
        for graph in ctx.board.get_many(graph_ids):
            if graph.kind != "code.dependency_graph":
                continue
            selectors = {r.selector for r in relations if r.dst == graph.id and r.selector}
            selectors.update(candidate.payload.get("graph_selectors", []))
            entries.append(pack_entry(graph, {"selectors": sorted(selectors)}))
            pack.append(graph)
        if candidate.id in triage:
            entries.append(pack_entry(triage[candidate.id]))
            pack.append(triage[candidate.id])
        modules = set(candidate.payload.get("modules", [])) | set(module_refs(candidate))
        for verdict in [d[1] for d in drift if d[2] & modules][:MAX_DRIFT_VERDICTS]:
            entries.append(pack_entry(verdict))
            pack.append(verdict)
        return used_spans, entries, pack
