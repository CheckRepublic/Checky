"""evidence.spans: the lines of code behind every finding and every drift item of a snapshot.

For each location of a candidate, and of a drift item of a pair that ends at this snapshot, the
lines are read from the snapshot commit and written as a ``code.span`` note. The candidate or
drift item gets an ``evidence`` relation to it. Two findings that point at the same lines with
the same role share one note.

A span holds at most ``span_max_lines`` lines (limit, default 60). A longer place is cut: ``end``
is then the last line shown, ``cut`` is true and ``full_end`` is the end the producer named.

A location whose file does not exist at the commit, or whose lines lie outside the file, is not
written. That is a fault of the thinker that named it. Such locations are counted, logged and
listed in the run record.
"""

from __future__ import annotations

from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional, own

LANGUAGES = {"java": "java", "ts": "typescript", "tsx": "typescript", "js": "javascript", "kt": "kotlin",
             "scala": "scala", "py": "python", "xml": "xml", "yml": "yaml", "yaml": "yaml", "json": "json",
             "gradle": "groovy", "md": "markdown"}
MAX_LISTED = 20  # dropped locations named in the run record


class EvidenceSpans(Thinker):
    id = "evidence.spans"
    version = "1.0.0"
    type = "deterministic"
    level = 0
    stage = 2
    frame = "snapshot"
    consumes = needs("finding.candidate") + own("repo.snapshot") + optional("drift.item")
    produces = ("code.span",)

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"github": ctx.repo.github, "max_lines": ctx.repo.limit("span_max_lines", 60)}

    def run(self, ctx: RunContext) -> None:
        snapshot = ctx.one("repo.snapshot")
        if snapshot is None:
            return
        commit, label = ctx.frame.commit, ctx.frame.label
        max_lines = ctx.repo.limit("span_max_lines", 60)
        holders = list(ctx.inputs("finding.candidate", frame=ctx.frame.key))
        holders += [n for n in ctx.inputs("drift.item") if n.payload.get("to_commit") == commit]
        files: dict[str, list[str] | None] = {}
        spans: dict[tuple[str, int, int, str], Note | None] = {}
        dropped: list[str] = []

        def lines_of(path: str) -> list[str] | None:
            if path not in files:
                try:
                    text = ctx.git.read(commit, path).decode("utf-8", errors="replace")
                except KeyError:
                    files[path] = None
                else:
                    lines = text.split("\n")
                    if lines and lines[-1] == "":
                        lines.pop()
                    files[path] = [line.rstrip("\r") for line in lines]
            return files[path]

        def span(place: dict[str, Any]) -> Note | None:
            path, role = place.get("path"), place.get("role") or ""
            start = place.get("start", place.get("line"))  # a single line may be given as "line"
            end = place.get("end", start)
            key = (path, start, end, role)
            if key in spans:
                return spans[key]
            spans[key] = None
            lines = lines_of(path) if isinstance(path, str) and path else None
            if (lines is None or not isinstance(start, int) or not isinstance(end, int)
                    or start < 1 or end < start or end > len(lines)):
                return None
            shown = min(end, start + max_lines - 1)
            url = (f"https://github.com/{ctx.repo.github}/blob/{commit}/{path}#L{start}-L{shown}"
                   if ctx.repo.github else "")
            payload = {"path": path, "start": start, "end": shown, "text": "\n".join(lines[start - 1:shown]),
                       "language": LANGUAGES.get(path.rsplit(".", 1)[-1].lower(), "") if "." in path else "",
                       "commit": commit, "url": url, "role": role}
            if shown < end:
                payload |= {"cut": True, "full_end": end}
            what = f"Line {start}" if start == shown else f"Lines {start} to {shown}"
            summary = f"{what} of {path} at {label}" + (f": {role}." if role else ".")
            locator = {"commit": commit, "path": path, "start": start, "end": shown, "url": url}
            spans[key] = ctx.emit(ctx.note("code.span", summary, [subject("file", path)], payload, locator=locator),
                                  sources=[snapshot])
            return spans[key]

        relations = 0
        for holder in holders:
            for place in holder.payload.get("locations", []):
                note = span(place)
                if note is None:
                    dropped.append(f"{holder.kind} {holder.finding_key or holder.id}: "
                                   f"{place.get('path')}:{place.get('start')}-{place.get('end')}")
                    continue
                ctx.relate(holder, note, "evidence")
                relations += 1
        for text in dropped[:MAX_LISTED]:
            ctx.reject("location", "the file or the lines do not exist at the snapshot commit", "code.span", text)
        written = sum(1 for note in spans.values() if note is not None)
        ctx.log(f"{label}: {written} spans for {len(holders)} findings and drift items, {relations} relations, "
                f"{len(dropped)} locations dropped")
