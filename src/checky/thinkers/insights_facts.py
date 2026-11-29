"""insights.facts: the data of the charts on the page "Insights" that a view cannot count itself, measured.

One note per key pair that ends at the newest snapshot, in the frame of that pair, as ``news.facts``. No model
takes part. The export holds a part of the changes only (``change`` is exported when another note points to
it), so a view cannot count merges. This thinker sees every change, counts, and writes one note that the export
carries whole. The payload is the docstring of ``InsightsFacts`` in ``checky.kinds.stage5``. See docs/adr/0326.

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

by_module (the list of changes of the module a reader chose on the page): for every module the newest
``MODULE_CHANGES`` merged changes of the window that name it (``change.modules``), newest first. A change that
names several modules has one row. The page takes the first ``per_module`` rows that name the chosen module and
reads the number of all its changes from ``landed`` of ``news.facts``, which counts the same way. The rows are
no sources of the note: a source is exported, and the export would grow by every listed change.

areas (chart "Who carries the busiest areas"): the whole history up to the newest snapshot, the same in the note
of every comparison.

- An area is a module of the newest snapshot. A module whose name starts with the name of its group and a
  hyphen is folded into the area without that start: on Artemis ``client-exam`` (group client) and ``exam``
  (group server) are the area ``exam``. A merge counts once for every area it changed.
- The person behind a merge is the login of the author of its pull request when the change has one, else the
  first author name of the change. A merge of a bot (``author_type`` Bot, or a name that ends in ``[bot]``) and
  a merge without a known author are not counted. A person who merges through pull requests and also commits
  directly counts as two people, because nothing on the board joins a login to a name.
- Months are UTC months from January 2025 (or the first merge, when that is later) to the month of the newest
  snapshot. The cell of a month states the share of the person with the most merges of that month among the
  merges of the area in that month. A month with fewer than ``MIN_MONTH_MERGES`` merges states no share.
- "Recent" is the last ``RECENT_MONTHS`` months up to the month of the newest snapshot, everywhere. The top
  author of an area is the one person with the most merges of the area in the recent months; with a tie there
  is none. ``same`` on a cell: that person has the most merges of the month (a tie in the month included).
- ``same_top``: of the areas with ``BUSY_MERGES`` or more merges in the recent months, the largest number
  that have one and the same person as their top author.
- ``owner`` of a row and ``owner_is_top`` need a CODEOWNERS file at the newest snapshot. The owners of an area
  are the owners of most of its files, by the last rule that matches each file. One user is "one person"; a
  team (``@org/team``) or several owners are "team". ``owner_is_top`` counts the rows whose only owner is the
  top author of that area.

Privacy (docs/adr/0314, 0326): logins and names are read to count, and never written. The note holds shares,
counts and booleans: no name, no login, no key and no hash of a person, and no flag per area that would tie a
top author to the name in CODEOWNERS. With fewer than ``MIN_PEOPLE`` people in the months of the chart there is
no chart, because in a very small team a share points at a person.
"""

from __future__ import annotations

import re
from collections import Counter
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
MODULE_CHANGES = 30  # the newest changes the page lists for one module: more than that is a search, not a list
AREAS_FROM = "2025-01"  # the first month of the area chart: the year of the cutoff the repositories compare with
AREA_ROWS = 14  # rows of the area chart
RECENT_MONTHS = 4  # "recent": the last four months, the newest one may be a part of a month
MIN_MONTH_MERGES = 3  # with one or two merges a share is 50% or 100% and says nothing
BUSY_MERGES = 20  # an area with fewer merges in the recent months has no stable top author
MIN_PEOPLE = 3  # as team.harmony: in a smaller team a team figure points at a person
CODEOWNERS = (".github/CODEOWNERS", "CODEOWNERS", "docs/CODEOWNERS")  # where GitHub looks, in its order


def _owner_rules(text: str) -> list[tuple[re.Pattern[str], tuple[str, ...]]]:
    """The rules of a CODEOWNERS file in its order: (pattern as a regular expression, owners). The patterns are
    those of gitignore: a slash at the start or in the middle ties a pattern to the root, a name matches a file
    or a folder with all below it, ``*`` stays inside one folder, ``**`` crosses folders."""
    rules = []
    for line in text.splitlines():
        pattern, *owners = line.split("#", 1)[0].split() or [""]
        if not pattern:
            continue
        body, parts, at = pattern.strip("/"), [], 0
        while at < len(body):
            if body.startswith("**/", at):
                parts.append("(?:.*/)?")
                at += 3
            elif body.startswith("**", at):
                parts.append(".*")
                at += 2
            else:
                parts.append({"*": "[^/]*", "?": "[^/]"}.get(body[at], re.escape(body[at])))
                at += 1
        start = "^" if "/" in pattern.rstrip("/") else "^(?:.*/)?"
        end = "$" if pattern.endswith("/*") else "(?:/.*)?$"
        rules.append((re.compile(start + "".join(parts) + end), tuple(owners)))
    return rules


def _owners(path: str, rules: list[tuple[re.Pattern[str], tuple[str, ...]]]) -> tuple[str, ...]:
    """The owners of a file: those of the last rule that matches it, as GitHub reads the file."""
    return next((owners for pattern, owners in reversed(rules) if pattern.match(path)), ())


def _months(first: str, last: str) -> list[str]:
    """ "2025-01" .. "2026-11", every month between the two, both included."""
    year, month = int(first[:4]), int(first[5:7])
    out = []
    while f"{year}-{month:02d}" <= last:
        out.append(f"{year}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


class InsightsFacts(Thinker):
    id = "insights.facts"
    version = "1.1.0"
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
            "by_module": self._by_module(),
            "areas": self._areas(),
        }
        rows = len(widest["rows"]) if widest else 0
        areas = len(payload["areas"]["rows"]) if payload["areas"] else 0
        summary = (f"Chart data between {frame.label_from} and {frame.label_to}: "
                   f"{count(len(self.merged), 'merged change')}, {count(rows, 'row')} of the widest merges, "
                   f"{count(areas, 'area')} with their months.")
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

    # ---- the changes of one module ----

    def _by_module(self) -> dict[str, Any]:
        """The merged changes of the window a reader can list for one module: for every module the newest
        MODULE_CHANGES changes that name it, each change once, newest first."""
        seen: Counter[str] = Counter()  # module -> the newer changes that name it
        rows = []
        for time, change in reversed(self.merged):
            p = change.payload
            modules = sorted(set(p["modules"]))
            if any(seen[module] < MODULE_CHANGES for module in modules):
                pull = self.pull_by_number.get(p["pr_number"])
                rows.append({"ref": p["change_id"], "title": p["title"], "url": pull.payload["url"] if pull else "",
                             "day": time.strftime("%Y-%m-%d"), "modules": modules})
            seen.update(modules)
        return {"per_module": MODULE_CHANGES, "rows": rows}

    # ---- who carries the busiest areas ----

    def _person(self, change: Note) -> str | None:
        """The key of the person behind a merge, or None for a bot and for a merge without a known author. Read
        to count, never written."""
        pull = self.pull_by_number.get(change.payload["pr_number"])
        if pull is not None:
            login = pull.payload.get("author") or ""
            bot = pull.payload.get("author_type") == "Bot" or login.lower().endswith("[bot]")
            return None if bot or not login else f"login:{login.casefold()}"
        name = next(iter(change.payload.get("authors") or ()), "")
        return None if not name or name.lower().endswith("[bot]") else f"name:{name}"

    def _areas(self) -> dict[str, Any] | None:
        """The rows and the two figures of the area chart. None without the dependency graph of the newest
        snapshot, without a merge in the months of the chart, and with fewer than MIN_PEOPLE people."""
        if self.graph is None:
            return None
        area_of = {}  # module of the newest snapshot -> its area
        for module in self.graph.payload["modules"]:
            name, start = module["name"], f"{module.get('group') or ''}-"
            area_of[name] = name[len(start):] if len(start) > 1 and name.startswith(start) else name
        end = self.window.end
        merges: dict[str, dict[str, Counter[str]]] = {}  # area -> month -> person -> merges
        for time, change in self.changes:
            month, person = f"{time.year}-{time.month:02d}", self._person(change)
            if month < AREAS_FROM or person is None:
                continue
            for area in {area_of[m] for m in change.payload["modules"] if m in area_of}:
                merges.setdefault(area, {}).setdefault(month, Counter())[person] += 1
        people = {person for by_month in merges.values() for counted in by_month.values() for person in counted}
        if len(people) < MIN_PEOPLE:
            return None
        months = _months(min(month for by_month in merges.values() for month in by_month),
                         f"{end.year}-{end.month:02d}")
        recent = months[-RECENT_MONTHS:]

        def top(area: str) -> tuple[str | None, int]:
            """(the one person with the most merges of the area in the recent months, the merges of all)."""
            counted = sum((merges[area].get(month, Counter()) for month in recent), Counter())
            first = counted.most_common(2)
            alone = len(first) == 1 or (len(first) == 2 and first[0][1] > first[1][1])
            return (first[0][0] if alone else None), sum(counted.values())

        tops = {area: top(area) for area in merges}
        busy = [person for person, total in tops.values() if total >= BUSY_MERGES]
        leads = Counter(person for person in busy if person is not None)
        total = {area: sum(sum(counted.values()) for counted in by_month.values()) for area, by_month in merges.items()}
        shown = sorted(merges, key=lambda area: (-total[area], area))[:AREA_ROWS]
        owners = self._area_owners(shown, area_of)
        rows = []
        for area in shown:
            person, cells = tops[area][0], []
            for month in months:
                counted = merges[area].get(month, Counter())
                size, most = sum(counted.values()), max(counted.values(), default=0)
                stated = size >= MIN_MONTH_MERGES
                cells.append({"merges": size, "share": round(most / size, 2) if stated else None,
                              "same": bool(stated and person is not None and counted[person] == most)})
            owner = owners.get(area) if owners is not None else None
            rows.append({"area": area, "merges": total[area], "cells": cells,
                         "owner": None if not owner else "one person" if len(owner) == 1 and "/" not in owner[0]
                         else "team"})
        named = None
        if owners is not None:  # a login in CODEOWNERS is "@name"; a team or an e-mail address is no login
            named = {"areas": sum(owners.get(area) == (f"@{(tops[area][0] or '').removeprefix('login:')}",)
                                  for area in shown), "of": len(shown)}
        return {"months": months, "recent_from": recent[0], "min_month_merges": MIN_MONTH_MERGES,
                "busy_merges": BUSY_MERGES, "rows": rows,
                "same_top": {"areas": max(leads.values(), default=0), "of": len(busy)} if busy else None,
                "owner_is_top": named}

    def _area_owners(self, areas: list[str], area_of: dict[str, str]) -> dict[str, tuple[str, ...]] | None:
        """area -> the owners of most of its files at the newest snapshot, in lower case; () when most files
        have no owner. None when the repository has no CODEOWNERS file there."""
        commit = self.ctx.frame.commit
        path = next((path for path in CODEOWNERS if self.ctx.git.exists(commit, path)), None)
        attachment = self.ctx.attachment(self.graph)
        if path is None or not attachment:
            return None
        rules = _owner_rules(self.ctx.read_file(path))
        votes: dict[str, Counter[tuple[str, ...]]] = {area: Counter() for area in areas}
        for file, module in zip(attachment["files"], attachment["file_module"], strict=True):
            area = area_of.get(attachment["modules"][module]) if module >= 0 else None
            if area in votes:
                votes[area][tuple(sorted(owner.casefold() for owner in _owners(file, rules)))] += 1
        return {area: min(counted, key=lambda owners: (-counted[owners], owners)) if counted else ()
                for area, counted in votes.items()}
