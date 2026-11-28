"""feed.pull_review: how merged pull requests were reviewed, from ``reviews.jsonl`` that ``checky fetch`` fills.

A feeder of its own and not a part of feed.github: the notes of feed.github feed model thinkers, and a new field
there would run them again on every board (docs/adr/0280).
"""

from __future__ import annotations

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker
from checky.sources import hash_files, read_jsonl, repo_url

FILE = "reviews.jsonl"
COUNTS = ("additions", "deletions", "changed_files", "approvals", "changes_requested", "review_comments",
          "bot_review_comments", "review_threads", "comments", "reviews")


class FeedPullReview(Thinker):
    id = "feed.pull_review"
    version = "1.0.0"
    type = "feeder"
    level = 0
    stage = 3
    frame = "repo"
    sources = ("GitHub cache",)
    produces = ("github.review",)

    def fingerprint(self, ctx: RunContext) -> str:
        return hash_files([ctx.repo.cache_path() / FILE])

    def run(self, ctx: RunContext) -> None:
        path = ctx.repo.cache_path() / FILE
        if not path.exists():
            ctx.log(f"no {FILE} in {path.parent}, run `checky fetch {ctx.repo.name} --what reviews` with a GitHub "
                    "login; nothing to feed")
            return
        rows = {r["number"]: r for r in read_jsonl(path) if isinstance(r.get("number"), int)}
        for number in sorted(rows):
            row = rows[number]
            if not row.get("merged_at"):
                ctx.reject("github.review", f"pr {number} has no merged_at")
                continue
            payload = {
                "number": number, "author": row.get("author") or "",
                "author_type": "Bot" if row.get("author_type") == "Bot" else "User",
                "merged_by": row.get("merged_by") or None, "merged_by_type": row.get("merged_by_type") or None,
                "created_at": row.get("created_at") or "", "merged_at": row["merged_at"],
                **{key: row[key] if isinstance(row.get(key), int) else 0 for key in COUNTS},
                "approvers": sorted(row.get("approvers") or []), "reviewers": sorted(row.get("reviewers") or []),
                "reviews_complete": row.get("reviews_complete") is not False,
                "url": f"{repo_url(ctx.repo.github)}/pull/{number}",
            }
            who = payload["author"]
            subjects = [subject("pr", str(number))] + ([subject("person", who)] if who else [])
            ctx.emit(ctx.note("github.review", _summary(payload), subjects, payload, valid_from=payload["merged_at"],
                              locator={"url": payload["url"]}))
        ctx.log(f"{len(ctx.notes)} notes from {path}")


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


def _summary(p: dict) -> str:
    merged = f" by {p['merged_by']}" if p.get("merged_by") else ""
    return (f"Pull request #{p['number']} was merged{merged} on {p['merged_at'][:10]} with "
            f"{_plural(p['approvals'], 'approval')}, {_plural(p['review_comments'], 'review comment')} and "
            f"{p['additions'] + p['deletions']} changed lines.")
