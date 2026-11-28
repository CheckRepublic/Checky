"""One analysis of one repo under its board lock: the body of ``checky run``, a round of ``checky watch`` and
a member of ``checky org run``."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from checky.board.lock import board_lock
from checky.board.store import Board
from checky.config import RepoConfig
from checky.export import export_board, results_dir
from checky.llm.gateway import ModelGateway
from checky.runner.runner import Runner


@dataclass
class RepoRun:
    report: list[dict[str, Any]] = field(default_factory=list)  # one line per executed thinker run
    changed: bool = False
    exported: Path | None = None  # the export folder, when it was written

    @property
    def failed(self) -> list[dict[str, Any]]:
        return [r for r in self.report if r["status"] == "failed"]


def run_repo(cfg: RepoConfig, board_file: Path, gateway: ModelGateway, *, max_stage: int = 5,
             only: set[str] | None = None, export: bool = True, export_unchanged: bool = True,
             results: Path | None = None, say: Callable[[str], None] = print,
             wait: Callable[[str], None] | None = None) -> RepoRun:
    """Run every thinker that has new input, then write the export.

    ``export_unchanged=False`` writes the export only when a run changed the board or there is no export yet,
    so a watch round without new input leaves the files and their stamp alone. ``wait`` says that another
    command holds the board (default: ``say``).
    """
    with board_lock(board_file, lambda: (wait or say)(f"Waiting for another command on {cfg.name}.")), \
            closing(Board(board_file)) as store:
        runner = Runner(cfg, store, gateway=gateway, max_stage=max_stage, only=only, log=say)
        store.set_meta("repo", cfg.name)
        out = RepoRun(runner.run(), runner.changed)
        manifest = (results or results_dir()) / cfg.name / "manifest.json"
        if export and (export_unchanged or runner.changed or not manifest.exists()):
            out.exported = export_board(cfg, store, runner.frames, results)
        return out
