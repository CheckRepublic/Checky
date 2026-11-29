"""``checky rebuild <repo>`` and ``checky restore <repo> <backup>``: start a board again from nothing.

A rebuild sets the board aside and runs everything again: every feeder reads its source, every thinker
runs, every model is asked again. What is set aside is the board file and its attachments, so all notes,
relations and run records. What stays: the clone, the GitHub cache, the review log with the verdicts of
humans (the new board reads them again) and the usage log. The export stays until the new board writes
its own, so the pages show the old analysis while the new one is built.

A restore puts a board that was set aside back in place and sets the current one aside, so it is a
switch between two boards and loses nothing (docs/adr/0293).
"""

from __future__ import annotations

import logging
import re
import shutil
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import typer

from checky.board.lock import board_files_lock, board_lock
from checky.board.store import Board, BoardOutdated
from checky.commands.watch import PHASES, cycle, fetch_clone, fetch_github, fetch_reviews
from checky.config import board_path, data_dir, load_repo
from checky.export import export_board, status_path
from checky.llm.gateway import ModelUnavailable, build_gateway
from checky.llm.usage import budget_state, now_iso
from checky.runner.status import StatusFile

log = logging.getLogger("checky.rebuild")
BACKUP_ID = re.compile(r"^\d{8}T\d{6}Z(-\d+)?$")


def backup_dir(repo: str) -> Path:
    return data_dir() / "backup" / repo


def backups(repo: str) -> list[dict[str, Any]]:
    """The boards of a repo that were set aside, oldest first: the id to restore one, and when it was set aside."""
    folder = backup_dir(repo)
    found = sorted(p.name for p in folder.iterdir() if BACKUP_ID.match(p.name) and (p / "board.sqlite").is_file()) \
        if folder.is_dir() else []
    return [{"id": name, "set_aside_at": f"{name[:4]}-{name[4:6]}-{name[6:8]}T{name[9:11]}:{name[11:13]}:{name[13:15]}Z"}
            for name in found]


def _parts(board_file: Path) -> list[tuple[Path, str]]:
    """The files of a board and the name each has in a backup: the database, its write-ahead files, the attachments."""
    return [(board_file, "board.sqlite"), (Path(f"{board_file}-wal"), "board.sqlite-wal"),
            (Path(f"{board_file}-shm"), "board.sqlite-shm"), (board_file.with_suffix(".att"), "board.att")]


def set_aside(repo: str, board_file: Path, on_wait: Callable[[], None] | None = None) -> str | None:
    """Move the board into a new backup folder. Returns the id of the backup, None when there is no board.
    The caller holds the lock of the board; this waits for the questions that have it open."""
    with board_files_lock(board_file, on_wait):
        return _move_aside(repo, board_file)


def _move_aside(repo: str, board_file: Path) -> str | None:
    if not board_file.exists():
        return None
    name = now_iso().replace("-", "").replace(":", "")
    taken = {p.name for p in backup_dir(repo).iterdir()} if backup_dir(repo).is_dir() else set()
    if name in taken:  # two in the same second
        name = next(f"{name}-{n}" for n in range(2, 1000) if f"{name}-{n}" not in taken)
    target = backup_dir(repo) / name
    target.mkdir(parents=True)
    for part, as_name in _parts(board_file):
        if part.exists():
            shutil.move(str(part), target / as_name)
    return name


def put_back(repo: str, board_file: Path, backup: str, on_wait: Callable[[], None] | None = None) -> str | None:
    """Put a backup in the place of the board and set the current board aside. Returns the id under which the
    current board was set aside. Raises ValueError for a backup that is not there or cannot be read. The caller
    holds the lock of the board; this waits for the questions that have it open."""
    source = backup_dir(repo) / backup
    if not BACKUP_ID.match(backup) or not (source / "board.sqlite").is_file():
        raise ValueError(f"no backup {backup} of {repo}")
    try:  # before anything moves: a board of an older version cannot be opened
        with closing(Board(source / "board.sqlite", read_only=True)) as old:
            old.get_meta("frames")
    except (sqlite3.Error, BoardOutdated) as err:
        raise ValueError(f"backup {backup} cannot be read by this version: {err}") from err
    with board_files_lock(board_file, on_wait):
        current = _move_aside(repo, board_file)
        board_file.parent.mkdir(parents=True, exist_ok=True)
        for part, as_name in _parts(board_file):
            if (source / as_name).exists():
                shutil.move(str(source / as_name), part)
    shutil.rmtree(source, ignore_errors=True)
    return current


def register(app: typer.Typer) -> None:
    @app.command("rebuild")
    def rebuild(
        repo: str = typer.Argument(..., help="Name of a file in config/repos, or a path to a YAML file."),
        llm: str | None = typer.Option(None, help="off | fake | live. Default: live when a key is set, else off."),
        results: Path | None = typer.Option(None, help="Folder for the export. Default: ./results"),
        fetch: bool = typer.Option(True, help="Fetch the clone and the GitHub cache before the run."),
    ) -> None:
        """Set the board aside and run everything again from nothing. `checky restore` switches back."""
        cfg = load_repo(repo)
        try:
            gateway = build_gateway(llm)
        except ModelUnavailable as err:
            typer.echo(f"{err}. Run with --llm off or --llm fake.")
            raise typer.Exit(2) from err
        path = board_path(cfg.name)
        # The fetch takes minutes for a long history, before any thinker runs: a reader of the status file sees
        # what the rebuild does meanwhile, not "nothing runs" (docs/adr/0293).
        status = StatusFile(status_path(cfg.name, results))
        status.write(state="running", source="rebuild", round_started_at=now_iso(), finished_at=None, round=1,
                     step=0, steps=0, ran=0, failed=0, cost_usd=0.0, current=None, events=[], error=None,
                     budget=budget_state(), phase="fetching the repository")
        backup = None
        try:
            # a fetch prints nothing for minutes while it pages through the history: the heartbeat says it lives
            with status.alive():
                # Fetch first: it takes minutes for a long history, and the board stays in place meanwhile. A watcher
                # that finds no board would start the analysis from zero itself, with its own budget.
                if fetch:
                    # the reviews and discussions too: a rebuild is the whole data, and the watcher fetches
                    # them only once a day (docs/adr/0342)
                    for source, phase in ((fetch_clone, PHASES["fetch_clone"]), (fetch_github, PHASES["fetch_github"]),
                                          (fetch_reviews, PHASES["fetch_reviews"])):
                        status.write(phase=phase, detail=None)
                        log.info("%s: rebuild: %s", cfg.name, phase)
                        try:
                            # the last line of the fetch says how far it is: "pulls: 6807 rows, 512.3s"
                            source(cfg, lambda text: (typer.echo(text), status.write(often=True, detail=text[:200])))
                        except Exception as err:  # a source that is away: build from what is there
                            log.exception("%s: rebuild: %s failed, going on with what is there", cfg.name, source.__name__)
                            typer.echo(f"{source.__name__} failed, the rebuild goes on with what is there: "
                                       f"{type(err).__name__}: {err}", err=True)
            status.write(phase="setting the board aside", detail=None)
            with board_lock(path, lambda: typer.echo(f"Waiting for another command on {cfg.name}.", err=True)):
                backup = set_aside(cfg.name, path, lambda: typer.echo(f"Waiting for questions on {cfg.name}.", err=True))
            typer.echo(f"the board of {cfg.name} is set aside as {backup}" if backup else f"{cfg.name} had no board")
            log.info("%s: rebuild: board set aside as %s", cfg.name, backup)
            status.write(phase="starting the analysis from zero")
            typer.echo(f"rebuilding {cfg.name} with models {gateway.mode}")
            cycle(cfg, path, gateway, results=results, say=typer.echo, source="rebuild")
        except BaseException as err:
            log.exception("%s: rebuild broke", cfg.name)
            # the reader must see that the rebuild broke, and where: the runner says so for a round that broke
            now = StatusFile.load(status.path)
            if now.state.get("state") != "failed":
                now.fail(f"{type(err).__name__}: {err}".splitlines()[0][:400] if str(err) else type(err).__name__,
                         source="rebuild")
            raise
        if backup:
            typer.echo(f"to switch back: checky restore {repo} {backup}")

    @app.command("restore")
    def restore(
        repo: str = typer.Argument(..., help="Name of a file in config/repos, or a path to a YAML file."),
        backup: str | None = typer.Argument(None, help="Id of a backup. Without it the backups are listed."),
        results: Path | None = typer.Option(None, help="Folder for the export. Default: ./results"),
    ) -> None:
        """Put a board that was set aside back in place and write its export. The current board is set aside."""
        cfg = load_repo(repo)
        if backup is None:
            for item in backups(cfg.name):
                typer.echo(f"{item['id']}  set aside {item['set_aside_at']}")
            return
        path = board_path(cfg.name)
        with board_lock(path, lambda: typer.echo(f"Waiting for another command on {cfg.name}.", err=True)):
            try:
                current = put_back(cfg.name, path, backup,
                                   lambda: typer.echo(f"Waiting for questions on {cfg.name}.", err=True))
            except ValueError as err:
                typer.echo(str(err), err=True)
                raise typer.Exit(1) from err
            with closing(Board(path)) as store:
                out = export_board(cfg, store, None, results)  # the frames as that board recorded them
        typer.echo(f"restored {backup}, exported to {out}"
                   + (f". The board before is set aside as {current}" if current else ""))
