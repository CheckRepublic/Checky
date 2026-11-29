"""Read access to a Git clone without a checkout: file trees, blobs and the commit log."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def iso_utc(timestamp: int | str) -> str:
    return datetime.fromtimestamp(int(timestamp), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _unquoted(path: str) -> str:
    """A path as Git prints it. One with a double quote, a backslash or a control character stands between
    double quotes with these characters escaped, also when ``core.quotePath`` is off."""
    if not path.startswith('"'):
        return path
    return path[1:-1].encode().decode("unicode_escape").encode("latin-1").decode("utf-8", "replace")


@dataclass
class TreeEntry:
    path: str
    blob: str
    size: int


@dataclass
class LogEntry:
    sha: str
    parents: list[str]
    author_name: str
    author_email: str
    author_ts: int
    subject: str
    body: str
    files: list[tuple[str, int, int]] = field(default_factory=list)  # path, added, deleted


class GitRepo:
    def __init__(self, path: str | Path, *, check: bool = True):
        """``check=False`` defers the check to the first Git call: a question answered from the recorded
        snapshots needs no checkout, as on the public dashboard (docs/adr/0227)."""
        self.path = Path(path).expanduser()
        if check:
            self._require()
        self._cat: subprocess.Popen[bytes] | None = None
        self._trees: dict[str, list[TreeEntry]] = {}

    def _require(self) -> None:
        if not (self.path / ".git").exists() and not (self.path / "HEAD").exists():
            raise FileNotFoundError(f"not a Git repository: {self.path}")

    def _git(self, *args: str, env: dict[str, str] | None = None) -> str:
        self._require()
        out = subprocess.run(
            ["git", "-C", str(self.path), *args], check=True, capture_output=True, timeout=1800,
            env={**os.environ, **env} if env else None,
        )
        return out.stdout.decode("utf-8", errors="replace")

    def fetch(self) -> None:
        """Update the remote-tracking refs of the clone. Nothing is checked out."""
        self._git("fetch", "--quiet", "--prune")

    def rev_parse(self, ref: str) -> str:
        return self._git("rev-parse", "--verify", f"{ref}^{{commit}}").strip()

    def commit_before(self, date: str, ref: str) -> str:
        """The last commit on ``ref`` (first-parent line) before ``date`` (YYYY-MM-DD, UTC midnight)."""
        sha = self._git("rev-list", "-1", "--first-parent", f"--before={date}T00:00:00Z", ref).strip()
        if not sha:
            raise ValueError(f"no commit before {date} on {ref}")
        return sha

    def commit_date(self, sha: str) -> str:
        return iso_utc(self._git("show", "-s", "--format=%ct", sha).strip())

    def first_parent_history(self, ref: str) -> list[str]:
        """The first-parent line of a branch, oldest first."""
        return self._git("rev-list", "--first-parent", "--reverse", ref, "--").splitlines()

    def is_ancestor(self, sha: str, ref: str) -> bool:
        result = subprocess.run(["git", "-C", str(self.path), "merge-base", "--is-ancestor", sha, ref],
                                capture_output=True, timeout=300)
        return result.returncode == 0

    def merged_commits(self, sha: str, *, exclude: str | None = None) -> list[str]:
        """Non-merge commits from the second parent, excluding commits already on the branch."""
        revisions = [f"{sha}^1..{sha}^2"]
        if exclude:
            revisions.append(f"^{exclude}")
        try:
            return self._git("rev-list", "--no-merges", *revisions, "--").splitlines()
        except subprocess.CalledProcessError:
            # The cache can refer to a squash merge or a commit outside this clone.
            return []

    def ls_tree(self, commit: str) -> list[TreeEntry]:
        """The files of a commit, sorted by path. Callers must not change the list: several thinkers ask for the
        tree of the same snapshot, and the answer for a full hash is kept (a ref can move, a hash cannot)."""
        pinned = len(commit) == 40 and all(c in "0123456789abcdef" for c in commit)
        if pinned and commit in self._trees:
            return self._trees[commit]
        out = subprocess.run(
            ["git", "-C", str(self.path), "ls-tree", "-r", "-l", "-z", commit],
            check=True, capture_output=True, timeout=600,
        ).stdout
        entries = []
        for record in out.split(b"\0"):
            if not record:
                continue
            meta, _, path = record.partition(b"\t")
            mode, type_, blob, size = meta.split()
            if type_ != b"blob" or mode == b"120000":
                continue
            entries.append(TreeEntry(path.decode("utf-8", errors="replace"), blob.decode(), int(size)))
        entries.sort(key=lambda e: e.path)
        if pinned:
            self._trees[commit] = entries
        return entries

    def read_blob(self, blob: str) -> bytes:
        """Content of one blob. Uses one long-lived ``git cat-file --batch`` process."""
        if self._cat is None or self._cat.poll() is not None:
            self._require()
            self._cat = subprocess.Popen(
                ["git", "-C", str(self.path), "cat-file", "--batch"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            )
        assert self._cat.stdin and self._cat.stdout
        self._cat.stdin.write(blob.encode() + b"\n")
        self._cat.stdin.flush()
        header = self._cat.stdout.readline().split()
        if len(header) < 3 or header[1] == b"missing":
            raise KeyError(blob)
        size = int(header[2])
        data = self._cat.stdout.read(size)
        self._cat.stdout.read(1)
        return data

    def read(self, commit: str, path: str) -> bytes:
        return self.read_blob(f"{commit}:{path}")

    def read_text(self, commit: str, path: str) -> str:
        return self.read(commit, path).decode("utf-8", errors="replace")

    def exists(self, commit: str, path: str) -> bool:
        try:
            self.read(commit, path)
            return True
        except KeyError:
            return False

    def log(self, ref: str, since: str | None = None, until_commit: str | None = None) -> Iterator[LogEntry]:
        """Commits reachable from ``ref`` (or ``until_commit``), newest first, without merges, with numstat."""
        sep, end = "\x1f", "\x1e"
        fmt = sep.join(["%H", "%P", "%aN", "%aE", "%at", "%s", "%b"]) + end
        # quotePath off: paths as they are in the tree, also with non-ASCII characters.
        # no-renames: a rename is a delete plus an add, so no "{old => new}" text has to be parsed.
        args = ["git", "-C", str(self.path), "-c", "core.quotePath=false", "-c", f"mailmap.blob={ref}:.mailmap",
                "log", "--no-merges", "--no-renames", "--numstat", f"--format={end}{fmt}"]
        if since:
            args.append(f"--since={since}T00:00:00Z")
        args.append(until_commit or ref)
        proc = subprocess.Popen(args, stdout=subprocess.PIPE)
        assert proc.stdout
        data = proc.stdout.read().decode("utf-8", errors="replace")
        proc.wait()
        # layout: END header END numstat-lines END header END numstat-lines ...
        chunks = data.split(end)
        for i in range(1, len(chunks) - 1, 2):
            fields = chunks[i].split(sep)
            if len(fields) < 7:
                continue
            entry = LogEntry(
                sha=fields[0].strip(), parents=fields[1].split(), author_name=fields[2],
                author_email=fields[3], author_ts=int(fields[4]), subject=fields[5], body=fields[6].strip(),
            )
            for line in chunks[i + 1].splitlines():
                parts = line.split("\t")
                if len(parts) != 3:
                    continue
                added = int(parts[0]) if parts[0].isdigit() else 0
                deleted = int(parts[1]) if parts[1].isdigit() else 0
                entry.files.append((parts[2], added, deleted))
            yield entry

    def commit_stats(self, sha: str) -> list[tuple[str, int, int]]:
        """Unabridged file statistics for a commit stored before full lists were attached."""
        records = self._git("show", "--format=", "--no-renames", "--numstat", "-z", sha).split("\0")
        files = []
        for record in records:
            if record:
                added, deleted, path = record.split("\t", 2)
                files.append((path, int(added) if added.isdigit() else 0, int(deleted) if deleted.isdigit() else 0))
        return sorted(files)

    def history_ancestors(self, commit: str, since: str) -> set[str]:
        return set(self._git("rev-list", "--no-merges", f"--since={since}T00:00:00Z", commit).splitlines())

    def path_history(self, ref: str, since: str) -> Iterator[tuple[str, list[tuple[str, str, str]]]]:
        """Changed paths in reverse topological order, each as (status, path, path).

        A rename is a deleted and an added file of one commit with at least half of the content in common.
        It gives both paths, and its status holds the similarity: R100 is a file that moved unchanged.
        The similarity and the limit of the search are the defaults of Git, stated here so that a setting
        of the user cannot change the result.
        """
        data = self._git("log", "--topo-order", "--no-merges", "--find-renames=50%", "-l1000", "--name-status",
                         "-z", "--format=%x00%H", f"--since={since}T00:00:00Z", ref)
        fields = iter(data.split("\0"))
        next(fields)  # initial separator before the first commit
        while sha := next(fields, ""):
            changes: list[tuple[str, str, str]] = []
            for status in fields:
                if not status:
                    break
                code = status.lstrip("\n")
                path = next(fields)
                changes.append((code, path, next(fields) if code[0] == "R" else path))
            yield sha, changes

    def roots(self, commit: str) -> list[str]:
        """The commits without a parent in the history of ``commit``: where the history of the clone starts."""
        return sorted(self._git("rev-list", "--max-parents=0", commit).split())

    def blame(self, commit: str, path: str, lines: list[int]) -> dict[int, dict[str, Any]]:
        """The commit that last changed each of ``lines`` (1-based) of a file at ``commit``, as ``git blame``
        names it. Renames of the file are followed.

        Per line: ``sha``, ``author_ts``, ``path`` and ``line`` (the file and the line in that commit),
        ``previous`` (the parent commit and the path of the file there, None when the commit has no earlier
        version of the file) and ``boundary``: the history of the clone is cut at that commit, so the line
        may be older than the commit.
        """
        ranges = [f"-L{line},{line}" for line in lines]
        # Without the Git configuration of the user: a blame.ignoreRevsFile there would give other answers on
        # other machines, and it makes blame fail in a clone that has no such file. No option of git takes
        # a configured file back, so the call does not read that configuration at all.
        out = self._git("-c", "core.quotePath=false", "blame", "--line-porcelain", *ranges, commit, "--", path,
                        env={"GIT_CONFIG_GLOBAL": os.devnull})
        found: dict[int, dict[str, Any]] = {}
        entry: dict[str, Any] = {}
        for row in out.split("\n"):  # not splitlines: a subject may hold other line separators
            if row.startswith("\t"):  # the line itself ends its header
                found[entry.pop("final")] = entry
                entry = {}
            elif not row:
                continue
            elif not entry:
                sha, original, final = row.split()[:3]
                entry = {"sha": sha, "line": int(original), "final": int(final), "previous": None, "boundary": False}
            elif row.startswith("author-time "):
                entry["author_ts"] = int(row.split()[1])
            elif row.startswith("filename "):
                entry["path"] = _unquoted(row.split(" ", 1)[1])
            elif row.startswith("previous "):
                parent, file = row.split(" ", 2)[1:]
                entry["previous"] = (parent, _unquoted(file))
            elif row == "boundary":
                # Git says this of the first commit it sees. The history is cut there only when the commit
                # names a parent the clone does not hold, as in a shallow clone.
                entry["boundary"] = b"\nparent " in self.read_blob(entry["sha"]).split(b"\n\n", 1)[0]
        return found

    def close(self) -> None:
        if self._cat and self._cat.poll() is None:
            self._cat.stdin.close()  # type: ignore[union-attr]
            self._cat.wait(timeout=10)
        self._cat = None

