"""history.churn: how often each file changed, which files change together, and who changes them.

One run per snapshot writes three notes. The window is ``history_since`` up to the commit date
of the snapshot. A commit belongs to the window by its author date.

Rules, as this thinker defines them:
- Only files that exist in the snapshot have a row.
- Churn and ownership follow a rename: the row of a file also counts the commits to its earlier paths.
  The churn row names those with a counted commit in ``earlier_paths`` and says in ``commits_12m_earlier``
  how many of its ``commits_12m`` were made there. A rename is a pair Git reports with ``--find-renames`` in a commit
  among the snapshot's ancestors. A rename that left the content unchanged is no commit of the file.
  The commits per module follow the file as well. See docs/adr/0274.
- Co-change stays at the current path. Ownership counts changes among the snapshot's ancestors.
- commits_12m counts the 365 days before the snapshot.
- Large commits count all their files. The payload tracks the commit notes with overflow.
- Authors with the same most-used name share one key. Blank names keep their commit author
  key, based on the Git mailmap when available.
- Co-change counts pairs of production source files in the same commit. A commit with more than
  ``cochange_max_files`` files does not count, neither for the pair nor for the commits of a
  file. A renamed file is one file there, as ``git show`` lists it. share = shared commits /
  commits of the less often changed file. Only pairs with at least
  ``thresholds.cochange_min_shared`` shared commits are kept, and of these the 5000 strongest
  are stored.
- The churn attachment also has ``modules``: commits that touched a production file of a module.

A snapshot sees only the commit notes its history can reach (scope "history", docs/adr/0330), so a new
commit gives no older snapshot a new input set. The commit notes are prepared once per run of the program
(``_PREPARED``): each snapshot adds the notes the list does not hold yet and walks its own. See docs/adr/0040.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from itertools import combinations
from typing import Any

from checky.board.model import Note, content_hash, subject
from checky.runner.manifest import Consumes, RunContext, Thinker, own
from checky.thinkers._stats import count

MAX_PAIRS = 5000  # pairs stored in the co-change attachment
_PREPARED: dict[str, Prepared] = {}


class Prepared:
    """The commit notes in a form that is cheap to walk: sorted by date, paths as numbers.

    It holds every commit note it was given for any snapshot, and a run walks only its own (``commits_of``).
    The numbers of the paths depend on which notes came first, and nothing a run writes does: every output is
    keyed and sorted by path."""

    def __init__(self, ctx: RunContext, notes: list[Note]):
        cfg = ctx.repo
        self.paths: list[str] = []
        self.index: dict[str, int] = {}
        self.source: list[bool] = []  # production source file
        self.module: list[str | None] = []
        self.commits: list[tuple[Any, ...]] = []
        self._held: set[str] = set()
        # sha -> (status, earlier path, later path) of every pair of a deleted and an added file that Git takes
        # for a rename. They become ``renames`` for the paths the notes know.
        self._moves: dict[str, list[tuple[str, str, str]]] = {}
        self._walk: dict[str, int] = {}  # sha -> place in the walk of Git, which visits a commit before its parents
        for sha, changes in ctx.git.path_history(cfg.default_ref, cfg.history_since):
            self._walk[sha] = len(self._walk)
            moves = [change for change in changes if change[0][0] == "R"]
            if moves:
                self._moves[sha] = moves
        self.renames: dict[str, list[tuple[int, int, bool]]] = {}
        self.add(ctx, notes)

    def add(self, ctx: RunContext, notes: list[Note]) -> None:
        cfg = ctx.repo
        new = [note for note in notes if note.id not in self._held]
        if not new:
            return
        for note in new:
            self._held.add(note.id)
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
            self.commits.append((p["author_date"], p["sha"], note, p["author_key"], p["author_name"], cut, files))
        self.renames = {}
        for sha, moves in self._moves.items():
            moved = [(self.index[old], self.index[new], code == "R100") for code, old, new in moves
                     if old in self.index and new in self.index]
            if moved:
                self.renames[sha] = moved
        # two commits of the same second: the parent first, so a rename and a change of one second stay in order
        self.commits.sort(key=lambda c: (c[0], -self._walk.get(c[1], 0), c[1]))

    def commits_of(self, notes: list[Note]) -> list[tuple[Any, ...]]:
        """The prepared commits of these notes, in the order of the walk."""
        wanted = {note.id for note in notes}
        return [c for c in self.commits if c[2].id in wanted]


def _layout(ctx: RunContext) -> str:
    """Everything of the configuration that decides the role and the module of a path."""
    cfg = ctx.repo
    return content_hash({
        "languages": cfg.languages, "exclude": cfg.exclude, "generated": cfg.generated,
        "test_patterns": cfg.test_patterns, "source_roots": [r.model_dump() for r in cfg.source_roots],
        "modules": [m.model_dump() for m in cfg.modules]})


def _step_back(current: dict[int, int], renames: Any) -> None:
    """Go back over the renames of one commit: before it, the file lived at the earlier path."""
    moved = [(old, current.pop(new, None)) for old, new, _unchanged in renames]
    for old, file in moved:
        if file is None:
            current.pop(old, None)  # what lived at the earlier path then is not the file that has the path now
        else:
            current[old] = file


def prepared(ctx: RunContext, notes: list[Note]) -> Prepared:
    # The renames come from the history of the default ref, so its head is part of the key: in checky watch
    # one process sees the head move.
    key = content_hash([_layout(ctx), ctx.repo.history_since, ctx.git.rev_parse(ctx.repo.default_ref)])
    if key not in _PREPARED:
        _PREPARED.clear()  # one repo per run of the program: keep one entry
        _PREPARED[key] = Prepared(ctx, notes)
    else:
        _PREPARED[key].add(ctx, notes)
    return _PREPARED[key]


class HistoryChurn(Thinker):
    id = "history.churn"
    version = "1.6.0"  # 1.6: churn and ownership follow a rename
    type = "deterministic"
    level = 1
    stage = 2
    frame = "snapshot"
    detail = "all"
    # Of the commit notes only those of the snapshot's history (docs/adr/0330). A commit the runner leaves out
    # is authored after window_to and no ancestor of the snapshot commit. The walk below skips such a commit
    # without a trace: outside the window, and no ancestor, so none of its renames is applied. It adds paths
    # to ``Prepared`` and moves their numbers, and every output is keyed by path. A path that only such
    # commits touch is in ``exists`` with no row. An ancestor authored after window_to stays in: the walk
    # follows its renames.
    consumes = own("repo.snapshot") + (Consumes("git.commit", optional=True, scope="history"),)
    produces = ("history.churn", "history.cochange", "history.ownership")

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"layout": _layout(ctx), "history_since": ctx.repo.history_since,
                "max_files": ctx.repo.limit("cochange_max_files", 50),
                "min_shared": ctx.settings["ranking"]["thresholds"]["cochange_min_shared"]}

    def run(self, ctx: RunContext) -> None:
        cfg = ctx.repo
        notes = ctx.inputs("git.commit")
        data = prepared(ctx, notes)
        commits = data.commits_of(notes)
        window_from = f"{cfg.history_since}T00:00:00Z"
        window_to = ctx.frame.date
        year_ago = (datetime.fromisoformat(window_to) - timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
        max_files = ctx.repo.limit("cochange_max_files", 50)
        min_shared = ctx.settings["ranking"]["thresholds"]["cochange_min_shared"]
        exists = {data.index[e.path] for e in ctx.git.ls_tree(ctx.frame.commit) if e.path in data.index}

        rows: dict[int, list[Any]] = {}  # path -> [commits, commits_12m, added, deleted, last_change]
        authors: dict[int, Counter[str]] = {}
        owners: dict[int, Counter[str]] = {}
        first_change: dict[int, str] = {}
        ancestors = ctx.git.history_ancestors(ctx.frame.commit, cfg.history_since) if commits else set()
        names: dict[str, Counter[str]] = {}
        modules: dict[str, list[int]] = {}  # module -> [commits, commits_12m]
        pairs: Counter[tuple[int, int]] = Counter()
        counted: Counter[int] = Counter()  # commits per file among the commits that count for co-change
        window: list[Note] = []
        cut_commits = 0
        # The walk goes from the newest commit to the oldest, so that it can follow a file back to its
        # earlier paths: ``current`` maps a path at the time of a commit to the path of that file in the snapshot.
        # shortcut: what is before a rename is decided by the author date, so a change of the earlier path that
        # is dated after the rename is missed. Use the ancestry of the commits when a repository shows this.
        current = {number: number for number in exists}
        earlier: dict[int, set[int]] = {}
        earlier_12m: Counter[int] = Counter()  # commits of the twelve months at an earlier path
        for date, sha, note, author, name, cut, files in reversed(commits):
            is_ancestor = sha in ancestors
            renamed = data.renames.get(sha, ())
            renames = renamed if is_ancestor else ()
            if date < window_from or date > window_to:
                _step_back(current, renames)
                continue
            window.append(note)
            recent = date >= year_ago
            names.setdefault(author, Counter())[name] += 1
            cut_commits += cut
            # Two halves of a rename are no change of a file: the deleted half, which a file that takes the
            # path later would count, and the added half when the content moved unchanged.
            no_change = ({old for old, _, _ in renames} - {new for _, new, _ in renames}) | {
                new for _, new, unchanged in renames if unchanged}
            touched = set()
            together = []
            for number, added, deleted in files:
                if number in exists and data.source[number]:  # co-change: the commits at the current path
                    together.append(number)
                file = current.get(number)
                if file is None or number in no_change:
                    continue
                row = rows.get(file)
                if row is None:
                    row = rows[file] = [0, 0, 0, 0, date]
                    authors[file] = Counter()
                row[0] += 1
                row[1] += recent
                row[2] += added
                row[3] += deleted
                authors[file][author] += 1
                if file != number:
                    earlier.setdefault(file, set()).add(number)
                    earlier_12m[file] += recent
                if is_ancestor:
                    owners.setdefault(file, Counter())[author] += 1
                    first_change[file] = date
                if data.source[file] and data.module[file]:
                    touched.add(data.module[file])
            _step_back(current, renames)
            for module in touched:
                stats = modules.setdefault(module, [0, 0])
                stats[0] += 1
                stats[1] += recent
            # a renamed file is two entries of the commit note, and one file
            if len(files) - len(renamed) <= max_files and together:
                together.sort()
                counted.update(together)
                pairs.update(combinations(together, 2))
        window.reverse()

        paths = data.paths
        shown = {author: min(used, key=lambda n: (-used[n], n)) for author, used in names.items()}
        keys_by_name: dict[str, str] = {}
        canonical = {author: keys_by_name.setdefault(name, author) if name.strip() else author
                     for author, name in sorted(shown.items())}
        ownership_authors: set[str] = set()
        churn_files, owner_files = {}, {}
        for number in sorted(rows, key=paths.__getitem__):
            commits, commits_12m, added, deleted, last_change = rows[number]
            churn_files[paths[number]] = {"commits": commits, "commits_12m": commits_12m, "added": added,
                                          "deleted": deleted, "authors": len({canonical[a] for a in authors[number]}),
                                          "last_change": last_change}
            if number in earlier:
                churn_files[paths[number]]["earlier_paths"] = sorted(paths[n] for n in earlier[number])
                churn_files[paths[number]]["commits_12m_earlier"] = earlier_12m[number]
            if number in owners:
                by_author: Counter[str] = Counter()
                for author, changes in owners[number].items():
                    by_author[canonical[author]] += changes
                ownership_authors.update(by_author)
                top = min(by_author, key=lambda a: (-by_author[a], shown[a], a))
                total = by_author.total()
                owner_files[paths[number]] = {
                    "authors": len(by_author), "top_author": shown[top], "top_author_key": top,
                    "top_commits": by_author[top], "commits": total, "top_share": round(by_author[top] / total, 4),
                    "first_change": first_change[number],
                }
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
        renamed_files = sum(1 for f in churn_files.values() if "earlier_paths" in f)
        snapshot = ctx.one("repo.snapshot")
        sources = window or ([snapshot] if snapshot else [])
        churn_summary = (f"Between {window_from[:10]} and {window_to[:10]}, {len(window)} commits changed "
                         f"{len(churn_files)} of the files that exist at {label}; {recent_files} of these files "
                         "changed in the last twelve months (renames are followed: the commits of "
                         f"{count(renamed_files, 'file')} include commits at an earlier path).")
        if not window:
            churn_summary = f"No commits in the configured history window for {label}."
        churn = ctx.emit(ctx.note(
            "history.churn", churn_summary,
            repo, {**frame, "commits": len(window), "files": len(churn_files), "files_12m": recent_files,
                   "cut_commits": cut_commits, "files_with_earlier_paths": renamed_files},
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
        author_count = len(ownership_authors)
        window_summary = (f"At {label}, {author_count} authors changed {len(owner_files)} files in the recorded "
                          f"history (renames are followed); {single} of these files were changed by one author only.")
        ctx.emit(ctx.note(
            "history.ownership", window_summary,
            repo, {**frame, "files": len(owner_files), "authors": author_count, "files_with_one_author": single,
                   "follows_renames": True},
            attachment={"files": owner_files},
        ), sources=[churn])
        ctx.log(f"{label}: {len(window)} commits, {len(churn_files)} files, {len(strong)} co-change pairs")
