"""The advisory lock shared by CLI commands that write the board or its export."""

import fcntl
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path


def lock_path(board: Path) -> Path:
    path = board.resolve()
    return path.with_name(f"{path.name}.lock")


def board_lock(board: Path, on_wait: Callable[[], None]) -> AbstractContextManager[None]:
    return _exclusive_lock(lock_path(board), on_wait)


def export_lock(results: Path, repo: str) -> AbstractContextManager[None]:
    return _exclusive_lock(results.resolve() / f".{repo}.export.lock")


def org_export_lock(results: Path, org: str) -> AbstractContextManager[None]:
    # In the folder of the org files, so an org and a repo of the same name never share a lock.
    return _exclusive_lock(results.resolve() / "_orgs" / f".{org}.export.lock")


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
