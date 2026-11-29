"""The status file of a repo: what a round does right now.

The export is written when a round ends, so it never shows a run that is under way. The runner writes this
small file beside the export while it works, and the dashboard sends it on to an open page. It is for a
reader who waits: a round never fails because the file could not be written (docs/adr/0294).
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from checky.llm.usage import now_iso

WRITE_EVERY_SECONDS = 0.5  # a thinker may report progress far more often than a reader can follow
EVENTS_KEPT = 30  # the runs of a round that a reader sees, newest last
BEAT_SECONDS = 30  # a fetch or a thinker can work for many minutes without a word: the file says it is alive


class StatusFile:
    def __init__(self, path: Path, **fixed: Any):
        self.path = path
        self.state: dict[str, Any] = dict(fixed)
        self._written = 0.0
        self._lock = threading.Lock()  # the heartbeat writes from its own thread

    @classmethod
    def load(cls, path: Path) -> StatusFile:
        """The status file with what it holds now, so a command can add to the state another one wrote."""
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        return cls(path, **(state if isinstance(state, dict) else {}))

    def fail(self, error: str, **fields: Any) -> None:
        """The round ended with an error: a reader sees it until the next round starts."""
        self.write(state="failed", error=error, current=None, phase=None, finished_at=now_iso(), **fields)

    def event(self, item: dict[str, Any], **fields: Any) -> None:
        """A run ended: keep it in the list of the round and write at once."""
        self.state["events"] = [*self.state.get("events", []), item][-EVENTS_KEPT:]
        self.write(**fields)

    @contextmanager
    def alive(self, every: float = BEAT_SECONDS) -> Iterator[None]:
        """Write the file at least every ``every`` seconds while the block runs, so a reader can tell a long step
        from a process that died. A reader takes ten minutes without a write as dead."""
        stop = threading.Event()

        def beat() -> None:
            while not stop.wait(every):
                if self.state.get("state") == "running":
                    self.write()

        thread = threading.Thread(target=beat, name="status-heartbeat", daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=5)

    def write(self, *, often: bool = False, **fields: Any) -> None:
        """Set the fields and write the file. ``often``: this call comes many times a second, so skip the
        write when the last one was a moment ago. The fields are kept for the next write."""
        with self._lock:
            self._write(often, fields)

    def _write(self, often: bool, fields: dict[str, Any]) -> None:
        self.state.update(fields)
        if often and time.monotonic() - self._written < WRITE_EVERY_SECONDS:
            return
        self._written = time.monotonic()
        self.state["updated_at"] = now_iso()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            partial = self.path.with_name(self.path.name + ".partial")
            partial.write_text(json.dumps(self.state, ensure_ascii=False) + "\n", encoding="utf-8")
            partial.replace(self.path)  # a reader never sees half a file
        except OSError:
            pass
