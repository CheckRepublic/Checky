"""feed.ci: CI runs, releases and deployments from the cache that ``checky fetch`` fills.

A release is a tag the team published. It is not a record that anything went to production, and the
summary says only what the data says. A deployment keeps its environment.
"""

from __future__ import annotations

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker
from checky.sources import hash_files, read_jsonl, repo_url, short

FILES = ("runs.jsonl", "releases.jsonl", "deployments.jsonl")


class FeedCi(Thinker):
    id = "feed.ci"
    version = "1.0.0"
    type = "feeder"
    level = 0
    stage = 3
    frame = "repo"
    sources = ("GitHub cache",)
    produces = ("ci.run", "deploy.event")

    def fingerprint(self, ctx: RunContext) -> str:
        return hash_files(ctx.repo.cache_path() / name for name in FILES)

    def run(self, ctx: RunContext) -> None:
        folder = ctx.repo.cache_path()
        if not any((folder / name).exists() for name in FILES):
            ctx.log(f"no runs.jsonl, releases.jsonl or deployments.jsonl in {folder}, run `checky fetch {ctx.repo.name}`; nothing to feed")
            return
        base = repo_url(ctx.repo.github)
        for row in sorted(read_jsonl(folder / "runs.jsonl"), key=lambda r: (r.get("created_at", ""), r.get("run_id", 0))):
            if not isinstance(row.get("run_id"), int) or not row.get("created_at"):
                ctx.reject("ci.run", "run without run_id or created_at")
                continue
            sha = row.get("head_sha") or ""
            payload = {"run_id": row["run_id"], "workflow": row.get("workflow") or "", "conclusion": row.get("conclusion") or "",
                       "head_sha": sha, "created_at": row["created_at"], "event": row.get("event") or "",
                       "url": row.get("url") or f"{base}/actions/runs/{row['run_id']}"}
            summary = (f"CI workflow \"{short(payload['workflow'], 60)}\" ended with {payload['conclusion'] or 'no result'}"
                       f" on commit {sha[:7] or 'unknown'} on {row['created_at'][:10]}.")
            ctx.emit(ctx.note("ci.run", summary, [subject("commit", sha) if sha else subject("repo", ctx.repo.name)], payload,
                              valid_from=row["created_at"], locator=_locator(sha, payload["url"])))
        for name in ("releases.jsonl", "deployments.jsonl"):
            for row in sorted(read_jsonl(folder / name), key=lambda r: (r.get("created_at", ""), r.get("name", ""), r.get("sha", ""))):
                self._deploy(ctx, row, base)
        ctx.log(f"{len(ctx.notes)} notes from {folder}")

    def _deploy(self, ctx: RunContext, row: dict, base: str) -> None:
        kind = row.get("type")
        if kind not in ("release", "deployment") or not row.get("created_at"):
            ctx.reject("deploy.event", "row without a known type or created_at")
            return
        sha, day = row.get("sha") or "", row["created_at"][:10]
        env = row.get("environment") or None
        payload = {"type": kind, "name": row.get("name") or "", "sha": sha, "created_at": row["created_at"],
                   "environment": env if kind == "deployment" else None, "url": row.get("url") or base}
        if kind == "release":
            summary = f"Release {payload['name']} was published on {day}; the data does not say whether it was deployed."
        else:
            summary = (f"Deployment to the environment \"{env or 'unknown'}\" was created on {day}"
                       f" for commit {sha[:7] or 'unknown'}.")
        ctx.emit(ctx.note("deploy.event", summary, [subject("commit", sha) if sha else subject("repo", ctx.repo.name)], payload,
                          valid_from=row["created_at"], locator=_locator(sha, payload["url"])))


def _locator(sha: str, url: str) -> dict:
    return {k: v for k, v in (("commit", sha), ("url", url)) if v}
