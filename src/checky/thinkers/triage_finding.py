"""triage.finding: the decision model pre-sorts the top findings of a snapshot.

For every finding it answers two typed questions in one call: is this a plausible problem,
and how severe is it. The answer is a note next to the finding. Rank and score stay as
rank.score wrote them: a model never changes the set or the order of the findings.

An answer is used only when its values are valid (``checky.llm.gateway.check_answers``): the
probability and the confidence are finite numbers from 0 to 1, and the score lies on the five
levels of the question. Any other answer is recorded as refused, and no note is written.

Same input (the model is not asked again): the candidate is unchanged, and the thinker has the same
version and the same models. The model reads the candidate only, so the note is derived from the
candidate, and a finding that moves to another rank keeps its answer (docs/adr/0223).
"""

from __future__ import annotations

from functools import partial
from typing import Any

from checky.board.model import Note, canonical
from checky.llm.gateway import ModelRefused, check_answers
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


# The fixed answer of the fake gateway. It reads the candidate only, like the key of an answer: a board that
# kept an answer and a fresh board then show the same level, whatever the ranking is configured to.
_FAKE_LEVEL = {"rule_violation": 4.0, "cycle.module": 4.0, "hotspot": 3.0}


def _fake(candidate: Note) -> dict[str, dict[str, Any]]:
    level = _FAKE_LEVEL.get(str(candidate.payload.get("detector")), 2.0)
    return {"plausible": {"noul": 0.9}, "severity": {"score": level, "confidence": 0.8}}


class TriageFinding(Thinker):
    id = "triage.finding"
    version = "1.2.1"
    type = "decision_model"
    level = 2
    stage = 2
    frame = "snapshot"
    consumes = needs("finding.ranked")
    produces = ("finding.triage",)
    budget_tokens = 200_000
    model_use = (
        "Answers two typed questions per top finding: is it a plausible problem, and how severe. That takes "
        "judgment, and the answer never moves the rank."
    )

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"top_n": ctx.repo.limit("triage_top_n", 40), "snapshots": ctx.repo.limit("model_snapshots", ["head"])}

    def run(self, ctx: RunContext) -> None:
        if not in_model_snapshots(ctx):
            return
        asked = kept = refused = 0
        missing = []
        # keep first, then ask: a stop at one finding must not hide the answers of the findings after it
        for ranked in top_ranked(ctx, ctx.repo.limit("triage_top_n", 40)):
            candidate = ctx.board.get(ranked.payload["finding"])
            if candidate is None:
                ctx.reject("item", "the finding.candidate of the ranked note is not on the board", "finding.ranked",
                           ranked.summary)
                continue
            if candidate.payload.get("analysis_status") == "not_analysed":
                continue  # the finding only says that a source is missing: nothing to assess
            key = input_key(ctx, [candidate])  # the request holds the candidate and nothing of the ranked note
            old = earlier(ctx, candidate, key)
            if old:
                ctx.keep(old[0])
                kept += 1
            else:
                missing.append((ranked, candidate, key))
        ctx.models.jev_ahead([(finding_state(candidate), QUESTIONS) for _, candidate, _ in missing])
        for ranked, candidate, key in missing:
            try:
                result = ctx.models.jev(state=finding_state(candidate), questions=QUESTIONS,
                                        fake=partial(_fake, candidate))
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "finding.triage", ranked.summary)
                refused += 1
                continue
            asked += 1
            problem = check_answers(QUESTIONS, result.data)
            if problem:  # a probability above 1 or a level the scale does not have must not reach a note
                ctx.reject("answer", f"the answer has a value that cannot be used: {problem}", "finding.triage",
                           ranked.summary)
                refused += 1
                continue
            plausible = float(answer_of(result, "plausible")["noul"])
            severity = answer_of(result, "severity")
            # the model counts levels from 0, the note states severity from 1 to 5
            severity_score = round(float(severity["score"]) + 1, 2)
            note = ctx.emit(
                ctx.note("finding.triage", f"Triage of \"{ranked.payload['title']}\": plausible {plausible:.2f}, "
                                           f"severity {severity_score:g} of {len(QUESTIONS['severity']['criteria'])}.",
                         candidate.subject,
                         {"finding": candidate.id, "plausible": plausible, "severity_score": severity_score,
                          "severity_confidence": severity["confidence"], "model": result.model,
                          "input_key": key}),
                sources=[candidate],
            )
            if note is None:  # the note did not pass the schema of its kind
                refused += 1
        ctx.log(f"{asked} findings assessed, {kept} kept from an earlier run, {refused} answers refused")
