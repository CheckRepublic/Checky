"""The status file of a repo: what a round does right now.

The export is written when a round ends, so it never shows a run that is under way. The runner writes this
small file beside the export while it works, and the dashboard sends it on to an open page. It is for a
reader who waits: a round never fails because the file could not be written (docs/adr/0283).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from checky.llm.usage import now_iso

WRITE_EVERY_SECONDS = 0.5  # a thinker may report progress far more often than a reader can follow


class StatusFile:
    def __init__(self, path: Path, **fixed: Any):
        self.path = path
        self.state: dict[str, Any] = dict(fixed)
        self._written = 0.0

    def write(self, *, often: bool = False, **fields: Any) -> None:
        """Set the fields and write the file. ``often``: this call comes many times a second, so skip the
        write when the last one was a moment ago. The fields are kept for the next write."""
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
