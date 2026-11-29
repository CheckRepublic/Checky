"""The answers of paid models, kept by the request that got them.

The board is rebuilt, not migrated, and a thinker whose code changed runs again. Both would pay a second
time for an answer that is already known. So an answer is a file outside the board, named by the hash of the
request: the mode and models of the thinker, the instructions, the input and the schema. The same request
gets the same answer without a call. Only live answers are kept. See docs/adr/0315.

``CHECKY_LLM_CACHE`` names the folder, or switches the store off with "off". Default: <data dir>/llm-answers.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from checky.board.model import content_hash
from checky.config import data_dir
from checky.llm.gateway import ModelResult


class Answers:
    # shortcut: the folder only grows, one small file per request. Add a clean-up when it gets large.
    def __init__(self, folder: Path):
        self.folder = folder

    @classmethod
    def from_env(cls) -> Answers | None:
        value = os.environ.get("CHECKY_LLM_CACHE", "")
        if value.lower() == "off":
            return None
        return cls(Path(value).expanduser() if value else data_dir() / "llm-answers")

    @staticmethod
    def key(request: dict[str, Any]) -> str:
        return content_hash(request, 40)

    def _path(self, key: str) -> Path:
        return self.folder / key[:2] / f"{key}.json"

    def get(self, key: str) -> ModelResult | None:
        """The kept answer as a result without tokens and cost, or None. A file that cannot be read is no answer."""
        try:
            kept = json.loads(self._path(key).read_text(encoding="utf-8"))
            return ModelResult(kept["data"], model=kept["model"], provider=kept["provider"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def put(self, key: str, result: ModelResult) -> None:
        """Keep an answer. A folder that cannot be written costs the next request, not this run."""
        path = self._path(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_name(path.name + ".partial")
            partial.write_text(json.dumps({"data": result.data, "model": result.model, "provider": result.provider},
                                          ensure_ascii=False), encoding="utf-8")
            partial.replace(path)  # a reader never sees half a file
        except OSError:
            pass

    def forget(self, keys: list[str]) -> None:
        for key in keys:
            self._path(key).unlink(missing_ok=True)
