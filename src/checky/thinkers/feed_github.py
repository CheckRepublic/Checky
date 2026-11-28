"""feed.github: pull requests and issues from the cache that ``checky fetch`` fills."""

from __future__ import annotations

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker
from checky.sources import hash_files, read_jsonl, repo_url, short

FILES = (("pulls.jsonl", "github.pull_request", "pr", "Pull request"), ("issues.jsonl", "github.issue", "issue", "Issue"))
FIELDS = ("number", "title", "body", "body_rest", "author", "author_type", "labels", "state", "created_at", "closed_at",
          "merged_at", "merge_commit_sha", "approved", "url")


class FeedGithub(Thinker):
    id = "feed.github"
    version = "1.2.0"
    type = "feeder"
    level = 0
    stage = 1
    frame = "repo"
    sources = ("GitHub cache",)
    produces = ("github.pull_request", "github.issue")

    def fingerprint(self, ctx: RunContext) -> str:
        return hash_files(ctx.repo.cache_path() / name for name, *_ in FILES)

    def run(self, ctx: RunContext) -> None:
        folder = ctx.repo.cache_path()
        if not any((folder / name).exists() for name, *_ in FILES):
            ctx.log(f"no pulls.jsonl or issues.jsonl in {folder}, run `checky fetch {ctx.repo.name}`; nothing to feed")
            return
        for name, kind, ref_type, label in FILES:
            rows = {r["number"]: r for r in read_jsonl(folder / name) if isinstance(r.get("number"), int)}
            for number in sorted(rows):
                row = rows[number]
                if not row.get("created_at"):
                    ctx.reject(kind, f"{ref_type} {number} has no created_at")
                    continue
                payload = {k: row[k] for k in FIELDS if k in row}
                payload["title"] = payload.get("title") or ""
                payload["body"] = (payload.get("body") or "")[:4000]
                payload["body_rest"] = (payload.get("body_rest") or "")[:61536]  # what the cache holds after the limit
                payload["url"] = payload.get("url") or f"{repo_url(ctx.repo.github)}/{'pull' if ref_type == 'pr' else 'issues'}/{number}"
                who = payload.get("author") or ""
                subjects = [subject(ref_type, str(number))] + ([subject("person", who)] if who else [])
                ctx.emit(ctx.note(kind, _summary(label, payload), subjects, payload,
                                  valid_from=payload["created_at"], locator={"url": payload["url"]}))
        ctx.log(f"{len(ctx.notes)} notes from {folder}")


def _summary(label: str, p: dict) -> str:
    by = f" by {p['author']}" if p.get("author") else ""
    if p.get("merged_at"):
        end = f"merged on {p['merged_at'][:10]}"
    elif p.get("closed_at"):
        end = f"closed on {p['closed_at'][:10]}"
    else:
        end = f"opened on {p['created_at'][:10]}"
    return f"{label} #{p['number']} \"{short(p['title'])}\"{by}, {end}."
