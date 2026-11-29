"""``checky why <repo> <thinker>``: why a thinker ran again, as the notes by which its input set changed."""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from typing import Any

import typer

from checky.board.store import Board
from checky.config import board_path, load_repo


def why_ran(board: Board, thinker: str, frame_key: str) -> dict[str, Any] | None:
    """The current run of a thinker and frame against the run it replaced: the input notes it has more and
    less, by kind, with their summaries. None when the thinker has no current run there."""
    slot = board.db.execute(
        "SELECT r.*, c.ord AS slot_ord, c.before FROM current c JOIN runs r ON r.id=c.run_id "
        "WHERE c.thinker=? AND c.frame_key=?", (thinker, frame_key)).fetchone()
    if slot is None:
        return None
    before = board.db.execute("SELECT * FROM runs WHERE id=?", (slot["before"],)).fetchone()
    out: dict[str, Any] = {"run": _run(slot), "before": _run(before) if before else None,
                           "selected_again": slot["slot_ord"] > slot["ord"], "added": {}, "removed": {}, "other": []}
    if before is None:
        return out
    added, removed = board.input_diff(before["id"], slot["id"])
    notes = {n.id: n for n in board.get_many([*added, *removed])}
    for key, ids in (("added", added), ("removed", removed)):
        for note_id in ids:
            note = notes.get(note_id)
            out[key].setdefault(note.kind if note else "?", []).append(
                {"id": note_id, "summary": note.summary if note else "not on the board"})
    if not added and not removed:
        # the hash covers more than the input notes (runner._maybe_run)
        if slot["input_hash"] == before["input_hash"]:
            out["other"].append(f"the same input set: the run before is {before['status']} and was tried again")
        for field in ("version", "models"):
            if slot[field] != before[field]:
                out["other"].append(f"{field} {before[field]} before, {slot[field]} now")
        if slot["input_hash"] != before["input_hash"] and not out["other"]:
            out["other"].append("the fingerprint of the thinker changed: its settings or, for a feeder, the state "
                                "of its source. The board does not store it, only the hash")
    return out


def _run(row: Any) -> dict[str, Any]:
    return {key: row[key] for key in ("id", "status", "started_at", "version", "models", "input_count", "input_hash")}


def _print(thinker: str, frame_key: str, why: dict[str, Any]) -> None:
    run, before = why["run"], why["before"]
    how = "selected again" if why["selected_again"] else run["status"]
    typer.echo(f"{thinker} at {frame_key}: run {run['id']} ({how}, started {run['started_at']}, "
               f"{run['input_count']} inputs)")
    if before is None:
        typer.echo("no shown run before it: the first run of this thinker and frame")
        return
    typer.echo(f"against run {before['id']} ({before['status']}, started {before['started_at']}, "
               f"{before['input_count']} inputs)")
    for key, word in (("added", "new"), ("removed", "gone")):
        for kind, notes in sorted(why[key].items()):
            typer.echo(f"{word} {kind}: {len(notes)}")
            for note in notes:
                typer.echo(f"  {note['id']} {note['summary']}")
    for line in why["other"]:
        typer.echo(line)


def register(app: typer.Typer) -> None:
    @app.command("why")
    def why(repo: str, thinker: str, frame: str | None = typer.Option(None, help="Frame key, for example repo or "
                                                                       "snap:<commit>. Needed when there are several."),
            board: Path | None = None, as_json: bool = typer.Option(False, "--json")) -> None:
        """Why a thinker ran again: the notes by which its input set differs from the run before. Reads only."""
        path = board or board_path(load_repo(repo).name)
        if not path.is_file():
            typer.echo(f"no board in {path}")
            raise typer.Exit(2)
        with closing(Board(path, read_only=True)) as store:
            frames = [r["frame_key"] for r in store.db.execute(
                "SELECT frame_key FROM current WHERE thinker=? ORDER BY frame_key", (thinker,))]
            if frame is None and len(frames) == 1:
                frame = frames[0]
            if frame is None or frame not in frames:
                typer.echo(f"{thinker} has a current run at: {', '.join(frames)}. Name one with --frame."
                           if frames else f"{thinker} has no current run on this board")
                raise typer.Exit(2)
            found = why_ran(store, thinker, frame)
        if as_json:
            typer.echo(json.dumps(found, ensure_ascii=False))
        else:
            _print(thinker, frame, found)
