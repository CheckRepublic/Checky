"""review.depth: how each change that came from a pull request was reviewed. No model takes part.

One note per change with a pull request number and a row in ``reviews.jsonl``. A lone commit and a pull
request the cache does not hold get no note, so a missing cache never reads as "not reviewed". The views and
the report count the changes with a note as the base of every review rate.

Changed lines are the additions and deletions GitHub reports for the pull request. Only when the row has none
does the sum of the commit numstat stand in. The lines per module come from the numstat in any case, because
GitHub reports no split by file here. See docs/adr/0281.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker, needs, optional

THRESHOLDS = ("review_thin_max_approvals", "review_thin_max_comments_per_100", "review_thin_min_lines")


def thinly_reviewed(approvals: int, comments_per_100_lines: float | None, changed_lines: int,
                    thresholds: dict[str, Any]) -> bool:
    """The one rule for "thinly reviewed": a change of some size that at most one person approved and that drew
    next to no inline review comment. A small change needs no discussion, so it never counts as thin."""
    return (changed_lines >= thresholds["review_thin_min_lines"]
            and approvals <= thresholds["review_thin_max_approvals"]
            and (comments_per_100_lines or 0.0) <= thresholds["review_thin_max_comments_per_100"])


def _date(value: str) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}{'' if count == 1 else 's'}"


class ReviewDepth(Thinker):
    id = "review.depth"
    version = "1.1.0"
    type = "deterministic"
    level = 1
    stage = 3
    frame = "repo"
    consumes = needs("change", "github.review") + optional("github.pull_request", "git.commit")
    produces = ("change.review",)

    def fingerprint(self, ctx: RunContext) -> Any:
        thresholds = ctx.settings["ranking"]["thresholds"]
        return {"thresholds": {key: thresholds[key] for key in THRESHOLDS},
                "modules": [pattern.model_dump() for pattern in ctx.repo.modules],
                "roles": [[root.model_dump() for root in ctx.repo.source_roots], ctx.repo.test_patterns,
                          ctx.repo.generated, ctx.repo.exclude]}

    def run(self, ctx: RunContext) -> None:
        thresholds = ctx.settings["ranking"]["thresholds"]
        reviews = {n.payload["number"]: n for n in ctx.inputs("github.review")}
        pulls = {n.payload["number"]: n for n in ctx.inputs("github.pull_request")}
        commits = {n.payload["sha"]: n.payload for n in ctx.inputs("git.commit")}
        modules: dict[str, str | None] = {}
        counts = {"lone": 0, "no_row": 0, "bots": 0, "thin": 0}
        for change in sorted(ctx.inputs("change"), key=lambda n: (n.payload["merged_at"], n.payload["change_id"])):
            p = change.payload
            number = p.get("pr_number")
            if number is None:
                counts["lone"] += 1
                continue
            if number not in reviews:
                counts["no_row"] += 1
                continue
            review = reviews[number]
            row = review.payload
            added = deleted = 0
            module_added: dict[str, int] = {}
            file_added: dict[str, int] = {}
            for sha in p.get("commits", []):
                for item in commits.get(sha, {}).get("files", []):
                    path = item["path"]
                    added += item.get("added", 0)
                    deleted += item.get("deleted", 0)
                    if ctx.repo.role_of(path) != "production" or not item.get("added"):
                        continue
                    if path not in modules:
                        modules[path] = ctx.repo.module_of(path)[0]
                    file_added[path] = file_added.get(path, 0) + item["added"]
                    if modules[path]:
                        module_added[modules[path]] = module_added.get(modules[path], 0) + item["added"]
            github_lines = row["additions"] + row["deletions"]
            lines, source = (github_lines, "github") if github_lines or not added + deleted else (added + deleted, "git")
            pull = pulls.get(number)
            # the review row was read together with the merge, so its opening time comes first
            opened_at = row.get("created_at") or (pull.payload.get("created_at") if pull is not None else None) or None
            opened, merged = _date(opened_at or ""), _date(p["merged_at"])
            minutes = int((merged - opened).total_seconds() // 60) if opened and merged and merged >= opened else None
            per_100 = round(row["review_comments"] * 100 / lines, 3) if lines else None
            bot = row.get("author_type") == "Bot"
            # a cut-off review list can hold only bot reviews, so its comment count is a lower bound, not a zero
            complete = row.get("reviews_complete", True)
            thin = not bot and complete and thinly_reviewed(row["approvals"], per_100, lines, thresholds)
            counts["bots"] += bot
            counts["thin"] += thin
            payload = {
                "change_id": p["change_id"], "pr_number": number, "title": p.get("title") or "",
                "merged_at": p["merged_at"], "opened_at": opened_at,
                "author": row.get("author") or "", "merged_by": row.get("merged_by"), "bot": bot,
                "self_merge": bool(row.get("author")) and row.get("author") == row.get("merged_by"),
                "approvals": row["approvals"], "changes_requested": row["changes_requested"],
                "reviewers": len(row.get("reviewers", [])), "review_comments": row["review_comments"],
                "review_threads": row["review_threads"], "conversation_comments": row["comments"],
                "changed_lines": lines, "lines_source": source, "comments_per_100_lines": per_100,
                "minutes_to_merge": minutes, "thin": thin, "reviews_complete": complete,
                "modules": p.get("modules", []), "module_added": dict(sorted(module_added.items())),
                "file_added": dict(sorted(file_added.items())),
            }
            sources = [change, review] + ([pull] if pull is not None else [])
            subjects = [subject("pr", str(number))] + [s for s in change.subject if s["type"] == "module"]
            ctx.emit(ctx.note("change.review", _summary(payload), subjects, payload, valid_from=p["merged_at"]),
                     sources=sources)
        ctx.log(f"{len(ctx.notes)} changes with a review record, {counts['thin']} thinly reviewed, {counts['bots']} "
                f"opened by bots; no record for {counts['no_row']} pull requests outside the cache and "
                f"{counts['lone']} lone commits")


def _summary(p: dict[str, Any]) -> str:
    text = (f"Pull request #{p['pr_number']} was merged with {_plural(p['approvals'], 'approval')} and "
            f"{_plural(p['review_comments'], 'review comment')} on {p['changed_lines']} changed lines")
    if p["minutes_to_merge"] is not None:
        text += f", {p['minutes_to_merge']} minutes after it was opened"
    if p["bot"]:
        text += "; a bot opened it"
    elif p["thin"]:
        text += "; it counts as thinly reviewed"
    return text + "."
