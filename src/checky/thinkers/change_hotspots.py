"""change.hotspots: for each merged change, the ranked hotspot files it touched.

One note per merged change that touched a file of a ranked hotspot finding, in the repo frame. No model takes
part. news.facts counts these files for a pair and keeps one sentence with the first names ("... and 19 more"),
and no exported note holds the files of a change. So a view could say that a pull request touched 22 hotspot
files and could not list them. This thinker writes the list. See docs/adr/0351.

The hotspot files are the files of the ranked hotspot findings at the newest key snapshot, as news.facts takes
them. The changes are those merged in the twelve months up to the newest merge: a hotspot counts the commits of
twelve months, so an older change is no part of what made the file hot. The files of a change come from its
commits; a commit with many files holds the rest in its attachment.

The payload is the docstring of ``ChangeHotspots`` in ``checky.kinds.stage4``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs

MONTHS = 12
SOURCE_LIMIT = 30  # of the findings a note rests on, the first by rank; the change comes first


def _time(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).astimezone(UTC)


def _months_before(time: datetime, months: int) -> datetime:
    month = time.month - 1 - months
    year, month = time.year + month // 12, month % 12 + 1
    for day in range(time.day, 0, -1):
        try:
            return time.replace(year=year, month=month, day=day)
        except ValueError:
            continue
    raise AssertionError("unreachable")


class ChangeHotspots(Thinker):
    id = "change.hotspots"
    version = "1.0.0"
    type = "deterministic"
    level = 2
    stage = 4
    frame = "repo"
    consumes = needs("change", "git.commit", "finding.ranked")
    produces = ("change.hotspots",)

    def run(self, ctx: RunContext) -> None:
        snapshots = [f for f in ctx.snapshot_frames() if f.key_frame]
        if not snapshots:
            ctx.log("no key snapshot, no note")
            return
        head = snapshots[-1]
        ranked: dict[str, Note] = {}  # file path -> its ranked hotspot finding at the newest key snapshot
        for note in ctx.inputs("finding.ranked", frame=head.key):
            if note.payload.get("detector") == "hotspot":
                for about in note.subject:
                    if about["type"] == "file":
                        ranked[about["ref"]] = note
        merged = sorted(((t, n) for n in ctx.inputs("change") if (t := _time(n.payload.get("merged_at")))),
                        key=lambda item: (item[0], item[1].payload["change_id"]))
        if not ranked or not merged:
            ctx.log(f"{len(ranked)} ranked hotspot files and {len(merged)} merged changes, no note")
            return
        since = _months_before(merged[-1][0], MONTHS)
        commits = {n.payload["sha"]: n for n in ctx.inputs("git.commit")}
        written = 0
        for time, change in merged:
            if time <= since:
                continue
            paths = self._paths(ctx, change, commits) & ranked.keys()
            if not paths:
                continue
            hit = sorted(paths, key=lambda path: (ranked[path].payload.get("rank") or 0, path))
            self._write(ctx, change, hit, ranked, head.label)
            written += 1
        ctx.log(f"{written} changes of the last {MONTHS} months touched one of the {len(ranked)} ranked hotspot "
                f"files at {head.label}")

    @staticmethod
    def _paths(ctx: RunContext, change: Note, commits: dict[str, Note]) -> set[str]:
        """The files of a change, from its commits (as news.facts reads them)."""
        paths: set[str] = set()
        for sha in change.payload.get("commits") or ():
            note = commits.get(sha)
            if note is None:
                continue
            files = [f["path"] for f in note.payload.get("files") or ()]
            if note.payload.get("n_files", 0) > len(files):  # the payload holds the first files only
                rest = (ctx.attachment(note) or {}).get("remaining_files")
                if rest is None:  # a commit stored before the rest was attached
                    rest = ctx.git.commit_stats(sha)
                files = [*files, *(item[0] for item in rest)]
            paths.update(files)
        return paths

    @staticmethod
    def _write(ctx: RunContext, change: Note, hit: list[str], ranked: dict[str, Note], snapshot: str) -> None:
        p = change.payload
        files = []
        for path in hit:
            finding = ranked[path]
            module = next((s["ref"] for s in finding.subject if s["type"] == "module"), "")
            files.append({"name": path.rsplit("/", 1)[-1], "module": module, "rank": finding.payload.get("rank"),
                          "score": finding.payload.get("score"), "path": path, "finding": finding.id})
        number = p.get("pr_number")
        who = f"Pull request #{number}" if number else f"Change {p['change_id']}"
        names = ", ".join(f["name"] for f in files)
        summary = (f"{who} touched {len(files)} of the {len(ranked)} ranked hotspot files at {snapshot}: {names}.")
        payload = {"change_id": p["change_id"], "pr_number": number, "title": p.get("title") or "",
                   "merged_at": p["merged_at"], "snapshot": snapshot, "ranked": len(ranked), "touched": len(files),
                   "files": files}
        about = [s for s in change.subject if s["type"] in ("pr", "commit")] or [subject("repo", ctx.repo.name)]
        about += [subject("file", path) for path in hit]
        sources = [change, *(ranked[path] for path in hit[:SOURCE_LIMIT])]
        ctx.emit(ctx.note("change.hotspots", summary, about, payload, valid_from=p["merged_at"]), sources=sources)
