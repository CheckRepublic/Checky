"""insights.facts: the data of the charts on the page "Insights" that a view cannot count itself, measured.

One note per key pair that ends at the newest snapshot, in the frame of that pair, as ``news.facts``. No model
takes part. The export holds a part of the changes only (``change`` is exported when another note points to
it), so a view cannot count merges. This thinker sees every change, counts, and writes one note that the export
carries whole. The payload is the docstring of ``InsightsFacts`` in ``checky.kinds.stage5``. See docs/adr/0323.

The window is the one of ``news.facts``: a merged change counts when ``events_from < t <= events_to``, the change
that is the earlier commit counts before the window and the change that is the later commit inside it. The
reading of the window and of the files of a change is the same code as in ``news_facts.py``, which this task did
not touch; a test holds the two counts of merged changes against each other.

widest (chart "The widest merges"): the merged changes of the window that reach the most modules of the newest
snapshot.

- A merge *changed* a module when the change names it (``change.modules``: a file of the module is among its
  paths) and the module exists at the newest snapshot.
- A module *imports a changed file* when one of its production files imports a file the merge changed, by the
  file edges of the dependency graph of the newest snapshot, and the merge did not change the module itself. A
  file the merge changed that is gone at the newest snapshot has no importer. Test files do not count.
- reach = modules changed + modules that import a changed file. Rows are sorted by reach, then by the number
  of file paths, largest first; a merge that reaches no module gets no row.
- Warning signs are the four the briefing measures: ``large`` (as many file paths as the 99th percentile of
  the changes of the last 90 days, or more), ``unapproved`` (the pull request was merged and GitHub recorded no
  approval before the merge), ``hotspot`` (it changed a file of a ranked hotspot finding of the newest
  snapshot), ``ai-marker`` (signal.ai_marker found a marker on the pull request or on one of its commits). A
  kind that could not be measured for this window is not in ``sign_kinds``, and the legend counts only those.
"""

from __future__ import annotations

from math import ceil
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers._stats import quantile
from checky.thinkers.news_facts import (
    LARGE_HISTORY,
    LARGE_MIN_CHANGES,
    LARGE_PERCENTILE,
    Window,
    _Facts,
    _is_news,
    _iso,
    _time,
    _weekday,
    count,
)

WIDEST_ROWS = 6  # rows of the chart: more rows than that are a table
SIGNS = ("large", "unapproved", "hotspot", "ai-marker")  # in the order the page lists them


class InsightsFacts(Thinker):
    id = "insights.facts"
    version = "1.0.0"
    type = "deterministic"
    level = 3
    stage = 5
    frame = "pair"
    consumes = needs("change") + optional(
        "github.pull_request", "git.commit", "change.ai_signal", "finding.ranked", "code.dependency_graph")
    produces = ("insights.facts",)

    def fingerprint(self, ctx: RunContext) -> Any:
        if not _is_news(ctx):
            return False
        return {"labels": [ctx.frame.label_from, ctx.frame.label_to]}

    def run(self, ctx: RunContext) -> None:
        if _is_news(ctx):
            _Insights(ctx).write()


class _Insights:
    """One run: the inputs sorted once, then one method per chart."""

    def __init__(self, ctx: RunContext):
        self.ctx = ctx
        frame = ctx.frame
        start, end = _time(frame.date_from), _time(frame.date)
        self.window = Window(start, end)
        self.snap_to = f"snap:{frame.commit[:12]}"
        changes, pulls = ctx.inputs("change"), ctx.inputs("github.pull_request")
        # the change that is a commit of the pair counts at that commit, as in news_facts._Facts
        at: dict[str, Any] = {}
        for commit, time in ((frame.commit_from, start), (frame.commit, end)):
            merged_as = {n.payload["number"] for n in pulls if n.payload.get("merge_commit_sha") == commit}
            at |= {n.id: time for n in changes if commit in n.payload["commits"] or n.payload["pr_number"] in merged_as}
        self.changes = _Facts._dated(changes, "merged_at", end, at)
        self.merged = [(t, n) for t, n in self.changes if self.window.holds(t)]
        self.pull_by_number = {n.payload["number"]: n for n in pulls}
        self.hot = {s["ref"] for n in ctx.inputs("finding.ranked", frame=self.snap_to)
                    if n.payload["detector"] == "hotspot" for s in n.subject if s["type"] == "file"}
        graphs = ctx.inputs("code.dependency_graph", frame=self.snap_to)
        self.graph = graphs[0] if graphs else None
        self._commit_paths: dict[str, list[str]] = {}
        self._commit_notes: dict[str, Note] | None = None

    def _paths(self, change: Note) -> set[str]:
        """The files of a change, from its commits, as news_facts._Facts._paths reads them."""
        if self._commit_notes is None:
            self._commit_notes = {n.payload["sha"]: n for n in self.ctx.inputs("git.commit")}
        paths: set[str] = set()
        for sha in change.payload["commits"]:
            if sha not in self._commit_paths and (note := self._commit_notes.get(sha)) is not None:
                files = [f["path"] for f in note.payload["files"]]
                if note.payload.get("n_files", 0) > len(files):  # the payload holds the first files only
                    rest = (self.ctx.attachment(note) or {}).get("remaining_files")
                    if rest is None:
                        rest = self.ctx.git.commit_stats(sha)
                    files = sorted({*files, *(item[0] for item in rest)})
                self._commit_paths[sha] = files
            paths.update(self._commit_paths.get(sha, ()))
        return paths

    def write(self) -> None:
        ctx, frame, window = self.ctx, self.ctx.frame, self.window
        widest, sources = self._widest()
        payload = {
            "compare": frame.label_from,
            "window": {"from_day": _weekday(window.start), "to_day": _weekday(window.end),
                       "events_from": _iso(window.start), "events_to": _iso(window.end),
                       "changes": len(self.merged)},
            "widest": widest,
        }
        rows = len(widest["rows"]) if widest else 0
        summary = (f"Chart data between {frame.label_from} and {frame.label_to}: "
                   f"{count(len(self.merged), 'merged change')}, {count(rows, 'row')} of the widest merges.")
        if not sources:  # a quiet span: the note still says what it rests on
            sources = [self.graph or (self.changes[-1][1] if self.changes else ctx.inputs("change")[0])]
        ctx.emit(ctx.note("insights.facts", summary, [subject("repo", ctx.repo.name)], payload), sources=sources)

    # ---- the widest merges ----

    def _signs(self) -> tuple[list[str], Any]:
        """(the kinds of warning signs that are measured for this window, change -> the signs it carries)."""
        end = self.window.end
        recent = [n.payload["files"] for t, n in self.changes if end - LARGE_HISTORY < t <= end]
        cut = ceil(quantile(recent, LARGE_PERCENTILE)) if len(recent) >= LARGE_MIN_CHANGES else None
        judged = any(n.payload.get("approved") is not None and n.payload.get("merged_at")
                     for n in self.pull_by_number.values())
        signals = self.ctx.inputs("change.ai_signal")
        marked = {s.payload["change_ref"] for s in signals}
        measured = {"large": cut is not None, "unapproved": judged, "hotspot": bool(self.hot),
                    "ai-marker": bool(signals)}

        def signs(change: Note) -> list[str]:
            p = change.payload
            pull = self.pull_by_number.get(p["pr_number"])
            refs = {p["change_id"], *(f"commit:{sha[:12]}" for sha in p["commits"])}
            carried = {"large": cut is not None and p["files"] >= cut,
                       "unapproved": pull is not None and pull.payload.get("approved") is False,
                       "hotspot": bool(self.hot and self._paths(change) & self.hot),
                       "ai-marker": bool(refs & marked)}
            return [kind for kind in SIGNS if carried[kind]]

        return [kind for kind in SIGNS if measured[kind]], signs

    def _widest(self) -> tuple[dict[str, Any] | None, list[Note]]:
        """The rows of the chart and the notes they rest on. None without the dependency graph of the newest
        snapshot: then there are no modules to draw."""
        attachment = self.ctx.attachment(self.graph) if self.graph is not None else None
        if not attachment:
            return None, []
        modules = [{"name": m["name"], "group": m.get("group") or ""} for m in self.graph.payload["modules"]]
        # groups in the order of their first module, each with its modules by name
        groups = list(dict.fromkeys(m["group"] for m in modules))
        modules.sort(key=lambda m: (groups.index(m["group"]), m["name"]))
        names = {m["name"] for m in modules}
        files, owner = attachment["files"], attachment["file_module"]
        importers: dict[str, set[str]] = {}  # path -> the modules with a production file that imports it
        for edge in attachment["edges"]:
            if owner[edge[0]] >= 0:
                importers.setdefault(files[edge[1]], set()).add(attachment["modules"][owner[edge[0]]])

        reached = []
        for _t, change in self.merged:
            changed = set(change.payload["modules"]) & names
            uses = {m for path in self._paths(change) for m in importers.get(path, ())} - changed
            reached.append((len(changed) + len(uses), change, changed, uses))
        reached.sort(key=lambda r: (-r[0], -r[1].payload["files"], r[1].payload["change_id"]))
        wide = [r for r in reached if r[0] > 0]
        shown, rest = wide[:WIDEST_ROWS], wide[WIDEST_ROWS:]
        kinds, signs = self._signs()
        rows = []
        for reach, change, changed, uses in shown:
            p = change.payload
            pull = self.pull_by_number.get(p["pr_number"])
            rows.append({"ref": p["change_id"], "title": p["title"], "url": pull.payload["url"] if pull else "",
                         "files": p["files"], "changed": sorted(changed), "uses": sorted(uses), "reach": reach,
                         "signs": signs(change)})
        return ({"modules": modules, "sign_kinds": kinds, "rows": rows,
                 "rest": {"merges": len(reached) - len(shown), "reaching": len(rest),
                          "reach_min": rest[-1][0] if rest else None, "reach_max": rest[0][0] if rest else None,
                          "no_module": len(reached) - len(wide)}},
                [self.graph, *(change for _reach, change, _c, _u in shown)])
