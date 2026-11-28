"""history.churn: how often each file changed, which files change together, and who changes them.

One run per snapshot writes three notes. The window is ``history_since`` up to the commit date
of the snapshot. A commit belongs to the window by its author date.

Rules, as this thinker defines them:
- Only files that exist in the snapshot have a row. Churn and co-change are per path.
  Ownership follows Git-detected renames back through the observed history.
- commits_12m counts the 365 days before the snapshot.
- Large commits count all their files. The payload tracks the commit notes with overflow.
- An author uses the key from the commit note, based on the Git mailmap when available.
- Co-change counts pairs of production source files in the same commit. A commit with more than
  ``cochange_max_files`` files does not count, neither for the pair nor for the commits of a
  file. share = shared commits / commits of the less often changed file. Only pairs with at
  least ``thresholds.cochange_min_shared`` shared commits are kept, and of these the 5000
  strongest are stored.
- The churn attachment also has ``modules``: commits that touched production code of a module.

The commit notes are read once per run of the program (``_PREPARED``): every snapshot works on
the same prepared list. See docs/adr/0040.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from itertools import combinations
from typing import Any

from checky.board.model import Note, content_hash, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional

MAX_PAIRS = 5000  # pairs stored in the co-change attachment
_PREPARED: dict[str, Prepared] = {}


class Prepared:
    """The commit notes in a form that is cheap to walk: sorted by date, paths as numbers."""

    def __init__(self, ctx: RunContext, notes: list[Note]):
        cfg = ctx.repo
        self.paths: list[str] = []
        self.index: dict[str, int] = {}
        self.source: list[bool] = []  # production source file
        self.module: list[str | None] = []
        commits = []
        self.ownership = list(ctx.git.path_history(cfg.default_ref, cfg.history_since))
        for note in notes:
            p = note.payload
            files = []
            listed = [(item["path"], item["added"], item["deleted"]) for item in p["files"]]
            cut = p["n_files"] > len(listed)
            if cut:
                extra = (ctx.attachment(note) or {}).get("remaining_files")
                listed = listed + extra if extra is not None else ctx.git.commit_stats(p["sha"])
            for path, added, deleted in listed:
                number = self.index.get(path)
                if number is None:
                    number = self.index[path] = len(self.paths)
                    self.paths.append(path)
                    self.source.append(cfg.role_of(path) == "production" and cfg.language_of(path) is not None)
                    self.module.append(cfg.module_of(path)[0])
                files.append((number, added, deleted))
            commits.append((p["author_date"], p["sha"], note, p["author_key"], p["author_name"], cut, files))
        commits.sort(key=lambda c: (c[0], c[1]))
        self.commits = commits


def _layout(ctx: RunContext) -> str:
    """Everything of the configuration that decides the role and the module of a path."""
    cfg = ctx.repo
    return content_hash({
        "languages": cfg.languages, "exclude": cfg.exclude, "generated": cfg.generated,
        "test_patterns": cfg.test_patterns, "source_roots": [r.model_dump() for r in cfg.source_roots],
        "modules": [m.model_dump() for m in cfg.modules]})


def _origin(ctx: RunContext) -> dict[str, Any]:
    return {"layout": _layout(ctx), "history_since": ctx.repo.history_since,
            "head": ctx.git.rev_parse(ctx.repo.default_ref)}


def prepared(ctx: RunContext, notes: list[Note]) -> Prepared:
    key = content_hash([_origin(ctx), [n.id for n in notes]])
    if key not in _PREPARED:
        _PREPARED.clear()  # one repo per run of the program: keep one entry
        _PREPARED[key] = Prepared(ctx, notes)
    return _PREPARED[key]


def _owners(data: Prepared, exists: set[int], commits_by_sha: dict[str, tuple[str, str]],
            names: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Walk backward from paths at the snapshot, following renames until a file's creation."""
    if not commits_by_sha:
        return {}
    active = {data.paths[number]: data.paths[number] for number in exists}
    at_current_path = set(active)
    counts: dict[str, Counter[str]] = {}
    first_change: dict[str, str] = {}
    history_from: dict[str, str] = {}
    for sha, changes in data.ownership:
        commit = commits_by_sha.get(sha)
        if commit is None:
            continue
        date, author = commit
        touched = set()
        moved = {}
        for code, before, after in changes:
            path = active.get(after)
            if path is None or code == "D":
                continue
            touched.add(path)
            if path in at_current_path:
                first_change[path] = min(date, first_change.get(path, date))
            if code in ("A", "R"):
                del active[after]
                at_current_path.discard(path)
            if code == "R":
                moved[before] = path
        active.update(moved)
        for path in touched:
            counts.setdefault(path, Counter())[author] += 1
            history_from[path] = min(date, history_from.get(path, date))
    files = {}
    for path, by_author in sorted(counts.items()):
        top = min(by_author, key=lambda a: (-by_author[a], names[a], a))
        commits = by_author.total()
        files[path] = {"authors": len(by_author), "top_author": names[top], "top_author_key": top,
                       "top_commits": by_author[top], "commits": commits, "top_share": round(by_author[top] / commits, 4),
                       "first_change": first_change[path], "history_from": history_from[path]}
    return files


class HistoryChurn(Thinker):
    id = "history.churn"
    version = "1.3.0"
    type = "deterministic"
    level = 1
    stage = 2
    frame = "snapshot"
    detail = "all"
    consumes = needs("repo.snapshot") + optional("git.commit")
    produces = ("history.churn", "history.cochange", "history.ownership")

    def fingerprint(self, ctx: RunContext) -> Any:
        return {**_origin(ctx), "max_files": ctx.repo.limit("cochange_max_files", 50),
                "min_shared": ctx.settings["ranking"]["thresholds"]["cochange_min_shared"]}

    def run(self, ctx: RunContext) -> None:
        cfg = ctx.repo
        data = prepared(ctx, ctx.inputs("git.commit"))
        window_from = f"{cfg.history_since}T00:00:00Z"
        window_to = ctx.frame.date
        year_ago = (datetime.fromisoformat(window_to) - timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
        max_files = ctx.repo.limit("cochange_max_files", 50)
        min_shared = ctx.settings["ranking"]["thresholds"]["cochange_min_shared"]
        exists = {data.index[e.path] for e in ctx.git.ls_tree(ctx.frame.commit) if e.path in data.index}

        rows: dict[int, list[Any]] = {}  # path -> [commits, commits_12m, added, deleted, last_change]
        authors: dict[int, Counter[str]] = {}
        names: dict[str, Counter[str]] = {}
        modules: dict[str, list[int]] = {}  # module -> [commits, commits_12m]
        pairs: Counter[tuple[int, int]] = Counter()
        counted: Counter[int] = Counter()  # commits per file among the commits that count for co-change
        window: list[Note] = []
        window_authors: dict[str, tuple[str, str]] = {}
        cut_commits = 0
        for date, sha, note, author, name, cut, files in data.commits:
            if date < window_from or date > window_to:
                continue
            window.append(note)
            recent = date >= year_ago
            names.setdefault(author, Counter())[name] += 1
            window_authors[sha] = (date, author)
            cut_commits += cut
            touched = set()
            together = []
            for number, added, deleted in files:
                if number not in exists:
                    continue
                row = rows.get(number)
                if row is None:
                    row = rows[number] = [0, 0, 0, 0, date]
                    authors[number] = Counter()
                row[0] += 1
                row[1] += recent
                row[2] += added
                row[3] += deleted
                row[4] = date
                authors[number][author] += 1
                if data.source[number]:
                    together.append(number)
                    if data.module[number]:
                        touched.add(data.module[number])
            for module in touched:
                stats = modules.setdefault(module, [0, 0])
                stats[0] += 1
                stats[1] += recent
            if len(files) <= max_files and together:
                together.sort()
                counted.update(together)
                pairs.update(combinations(together, 2))

        paths = data.paths
        shown = {author: min(used, key=lambda n: (-used[n], n)) for author, used in names.items()}
        churn_files = {}
        for number in sorted(rows, key=paths.__getitem__):
            commits, commits_12m, added, deleted, last_change = rows[number]
            churn_files[paths[number]] = {"commits": commits, "commits_12m": commits_12m, "added": added,
                                          "deleted": deleted, "authors": len(authors[number]),
                                          "last_change": last_change}
        ancestors = ctx.git.history_ancestors(ctx.frame.commit, cfg.history_since) if window else set()
        owner_files = _owners(data, exists, {sha: commit for sha, commit in window_authors.items() if sha in ancestors},
                              shown)
        strong = []
        for (a, b), shared in pairs.items():
            if shared >= min_shared:
                first, second = sorted((paths[a], paths[b]))
                strong.append((first, second, shared, round(shared / min(counted[a], counted[b]), 4)))
        strong.sort(key=lambda p: (-p[2], -p[3], p[0], p[1]))
        stored = sorted(strong[:MAX_PAIRS])

        label, repo = ctx.frame.label, [subject("repo", cfg.name)]
        frame = {"window_from": window_from, "window_to": window_to, "commit": ctx.frame.commit}
        recent_files = sum(1 for f in churn_files.values() if f["commits_12m"])
        snapshot = ctx.one("repo.snapshot")
        sources = window or ([snapshot] if snapshot else [])
        churn_summary = (f"Between {window_from[:10]} and {window_to[:10]}, {len(window)} commits changed "
                         f"{len(churn_files)} of the files that exist at {label}; {recent_files} of these files "
                         "changed in the last twelve months.")
        if not window:
            churn_summary = f"No commits in the configured history window for {label}."
        churn = ctx.emit(ctx.note(
            "history.churn", churn_summary,
            repo, {**frame, "commits": len(window), "files": len(churn_files), "files_12m": recent_files,
                   "cut_commits": cut_commits},
            attachment={"files": churn_files,
                        "modules": {m: {"commits": s[0], "commits_12m": s[1]} for m, s in sorted(modules.items())}},
        ), sources=sources)
        if churn is None:
            return
        cap = (f"; the {MAX_PAIRS} strongest are stored" if len(strong) > MAX_PAIRS else "")
        ctx.emit(ctx.note(
            "history.cochange",
            f"At {label}, {len(strong)} pairs of production files changed together in at least {min_shared} commits "
            f"since {window_from[:10]} (commits with more than {max_files} files do not count){cap}.",
            repo, {**frame, "pairs": len(stored), "min_shared": min_shared, "pairs_found": len(strong),
                   "capped": len(strong) > MAX_PAIRS, "max_files": max_files},
            attachment={"pairs": [list(p) for p in stored]},
        ), sources=[churn])
        single = sum(1 for f in owner_files.values() if f["authors"] == 1)
        window_summary = (f"At {label}, {len(shown)} authors changed {len(owner_files)} files in the recorded "
                          f"history; {single} of these files were changed by one author only.")
        ctx.emit(ctx.note(
            "history.ownership", window_summary,
            repo, {**frame, "files": len(owner_files), "authors": len(shown), "files_with_one_author": single},
            attachment={"files": owner_files},
        ), sources=[churn])
        ctx.log(f"{label}: {len(window)} commits, {len(churn_files)} files, {len(strong)} co-change pairs")
