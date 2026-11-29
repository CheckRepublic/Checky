"""feed.git: commits of the default branch and the file tree of every snapshot.

A thinker has one frame type, and this feeder writes two kinds. It runs in the frame
``repo`` and writes the ``repo.snapshot`` notes of all snapshot frames itself. The runner
assigns the notes of a run to the frame of the run, so all snapshot notes sit in the frame
``repo``. A thinker that needs "its" snapshot consumes ``own("repo.snapshot")``: it sees only
the note with ``payload["commit"] == ctx.frame.commit``, and a new head is no new input for an
older snapshot. It names that note as the source of what it writes. See docs/adr/0030 and 0330.

The e-mail of the author is stored only as a hash. Subject, body and trailers are stored as
written, because later thinkers read markers in them.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from checky.board.model import Note, content_hash, subject
from checky.gitrepo import LogEntry, iso_utc
from checky.runner.manifest import RunContext, Thinker

MAX_FILES_PER_COMMIT = 300
MAX_BODY = 2000
MAX_BODY_REST = 20000  # what is kept of a longer message after the body, so a credit at its end is not lost
# The last "(#123)" of the subject, when no double quote follows it. Hadoop subjects go on after the
# number ("... (#9002). Contributed by X."). A quoted revert ('Revert "... (#123)"') names the pull
# request of another commit and must not match.
_PR = re.compile(r"\(#(\d+)\)(?=[^\"]*$)(?!.*\(#\d+\))")
_TRAILER = re.compile(r"^[A-Za-z][A-Za-z0-9-]*: \S")
_BY_TRAILER = re.compile(r"^[A-Za-z][A-Za-z-]*-by: \S", re.IGNORECASE)


def trailers(body: str) -> list[str]:
    """Trailer lines of a commit message: the last paragraph when every line of it is a
    trailer, plus every "...-by:" line anywhere (squash merges put co-authors in the middle)."""
    lines = [line.strip() for line in body.splitlines()]
    last: list[str] = []
    for line in reversed(lines):
        if not line:
            if last:
                break
            continue
        last.append(line)
    found = list(reversed(last)) if last and all(_TRAILER.match(line) for line in last) else []
    for line in lines:
        if _BY_TRAILER.match(line) and line not in found:
            found.append(line)
    return found


class FeedGit(Thinker):
    id = "feed.git"
    version = "1.2.0"  # 1.2.0: commit notes carry body_rest
    type = "feeder"
    level = 0
    stage = 1
    frame = "repo"
    sources = ("git clone",)
    produces = ("git.commit", "repo.snapshot")

    def fingerprint(self, ctx: RunContext) -> Any:
        cfg = ctx.repo
        return {
            "head": ctx.git.rev_parse(cfg.default_ref),
            "history_since": cfg.history_since,
            "snapshots": [[f.label, f.commit] for f in ctx.snapshot_frames()],
            "github": cfg.github,
            # everything that shapes the language, role and module of a file
            "files": content_hash({
                "languages": cfg.languages, "exclude": cfg.exclude, "generated": cfg.generated,
                "test_patterns": cfg.test_patterns,
                "source_roots": [r.model_dump() for r in cfg.source_roots],
                "modules": [m.model_dump() for m in cfg.modules],
            }),
        }

    def run(self, ctx: RunContext) -> None:
        cfg = ctx.repo
        commits = 0
        for entry in ctx.git.log(cfg.default_ref, since=cfg.history_since):
            ctx.emit(self._commit_note(ctx, entry))
            commits += 1
        ctx.log(f"{commits} commits since {cfg.history_since}")
        for frame in ctx.snapshot_frames():
            ctx.emit(self._snapshot_note(ctx, frame))

    def _commit_note(self, ctx: RunContext, entry: LogEntry) -> Note:
        date = iso_utc(entry.author_ts)
        pr = _PR.search(entry.subject)
        files = sorted(entry.files)
        payload = {
            "sha": entry.sha,
            "author_name": entry.author_name,
            "author_key": hashlib.sha256(entry.author_email.strip().lower().encode("utf-8")).hexdigest()[:16],
            "author_date": date,
            "subject": entry.subject,
            "body": entry.body[:MAX_BODY],
            "body_rest": entry.body[MAX_BODY:MAX_BODY + MAX_BODY_REST],
            "pr_number": int(pr.group(1)) if pr else None,
            "trailers": trailers(entry.body),
            "files": [{"path": p, "added": a, "deleted": d} for p, a, d in files[:MAX_FILES_PER_COMMIT]],
            "n_files": len(files),
            "is_merge": len(entry.parents) > 1,
        }
        subjects = [subject("commit", entry.sha)]
        if pr:
            subjects.append(subject("pr", pr.group(1)))
        summary = f"Commit {entry.sha[:10]} by {entry.author_name} on {date[:10]}: {entry.subject[:200]}"
        overflow = files[MAX_FILES_PER_COMMIT:]
        return ctx.note("git.commit", summary, subjects, payload, valid_from=date,
                        locator=_locator(ctx, entry.sha, "commit"),
                        attachment={"remaining_files": overflow} if overflow else None)

    def _snapshot_note(self, ctx: RunContext, frame: Any) -> Note:
        cfg = ctx.repo
        files: list[dict[str, Any]] = []
        by_language: dict[str, dict[str, int]] = {}
        by_role: dict[str, int] = {}
        for entry in ctx.git.ls_tree(frame.commit):
            language = cfg.language_of(entry.path)
            role = cfg.role_of(entry.path)
            module, _group = cfg.module_of(entry.path)
            files.append({"path": entry.path, "blob": entry.blob, "size": entry.size, "language": language,
                          "role": role, "module": module})
            by_role[role] = by_role.get(role, 0) + 1
            if language:
                stats = by_language.setdefault(language, {"files": 0, "bytes": 0})
                stats["files"] += 1
                stats["bytes"] += entry.size
                stats[role] = stats.get(role, 0) + 1
        payload = {"label": frame.label, "commit": frame.commit, "date": frame.date, "files": len(files),
                   "by_language": dict(sorted(by_language.items())), "by_role": dict(sorted(by_role.items()))}
        summary = (f"File tree of {cfg.name} at {frame.label} ({frame.commit[:10]}, {frame.date[:10]}): "
                   f"{len(files)} files, {by_role.get('production', 0)} production, {by_role.get('test', 0)} test")
        return ctx.note("repo.snapshot", summary, [subject("repo", cfg.name)], payload, valid_from=frame.date,
                        locator=_locator(ctx, frame.commit, "tree"), attachment={"files": files})


def _locator(ctx: RunContext, sha: str, what: str) -> dict[str, Any]:
    locator: dict[str, Any] = {"commit": sha}
    if ctx.repo.github:
        locator["url"] = f"https://github.com/{ctx.repo.github}/{what}/{sha}"
    return locator
