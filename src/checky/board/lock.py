"""The advisory lock shared by CLI commands that write the board or its export.

run, export, review and every round of watch hold the board lock against each other. A question does not
take it: it writes through short SQLite transactions and exports only when the lock is free (docs/adr/0290).
A question holds the open lock shared instead, so a rebuild or a restore never moves the files of a board it has
open.
"""

import fcntl
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path


def lock_path(board: Path) -> Path:
    path = board.resolve()
    return path.with_name(f"{path.name}.lock")


def board_lock(board: Path, on_wait: Callable[[], None]) -> AbstractContextManager[None]:
    return _exclusive_lock(lock_path(board), on_wait)


def open_lock_path(board: Path) -> Path:
    path = board.resolve()
    return path.with_name(f"{path.name}.open.lock")


@contextmanager
def board_in_use(board: Path) -> Iterator[bool]:
    """Held shared by a question while it has the board open, its close included. SQLite deletes ``-wal`` and
    ``-shm`` by name when the last connection closes: files moved under it would lose those of the board that took
    their place. Never waits. Yields False while a rebuild or a restore moves the files."""
    path = open_lock_path(board)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def board_files_lock(board: Path, on_wait: Callable[[], None] | None = None) -> AbstractContextManager[None]:
    """Held while the files of a board are moved: waits until no question has the board open. Take it once per
    process: a second flock on another descriptor of the same file would wait for the first forever."""
    return _exclusive_lock(open_lock_path(board), on_wait)


def export_lock(results: Path, repo: str) -> AbstractContextManager[None]:
    return _exclusive_lock(results.resolve() / f".{repo}.export.lock")


@contextmanager
def board_lock_if_free(board: Path) -> Iterator[bool]:
    """The board lock when no other command holds it, without waiting. Yields whether this process got it."""
    path = lock_path(board)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


@contextmanager
def _exclusive_lock(path: Path, on_wait: Callable[[], None] | None = None) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    # All processes need the same inode, even after the last lock holder exits.
    with path.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if on_wait is not None:
                on_wait()
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield
