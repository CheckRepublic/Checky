"""tone.comment: the decision model reads the tone of one sampled pull request comment.

Two questions per comment: is the tone warm, neutral, tense or unclear, and does the comment thank or praise a person
or their work. Plain criticism of code is neutral: a review is there to find problems. The model sees the cleaned
text (no code, no quote, no link, every login as ``@someone``) and the sort of comment, nothing else: no login and
no pull request number go out (docs/adr/0314).

Same input, no new call: the comment note is unchanged, and the thinker has the same version and the same models.
Reactions are not part of the comment note, so a new reaction asks nothing. Within one run the same text is asked
once ("LGTM" is one call for every LGTM).
"""

from __future__ import annotations

import re
from functools import partial
from typing import Any

from checky.board.model import Note, canonical
from checky.llm.gateway import ModelRefused, ModelResult, check_answers
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers.model_support import answer_of, earlier, input_key

QUESTIONS: dict[str, dict[str, Any]] = {
    "tone": {
        "type": "choice",
        "instructions": "A comment one developer wrote on another developer's pull request. What is its tone towards "
                        "the people it addresses?",
        "criteria": {
            "warm": "Friendly or appreciative: thanks, praise, encouragement, an offer to help.",
            "neutral": "Matter of fact. Includes plain criticism of the code, a request for a change, a question or "
                       "a short approval such as LGTM.",
            "tense": "Dismissive, sarcastic, impatient or aimed at the person rather than the code.",
            "unclear": "Too short or too dependent on context to tell.",
        },
    },
    "thanks": {
        "type": "noul",
        "instructions": "Does the comment thank or praise a person or their work?",
        "criteria": {"true": "It thanks or praises a person or what they did.",
                     "false": "It does neither, or it only thanks a tool or a bot."},
    },
}
# The fake gateway: words of thanks or praise give "warm", a short list of harsh words "tense", the rest is neutral.
FAKE_WARM = re.compile(r"\b(thanks?|thank you|thx|great|nice|awesome|excellent|well done|good job|love|kudos|"
                       r"appreciate\w*)\b", re.IGNORECASE)
FAKE_TENSE = re.compile(r"\b(stupid|nonsense|terrible|ridiculous|useless|awful|garbage|lazy|again\?|seriously\?)",
                        re.IGNORECASE)


def comment_state(comment: Note) -> str:
    """What the decision model reads: the cleaned text and the sort of comment."""
    return canonical({"text": comment.payload["text"], "type": comment.payload["type"]})


def _memo_key(comment: Note) -> str:
    return canonical([" ".join(comment.payload["text"].lower().split()), comment.payload["type"]])


def _fake(comment: Note) -> dict[str, dict[str, Any]]:
    text = comment.payload["text"]
    thanks = bool(FAKE_WARM.search(text))
    tone = "tense" if FAKE_TENSE.search(text) else "warm" if thanks else "neutral"
    return {"tone": {"choice": tone, "confidence": 0.8}, "thanks": {"noul": 0.9 if thanks else 0.1}}


class ToneComment(Thinker):
    id = "tone.comment"
    version = "1.0.0"
    type = "decision_model"
    level = 2
    stage = 5
    frame = "repo"
    consumes = needs("github.comment")
    produces = ("comment.tone",)
    # one small request per sampled comment: 400 a quarter, about 300 tokens each. The spending limit of the
    # provider is the real guard, this one only stops a run that went wrong.
    budget_tokens = 5_000_000
    model_use = (
        "Reads the tone of one sampled pull request comment and whether it thanks someone. Review language is too "
        "varied for a word list: plain criticism of code is not hostility."
    )

    def run(self, ctx: RunContext) -> None:
        asked = kept = refused = 0
        missing = []
        # keep first, then ask: a stop at one comment must not hide the answers of the comments after it
        for comment in sorted(ctx.inputs("github.comment"), key=lambda n: (n.payload["comment_id"], n.id)):
            key = input_key(ctx, [comment])
            old = earlier(ctx, comment, key)
            if old:
                ctx.keep(old[0])
                kept += 1
            else:
                missing.append((comment, key))
        # an answer, or the reason it was refused: a refused "LGTM" is not paid again for the next LGTM of the run
        memo: dict[str, ModelResult | str] = {}
        first = {_memo_key(comment): comment for comment, _ in reversed(missing)}  # one request per text
        ctx.models.jev_ahead([(comment_state(comment), QUESTIONS) for comment in first.values()])
        for done, (comment, key) in enumerate(missing):
            ctx.progress(done, len(missing))
            what = f"Comment {comment.payload['comment_id']}"
            result = memo.get(_memo_key(comment))
            if result is None:
                try:
                    result = ctx.models.jev(state=comment_state(comment), questions=QUESTIONS,
                                            fake=partial(_fake, comment))
                except ModelRefused as err:  # one unusable answer must not cost the others
                    result = str(err)
                else:
                    asked += 1
                    problem = check_answers(QUESTIONS, result.data)
                    if problem:
                        result = f"the answer has a value that cannot be used: {problem}"
                memo[_memo_key(comment)] = result
            if isinstance(result, str):
                ctx.reject("answer", result, "comment.tone", what)
                refused += 1
                continue
            tone, thanks = answer_of(result, "tone"), answer_of(result, "thanks")
            p = comment.payload
            note = ctx.emit(
                ctx.note("comment.tone", f"The decision model reads the tone of a comment on pull request "
                                         f"#{p['number']} as \"{tone['choice']}\".",
                         comment.subject,
                         {"comment": comment.id, "number": p["number"], "merged_at": p["merged_at"],
                          "tone": tone["choice"], "confidence": tone["confidence"], "thanks": thanks["noul"],
                          "model": result.model, "input_key": key},
                         valid_from=comment.valid_from),
                sources=[comment])
            if note is None:
                refused += 1
        ctx.log(f"{asked} comments asked, {len(missing) - asked - refused} answered from the same text, {kept} kept "
                f"from an earlier run, {refused} answers refused")
