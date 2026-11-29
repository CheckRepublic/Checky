"""``checky doctor <repo>``: check that the tables of a board agree with each other (docs/adr/0311)."""

from __future__ import annotations

from contextlib import closing
from pathlib import Path

import typer

from checky.board.doctor import check_board
from checky.board.store import Board
from checky.config import board_path, load_repo


def register(app: typer.Typer) -> None:
    @app.command("doctor")
    def doctor(repo: str, board: Path | None = None) -> None:
        """Check the board of a repo. It only reads, and ends with code 1 when a rule is broken."""
        path = board or board_path(load_repo(repo).name)
        if not path.is_file():
            typer.echo(f"no board in {path}")
            raise typer.Exit(2)
        with closing(Board(path, read_only=True)) as store:
            problems = check_board(store)
        for line in problems:
            typer.echo(line)
        typer.echo(f"{len(problems)} broken rules" if problems else "the board is sound")
        if problems:
            raise typer.Exit(1)
