"""The advisory lock shared by CLI commands that write the board or its export."""

import fcntl
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path


def lock_path(board: Path) -> Path:
    path = board.resolve()
    return path.with_name(f"{path.name}.lock")


@contextmanager
def board_lock(board: Path, on_wait: Callable[[], None]) -> Iterator[None]:
    path = lock_path(board)
    path.parent.mkdir(parents=True, exist_ok=True)
    # All processes need the same inode, even after the last lock holder exits.
    with path.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            on_wait()
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield
