"""triage.finding: the decision model pre-sorts the top findings of a snapshot.

For every finding it answers two typed questions in one call: is this a plausible problem,
and how severe is it. The answer is a note next to the finding. Rank and score stay as
rank.score wrote them: a model never changes the set or the order of the findings.

Same input (the model is not asked again): the ranked note and the candidate it points to
are unchanged, and the thinker has the same version and the same models.
"""

from __future__ import annotations

from functools import partial
from typing import Any

from checky.board.model import Note, canonical
from checky.llm.gateway import ModelRefused
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers.model_support import (
    answer_of,
    compact,
    earlier,
    in_model_snapshots,
    input_key,
    top_ranked,
)

QUESTIONS: dict[str, dict[str, Any]] = {
    "plausible": {
        "type": "noul",
        "instructions": "Is this finding a real, plausible problem in production code?",
        "criteria": {
            "true": "The measures describe a real structural or change risk in production code.",
            "false": "The finding is an artefact of tests, of generated code or of a measuring error.",
        },
    },
    "severity": {
        "type": "score",
        "instructions": "How severe is this finding for the people who change this code?",
        # ordered from the low end to the high end: position 0 is severity 1, position 4 is severity 5
        "criteria": [
            "Cosmetic. No effect on changes.",
            "Minor. Slows down work in one file.",
            "Moderate. Makes changes in one module harder or riskier.",
            "Major. Changes in one module regularly force changes in other modules.",
            "Critical. Blocks safe changes across several modules.",
        ],
    },
}


def finding_state(candidate: Note) -> str:
    """What the decision model reads: the candidate as compact JSON."""
    p = candidate.payload
    return canonical(compact({
        "title": p["title"], "detector": p["detector"], "category": p["category"], "measures": p.get("measures", {}),
        "modules": p.get("modules", []), "files": p.get("files", []), "locations": p.get("locations", [])[:3],
    }))


def _fake(ranked: Note) -> dict[str, dict[str, Any]]:
    severity = float(ranked.payload.get("factors", {}).get("severity", 0.5))
    return {"plausible": {"noul": 0.9}, "severity": {"score": float(round(4 * severity)), "confidence": 0.8}}


class TriageFinding(Thinker):
    id = "triage.finding"
    version = "1.0.0"
    type = "decision_model"
    level = 2
    stage = 2
    frame = "snapshot"
    consumes = needs("finding.ranked")
    produces = ("finding.triage",)
    budget_tokens = 200_000

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"top_n": ctx.repo.limit("triage_top_n", 40), "snapshots": ctx.repo.limit("model_snapshots", ["head"])}

    def run(self, ctx: RunContext) -> None:
        if not in_model_snapshots(ctx):
            return
        asked = kept = refused = 0
        for ranked in top_ranked(ctx, ctx.repo.limit("triage_top_n", 40)):
            candidate = ctx.board.get(ranked.payload["finding"])
            if candidate is None:
                ctx.reject("item", "the finding.candidate of the ranked note is not on the board", "finding.ranked",
                           ranked.summary)
                continue
            if candidate.payload.get("analysis_status") == "not_analysed":
                continue  # the finding only says that a source is missing: nothing to assess
            key = input_key(ctx, [ranked, candidate])
            old = earlier(ctx, ranked, key)
            if old:
                ctx.keep(old[0])
                kept += 1
                continue
            try:
                result = ctx.models.jev(state=finding_state(candidate), questions=QUESTIONS,
                                        fake=partial(_fake, ranked))
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "finding.triage", ranked.summary)
                refused += 1
                continue
            asked += 1
            plausible = answer_of(result, "plausible").get("noul")
            severity = answer_of(result, "severity")
            score = severity.get("score")
            # the model counts levels from 0, the note states severity from 1 to 5
            severity_score = round(float(score) + 1, 2) if isinstance(score, int | float) else None
            parts = [f"plausible {plausible:.2f}" if isinstance(plausible, int | float) else "plausibility unknown"]
            if severity_score is not None:
                parts.append(f"severity {severity_score:g} of 5")
            note = ctx.emit(
                ctx.note("finding.triage", f"Triage of \"{ranked.payload['title']}\": {', '.join(parts)}.",
                         candidate.subject,
                         {"finding": candidate.id, "plausible": plausible, "severity_score": severity_score,
                          "severity_confidence": severity.get("confidence"), "model": result.model,
                          "input_key": key}),
                sources=[ranked],
            )
            if note is None:  # the answer did not fit the schema, for example no probability
                refused += 1
        ctx.log(f"{asked} findings assessed, {kept} kept from an earlier run, {refused} answers refused")
