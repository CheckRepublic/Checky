"""drift.cause: the changes behind the new imports of a key pair, read by git blame. No model takes part.

One note per key pair, in the frame of that pair (the default ``detail`` "key" runs it on key pairs only). The
payload is the docstring of ``DriftCause`` in ``checky.kinds.stage3``. See docs/adr/0339.

Which items: the drift.item notes of the pair of the types ``new_usage`` and ``edge_targets``. Their locations
are import lines at the later snapshot (path and line). Other types are left out, also the api items that carry
a location: a handler line is no import a change added.

How: one ``git blame --line-porcelain <from>..<to>`` per file at the later commit, with one ``-L`` per line of
all items in that file. The range stops the walk at the earlier snapshot: a line that git marks as
``boundary`` was last touched at the earlier snapshot or before it and has no cause. A commit counts as after the
earlier snapshot when the earlier commit cannot reach it, so a commit of a pull request branch written before
the earlier snapshot and merged after it counts too.

From commit to change: a change note lists its commits (``change.commits``); a line that a merge commit itself
changed (a conflict fix) is mapped through the merge commit of the pull request (``github.pull_request``). A
commit that no change names has no cause: its subject is not read, since the subject of a merge commit holds
the login of the owner of the branch.

drift.item is not changed: its field ``changes`` stays empty, because a changed drift item would ask the
model thinkers that read it again. The note names its items by their note ids, and the dashboard builds the
link from the pull request number, so no relation leads to the change notes. They are no sources either:
``change`` is exported only when another note points to it (docs/adr/0326). The sources are the drift items the
note asked about, else the drift items of the pair.

Privacy (docs/adr/0314): git blame prints the author of every line. It is read past and never kept. An entry
holds the change id, the pull request number, the title and the merge time of the change.
"""

from __future__ import annotations

import os
import subprocess
from collections import Counter, defaultdict
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional

TYPES = ("new_usage", "edge_targets")  # the drift items whose locations are import lines at the later snapshot
MAX_ENTRIES = 5  # changes per item: the locations of an item are at most five import lines
MAX_SOURCES = 50  # the export keeps up to 50 source links of a note (export.DERIVED_EXPORT_LIMIT)
BLAME_TIMEOUT = 600  # seconds for one file
METHOD = ("Git blame of the import lines at the later snapshot, limited to the commits after the earlier "
          "snapshot, names the change that last touched each line.")


def blame_range(path: str | os.PathLike[str], old: str, new: str, file: str, lines: list[int]) -> dict[int, str]:
    """The commit that last touched each of ``lines`` (1-based) of ``file`` at ``new``, among the commits that
    ``old`` cannot reach. A line last touched at ``old`` or before has no entry. Renames of the file are
    followed. The Git configuration of the user is not read, as in ``GitRepo.blame``."""
    args = ["git", "-C", str(path), "-c", "core.quotePath=false", "blame", "--line-porcelain",
            *(f"-L{line},{line}" for line in lines), f"{old}..{new}", "--", file]
    out = subprocess.run(args, check=True, capture_output=True, timeout=BLAME_TIMEOUT,
                         env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}).stdout.decode("utf-8", "replace")
    found: dict[int, str] = {}
    sha, final, boundary = "", 0, False
    for row in out.split("\n"):  # not splitlines: a subject may hold other line separators
        if row.startswith("\t"):  # the line itself ends its header
            if sha and not boundary:
                found[final] = sha
            sha, final, boundary = "", 0, False
        elif not row:
            continue
        elif not sha:
            parts = row.split()
            sha, final = parts[0], int(parts[2])
        elif row == "boundary":
            boundary = True
        # author, committer, summary and filename rows are read past: nothing of a person is kept
    return found


def lines_of(location: dict[str, Any]) -> list[tuple[str, int]]:
    """The (path, line) pairs of one location: ``start`` to ``end``, or a single ``line``."""
    path, start = location.get("path"), location.get("start", location.get("line"))
    end = location.get("end", start)
    if not isinstance(path, str) or not path or not isinstance(start, int) or not isinstance(end, int):
        return []
    return [(path, line) for line in range(start, max(start, end) + 1)]


class DriftCause(Thinker):
    id = "drift.cause"
    version = "1.0.0"
    type = "deterministic"
    level = 2
    stage = 3
    frame = "pair"
    consumes = needs("drift.item") + optional("change", "github.pull_request")
    produces = ("drift.cause",)
    sources = ("git clone",)

    def run(self, ctx: RunContext) -> None:
        frame = ctx.frame
        old, new = frame.commit_from, frame.commit
        drift = [n for n in ctx.inputs("drift.item")
                 if n.payload.get("from_commit") == old and n.payload.get("to_commit") == new]
        if not drift:
            ctx.log(f"{frame.label}: no drift items, no note")
            return
        asked: dict[str, list[tuple[str, int]]] = {}
        for item in drift:
            if item.payload.get("type") not in TYPES:
                continue
            places = sorted({place for location in item.payload.get("locations", []) for place in lines_of(location)})
            if places:
                asked[item.id] = places

        by_file: dict[str, set[int]] = defaultdict(set)
        for places in asked.values():
            for path, line in places:
                by_file[path].add(line)
        last: dict[tuple[str, int], str] = {}
        dropped = 0
        for done, (path, wanted) in enumerate(sorted(by_file.items()), 1):
            try:
                data = ctx.git.read(new, path)
                length = data.count(b"\n") + (0 if not data or data.endswith(b"\n") else 1)
            except KeyError:
                dropped += len(wanted)
                continue
            lines = sorted(line for line in wanted if 1 <= line <= length)
            dropped += len(wanted) - len(lines)
            if lines:
                try:
                    for line, sha in blame_range(ctx.git.path, old, new, path, lines).items():
                        last[(path, line)] = sha
                except subprocess.CalledProcessError as error:
                    dropped += len(lines)
                    ctx.log(f"{frame.label}: git blame of {path} failed: "
                            f"{error.stderr.decode('utf-8', 'replace').strip()[:200]}")
            ctx.progress(done, len(by_file))

        changes = ctx.inputs("change")
        change_of: dict[str, Note] = {}
        for note in changes:
            for sha in note.payload.get("commits", []):
                change_of.setdefault(sha, note)
        by_pr = {n.payload.get("pr_number"): n for n in changes if n.payload.get("pr_number") is not None}
        for pull in ctx.inputs("github.pull_request"):
            merge, change = pull.payload.get("merge_commit_sha"), by_pr.get(pull.payload.get("number"))
            if merge and change is not None:
                change_of.setdefault(merge, change)

        items: dict[str, list[dict[str, Any]]] = {}
        unmapped: set[str] = set()
        for item_id, places in sorted(asked.items()):
            counts: Counter[str] = Counter()
            notes: dict[str, Note] = {}
            for place in places:
                sha = last.get(place)
                if sha is None:
                    continue
                change = change_of.get(sha)
                if change is None:
                    unmapped.add(sha)
                    continue
                counts[change.id] += 1
                notes[change.id] = change
            if not counts:
                continue
            entries = [{"change": notes[cid].payload["change_id"], "lines": n,
                        "pr": notes[cid].payload.get("pr_number"), "title": notes[cid].payload.get("title", ""),
                        "merged_at": notes[cid].payload.get("merged_at") or ""} for cid, n in counts.items()]
            entries.sort(key=lambda e: e["change"])
            entries.sort(key=lambda e: e["merged_at"], reverse=True)
            entries.sort(key=lambda e: e["lines"], reverse=True)
            items[item_id] = entries[:MAX_ENTRIES]

        payload = {"from_commit": old, "to_commit": new, "method": METHOD, "asked": len(asked),
                   "found": len(items), "items": items}
        between = f"Between {frame.label_from} and {frame.label_to}"
        summary = (f"{between}, git blame found the change behind {len(items)} of {len(asked)} drift items "
                   f"with new import lines.")
        by_id = {n.id: n for n in drift}
        sources = [by_id[i] for i in sorted(asked)] or sorted(drift, key=lambda n: n.id)
        ctx.emit(ctx.note("drift.cause", summary, [subject("repo", ctx.repo.name)], payload),
                 sources=sources[:MAX_SOURCES])
        ctx.log(f"{frame.label}: {len(items)} of {len(asked)} drift items with a change, {len(last)} of "
                f"{sum(len(v) for v in by_file.values())} lines after {frame.label_from} in {len(by_file)} files, "
                f"{dropped} lines not readable, {len(unmapped)} commits without a change")
