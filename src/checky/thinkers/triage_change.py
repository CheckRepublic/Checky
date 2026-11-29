"""triage.change: the decision model sorts every change into one of four sorts, before a larger model reads any.

From the title and the start of the pull request text it picks one: the change makes an architecture
decision, a feature or product decision, no decision, or the text does not say enough. The answer is a
note next to the change. ``adr.retro`` reads on only what is "architecture" or "unclear", so the larger
model sees a small part of the history. A change sorted as "feature" or "none" is counted, not dropped
without a trace: the decisions page says how many changes were checked and what they were.

An answer is used only when its choice is one of the four and its confidence is a number from 0 to 1
(``checky.llm.gateway.check_answers``). Any other answer is recorded as refused, and no note is written.

Same input (the model is not asked again): the change note is unchanged, and the thinker has the same
version and the same models. See docs/adr/0267.
"""

from __future__ import annotations

import re
from functools import partial
from typing import Any

from checky.board.model import Note, canonical
from checky.llm.gateway import ModelRefused, check_answers
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers.model_support import answer_of, compact, earlier, input_key

PASSED = ("architecture", "unclear")  # the sorts a larger model reads on
QUESTIONS: dict[str, dict[str, Any]] = {
    "sort": {
        "type": "choice",
        "instructions": "What does this change decide for the codebase it was merged into?",
        "criteria": {
            "architecture": "An architecture decision. One of: structure (which modules exist, what they may know "
                            "of each other, where boundaries lie), technology (a framework, a library, a build or "
                            "runtime means is chosen or replaced), convention (a rule later code must follow: API "
                            "style, path scheme, layering), cross-cutting (a property of the whole system: "
                            "authorisation, persistence, scaling, security).",
            "feature": "A feature or product decision: what the product does for its users is new or different. "
                       "The change follows the structure, the technology and the conventions that were there.",
            "none": "No decision: a bug fix, a version bump, a test, a text, a clean-up or a small refactoring.",
            "unclear": "The title and the text do not say enough to tell.",
        },
    },
}
# The fake gateway calls a change an architecture decision when its title has one of these words, and
# "unclear" when it has a pull request with a text: so a run without a key passes changes on too.
FAKE_WORDS = re.compile(
    r"\b(migrat\w*|replac\w*|switch\w*|introduc\w*|adopt\w*|deprecat\w*|convert\w*|enforc\w*|standardi[sz]\w*"
    r"|unif(?:y|ies|ied)|consolidat\w*|extract\w*|split\w*|convention\w*|instead of|drop\w* support)\b", re.IGNORECASE)


def change_state(change: Note) -> str:
    """What the decision model reads: the title, the start of the pull request text and how wide the change is."""
    p = change.payload
    return canonical(compact({"title": p["title"], "text": p.get("intent", ""), "labels": p.get("labels", []),
                              "files": p.get("files", 0), "modules": p.get("modules", [])}))


def _fake(change: Note) -> dict[str, dict[str, Any]]:
    p = change.payload
    title = str(p.get("title") or "")
    described = bool(p.get("pr_number")) and len(str(p.get("intent") or "")) > len(title) + 2
    sort = "architecture" if FAKE_WORDS.search(title) else "unclear" if described else "none"
    return {"sort": {"choice": sort, "confidence": 0.8}}


class TriageChange(Thinker):
    id = "triage.change"
    version = "1.0.0"
    type = "decision_model"
    level = 2
    stage = 3
    frame = "repo"
    consumes = needs("change")
    produces = ("change.triage",)
    # one small request per change: Artemis has 6,300 changes of about 700 tokens. The spending limit of
    # the provider is the real guard, this one only stops a run that went wrong.
    budget_tokens = 12_000_000
    timeout_seconds = 3 * 3600  # sorts every change of the history: 19 minutes on Artemis with the live model
    model_use = (
        "Sorts every merged change with one choice question: architecture decision, feature decision, no "
        "decision or unclear. Keywords in the title missed decisions, so the pull request text has to be read."
    )

    def run(self, ctx: RunContext) -> None:
        asked = kept = refused = 0
        counts = dict.fromkeys(QUESTIONS["sort"]["criteria"], 0)
        missing = []
        # keep first, then ask: a stop at one change must not hide the answers of the changes after it
        for change in sorted(ctx.inputs("change"), key=lambda n: (n.payload["change_id"], n.id)):
            key = input_key(ctx, [change])
            old = earlier(ctx, change, key)
            if old:
                ctx.keep(old[0])
                counts[old[0].payload["sort"]] += 1
                kept += 1
            else:
                missing.append((change, key))
        ctx.models.jev_ahead([(change_state(change), QUESTIONS) for change, _ in missing])
        for done, (change, key) in enumerate(missing):
            ctx.progress(done, len(missing))
            what = f"Change {change.payload['change_id']}"
            try:
                result = ctx.models.jev(state=change_state(change), questions=QUESTIONS, fake=partial(_fake, change))
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "change.triage", what)
                refused += 1
                continue
            asked += 1
            problem = check_answers(QUESTIONS, result.data)
            if problem:
                ctx.reject("answer", f"the answer has a value that cannot be used: {problem}", "change.triage", what)
                refused += 1
                continue
            answer = answer_of(result, "sort")
            sort = answer["choice"]
            note = ctx.emit(
                ctx.note("change.triage", f"{what} is sorted as \"{sort}\" for the search for architecture decisions.",
                         change.subject,
                         {"change": change.id, "change_id": change.payload["change_id"], "sort": sort,
                          "confidence": answer["confidence"], "model": result.model, "input_key": key},
                         valid_from=change.valid_from),
                sources=[change])
            if note is None:
                refused += 1
            else:
                counts[sort] += 1
        ctx.log(f"{asked} changes sorted, {kept} kept from an earlier run, {refused} answers refused: "
                + ", ".join(f"{count} {sort}" for sort, count in counts.items()))
