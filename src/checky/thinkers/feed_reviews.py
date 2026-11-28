"""feed.reviews: the verdicts humans gave on derived decisions, from the review log of the repository.

One note per line of the log, so the history of a decision stays readable: who said what, and when.
``in_force`` marks the line whose verdict holds. The subject names the decision and the pull requests,
issues and commits its sources stood for, so a decision frozen from this note can still cite them when
the notes it was written from are gone. See ``checky.reviews`` and docs/adr/0234.
"""

from __future__ import annotations

from typing import Any

from checky.board.model import ALWAYS, content_hash, subject
from checky.reviews import in_force, read_reviews
from checky.runner.manifest import RunContext, Thinker

WORDS = {"confirmed": "confirmed", "corrected": "confirmed with a correction", "rejected": "rejected",
         "withdrawn": "withdrew the verdict on"}


class FeedReviews(Thinker):
    id = "feed.reviews"
    version = "1.0.0"
    type = "feeder"
    level = 0
    stage = 3
    frame = "repo"
    sources = ("review log",)
    produces = ("adr.review",)

    def fingerprint(self, ctx: RunContext) -> Any:
        return content_hash(read_reviews(ctx.repo.reviews_path()), 32)

    def run(self, ctx: RunContext) -> None:
        entries = read_reviews(ctx.repo.reviews_path())
        holds = set(in_force(entries).values())
        for index, entry in enumerate(entries):
            refs = entry.get("refs") or {}
            subjects = [subject("adr", entry["adr_id"]),
                        *(subject("pr", str(n)) for n in refs.get("prs", [])),
                        *(subject("issue", str(n)) for n in refs.get("issues", [])),
                        *(subject("commit", str(sha)) for sha in refs.get("commits", []))]
            at = str(entry.get("at") or "")
            who = str(entry.get("reviewer") or "someone")
            summary = f"{who} {WORDS[entry['verdict']]} the derived decision {entry['adr_id']} on {at[:10]}."
            ctx.emit(ctx.note("adr.review", summary, subjects, {**entry, "line": index + 1, "in_force": index in holds},
                              valid_from=at or ALWAYS))
        ctx.log(f"{len(entries)} reviews, {len(holds)} in force")
