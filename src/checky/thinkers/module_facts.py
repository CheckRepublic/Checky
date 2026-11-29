"""module.facts: measured facts per module at a key snapshot, for the colours of the module map.

One note per key snapshot that has a dependency graph, in the frame of that snapshot. No model takes part. The
payload is the docstring of ``ModuleFacts`` in ``checky.kinds.stage2``. See docs/adr/0341.

- The modules, their production files, their lines of code and the module edges come from the dependency graph
  of the snapshot. Tested files come from the attachment of ``code.test_map`` (a direct import or HTTP call),
  files with one author from the attachment of ``history.ownership``. A missing note gives null fields.
- The window is the 365 days before the date of the snapshot, as ``commits_12m`` of ``history.churn``. A merged
  change counts when ``window_from < merged_at <= window_to``. The change that holds the snapshot commit counts
  inside: its merge time can lie seconds after the commit date.
- A module of a change is a name in ``change.modules`` that is a module of the graph. A review record counts
  for the modules of its change.
- Bug rule: a label "bugfix" or "bug" on the change, or an issue it names with the label "bug".

Privacy (docs/adr/0314): the review records and the ownership table name people. They are read to count; the
note holds counts, shares and booleans only.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import combinations
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import Consumes, RunContext, Thinker, needs, optional

WINDOW_DAYS = 365  # "twelve months", as commits_12m of history.churn
BUG_LABELS = frozenset({"bug", "bugfix"})  # labels of a change that mark a bug fix, in lower case
BUG_ISSUE_LABEL = "bug"  # the label of an issue that reports a bug, in lower case
MIN_REVIEWS = 5  # with fewer reviewed pull requests a share of thin reviews says nothing
MIN_SHARED = 5  # a pair of modules that changed together fewer times is chance
MAX_MODULES = 8  # a change across more modules is a sweep (a rename, a formatter), no coupling
MAX_PAIRS = 200  # pairs in the note: the map draws the strongest ones
BUG_RULE = ('A merged change counts as a bug fix when it has the label "bug" or "bugfix", '
            'or when it names an issue with the label "bug".')


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def _iso(time: datetime) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ")


def _share(part: int | None, whole: int) -> float | None:
    return None if part is None or not whole else round(part / whole, 3)


class ModuleFacts(Thinker):
    id = "module.facts"
    version = "1.1.0"
    type = "deterministic"
    level = 2
    stage = 3
    frame = "snapshot"
    # change in scope "history": a lone commit authored after the snapshot is no input of an older snapshot. It
    # merged after window_to and is no ancestor of the snapshot, so it cannot count in the window. A change from a
    # pull request has no commit subject and stays an input; its new merge reruns an older snapshot, which then
    # writes the same note (docs/adr/0341).
    consumes = needs("code.dependency_graph") + optional(
        "code.test_map", "history.ownership", "change.review", "github.issue") + (
        Consumes("change", optional=True, scope="history"),)
    produces = ("module.facts",)

    def run(self, ctx: RunContext) -> None:
        graph = ctx.one("code.dependency_graph")
        if graph is None:
            return
        _Facts(ctx, graph).write()


class _Facts:
    """One run: the inputs read once, then one method per part of the payload."""

    def __init__(self, ctx: RunContext, graph: Note):
        self.ctx, self.graph = ctx, graph
        end = _time(ctx.frame.date)
        self.window_to, self.window_from = end, end - timedelta(days=WINDOW_DAYS)
        self.names = sorted(m["name"] for m in graph.payload["modules"])
        self.known = set(self.names)
        self.changes = ctx.inputs("change")
        commit = ctx.frame.commit
        self.merged = [n for n in self.changes if self._inside(n.payload.get("merged_at") or "")
                       or commit in (n.payload.get("commits") or ())]
        self.merged_ids = {n.payload["change_id"] for n in self.merged}
        self.modules_of = {n.payload["change_id"]: self._modules(n.payload.get("modules")) for n in self.changes}
        issues = ctx.inputs("github.issue")
        self.has_issues = bool(issues)
        self.bug_issues = {n.payload["number"] for n in issues
                           if BUG_ISSUE_LABEL in {label.casefold() for label in n.payload.get("labels") or ()}}
        self.bugs_measured = self.has_issues or any(self._bug_label(n) for n in self.changes)

    def _inside(self, merged_at: str) -> bool:
        return bool(merged_at) and self.window_from < _time(merged_at) <= self.window_to

    def _modules(self, names: Any) -> set[str]:
        return set(names or ()) & self.known

    @staticmethod
    def _bug_label(change: Note) -> bool:
        return any(label.casefold() in BUG_LABELS for label in change.payload.get("labels") or ())

    def _bug_fix(self, change: Note) -> bool:
        return self._bug_label(change) or any(n in self.bug_issues for n in change.payload.get("issue_numbers") or ())

    def _attachment(self, kind: str) -> tuple[Note | None, Any]:
        note = self.ctx.one(kind)
        return note, (self.ctx.attachment(note) if note is not None else None) or None

    def write(self) -> None:
        ctx, graph = self.ctx, self.graph
        test_map, tests = self._attachment("code.test_map")
        ownership, owners = self._attachment("history.ownership")
        files = self._files()
        tested = None if tests is None else {
            path for table in ("file_tests", "http_tests") for path, refs in (tests.get(table) or {}).items() if refs}
        owner_rows = None if owners is None else owners.get("files") or {}
        changes, bugs = Counter[str](), Counter[str]()
        for change in self.merged:
            touched = self.modules_of[change.payload["change_id"]]
            changes.update(touched)
            if self.bugs_measured and self._bug_fix(change):
                bugs.update(touched)
        reviews, thin, records = self._reviews()
        node = {m["name"]: m for m in graph.payload["modules"]}
        modules = []
        for name in self.names:
            paths = files.get(name)
            count = len(paths) if paths is not None else int(node[name].get("files") or 0)
            loc = node[name].get("loc")
            tested_files = None if tested is None or paths is None else len(paths & tested)
            one_author = None if owner_rows is None or paths is None else sum(
                1 for path in paths if (owner_rows.get(path) or {}).get("authors") == 1)
            bug_fixes = bugs[name] if self.bugs_measured else None
            modules.append({
                "module": name, "files": count, "loc": loc,
                "tested_files": tested_files, "tested_share": _share(tested_files, count),
                "one_author_files": one_author, "one_author_share": _share(one_author, count),
                "changes": changes[name], "bug_fixes": bug_fixes,
                "bug_fixes_per_kloc": None if bug_fixes is None or not loc else round(bug_fixes * 1000 / loc, 2),
                "review_prs": reviews[name], "thin_prs": thin[name],
                "thin_share": _share(thin[name], reviews[name]) if reviews[name] >= MIN_REVIEWS else None,
            })
        cochange = self._cochange(changes)
        payload = {
            "commit": ctx.frame.commit, "window_from": _iso(self.window_from), "window_to": _iso(self.window_to),
            "modules": modules, "bug_rule": BUG_RULE, "bugs_measured": self.bugs_measured, "cochange": cochange,
            "coverage": {"test_map": tested is not None, "ownership": owner_rows is not None,
                         "review_records": records, "issues": self.has_issues},
        }
        summary = (f"Facts of {len(modules)} modules for the twelve months up to {_iso(self.window_to)[:10]}: "
                   f"{len(self.merged)} merged changes, {len(cochange['pairs'])} module pairs that change together.")
        sources = [n for n in (graph, test_map, ownership) if n is not None]
        ctx.emit(ctx.note("module.facts", summary, [subject("repo", ctx.repo.name)], payload), sources=sources)

    def _files(self) -> dict[str, set[str]]:
        """module -> its production files, from the attachment of the graph; empty without one. The graph places
        test files in modules too; ``file_test`` marks them, and they are left out, as in the ``files`` count of
        a module node."""
        attachment = self.ctx.attachment(self.graph) or {}
        names = attachment.get("modules") or []
        paths = attachment.get("files") or []
        test_flags = attachment.get("file_test") or [0] * len(paths)
        files: dict[str, set[str]] = {}
        for path, index, is_test in zip(paths, attachment.get("file_module") or [], test_flags, strict=False):
            if index >= 0 and not is_test and names[index] in self.known:
                files.setdefault(names[index], set()).add(path)
        if attachment.get("files") is not None:
            for name in self.names:
                files.setdefault(name, set())
        return files

    def _reviews(self) -> tuple[Counter[str], Counter[str], int]:
        """(module -> reviewed pull requests of people, module -> of them thin, review records of the window)."""
        reviews, thin, records = Counter[str](), Counter[str](), 0
        for note in self.ctx.inputs("change.review"):
            p = note.payload
            if not (p["change_id"] in self.merged_ids or self._inside(p.get("merged_at") or "")):
                continue
            records += 1
            if p.get("bot"):
                continue
            touched = self.modules_of.get(p["change_id"])
            if touched is None:
                touched = self._modules(p.get("modules"))
            reviews.update(touched)
            if p.get("thin"):
                thin.update(touched)
        return reviews, thin, records

    def _cochange(self, changes: Counter[str]) -> dict[str, Any]:
        edges = {(e["src"], e["dst"]) for e in self.graph.payload.get("module_edges") or ()}
        shared: Counter[tuple[str, str]] = Counter()
        counted = wide = 0
        for change in self.merged:
            touched = sorted(self.modules_of[change.payload["change_id"]])
            if len(touched) > MAX_MODULES:
                wide += 1
            elif len(touched) >= 2:
                counted += 1
                shared.update(combinations(touched, 2))
        strong = sorted(((a, b, n) for (a, b), n in shared.items() if n >= MIN_SHARED),
                        key=lambda p: (-p[2], p[0], p[1]))[:MAX_PAIRS]
        pairs = [{"a": a, "b": b, "shared": n, "share": round(n / min(changes[a], changes[b]), 3),
                  "depends": (a, b) in edges or (b, a) in edges} for a, b, n in strong]
        return {"min_shared": MIN_SHARED, "max_modules": MAX_MODULES, "changes": counted, "skipped_wide": wide,
                "pairs": pairs}
