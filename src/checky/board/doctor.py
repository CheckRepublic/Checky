"""The board check: what must hold on every board, whatever the thinkers wrote.

The write gate checks each note when it comes in. This check reads the board as a whole afterwards and
names every place where the tables no longer agree with each other. It only reads. See docs/adr/0311.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from checky.board.store import LIVE, Board

EXAMPLES = 3
RUNNING_TOO_LONG = timedelta(hours=1)  # no thinker works that long on one input set


def _line(count: int, what: str, examples: Iterable[str]) -> str:
    shown = sorted(examples)[:EXAMPLES]
    return f"{count} {what}, for example {', '.join(shown)}" if shown else f"{count} {what}"


def check_board(board: Board, now: datetime | None = None) -> list[str]:
    """One line per broken rule, with a count and a few examples. An empty list: the board is sound."""
    with board.snapshot():
        return _check(board, now or datetime.now(UTC))


def _check(board: Board, now: datetime) -> list[str]:
    db = board.db
    problems: list[str] = []
    current = board.current_note_ids()
    notes = {row["id"]: row for row in db.execute("SELECT id, level, attachment_hash, run_id FROM notes")}

    gone = current - notes.keys()
    if gone:
        problems.append(_line(len(gone), "notes are the output of a current run but not on the board", gone))

    known_runs = {row["id"]: row["status"] for row in db.execute("SELECT id, status FROM runs")}
    lost = {i for i, row in notes.items() if row["run_id"] not in known_runs}
    if lost:
        problems.append(_line(len(lost), "notes name a run that has no record", lost))

    slots = db.execute("SELECT thinker, frame_key, run_id FROM current").fetchall()
    unshown = {f"{r['thinker']} {r['frame_key']}" for r in slots if known_runs.get(r["run_id"]) not in ("done", "partial")}
    if unshown:
        problems.append(_line(len(unshown), "current runs have no record or are neither done nor partial", unshown))
    # a slot is found by thinker and frame, and read through ``live``: both must say what the run and meta say
    moved = {f"{r['thinker']} {r['frame_key']}" for r in db.execute(
        "SELECT c.thinker, c.frame_key FROM current c JOIN runs r ON r.id=c.run_id "
        "WHERE r.thinker<>c.thinker OR r.frame_key<>c.frame_key")}
    if moved:
        problems.append(_line(len(moved), "current runs belong to another thinker or frame", moved))
    stale = {f"{r['thinker']} {r['frame_key']}" for r in db.execute(
        f"SELECT thinker, frame_key FROM current WHERE live IS NOT {LIVE}")}
    if stale:
        problems.append(_line(len(stale), "slots do not agree with the frames and thinkers of the last analysis",
                              stale))
    for table, what in (("run_relations", "relations"), ("run_inputs", "inputs")):
        count = db.execute(f"SELECT COUNT(*) AS n FROM (SELECT DISTINCT run_id FROM {table} "
                           "WHERE run_id NOT IN (SELECT id FROM runs))").fetchone()["n"]
        if count:
            problems.append(f"{count} runs have {what} but no record")
    outside = {row["note_id"] for row in db.execute("SELECT DISTINCT note_id FROM run_outputs")} - notes.keys() - gone
    if outside:
        problems.append(_line(len(outside), "notes are the output of an earlier run but not on the board", outside))

    # what the current runs state: every end of a relation is a note, and every note from E1 on has a source
    derived: set[str] = set()
    dangling: set[str] = set()
    for rel in board.relations():
        if rel.src not in notes or rel.dst not in notes:
            dangling.add(f"{rel.src} -> {rel.dst}")
        elif rel.type == "derived_from":
            derived.add(rel.src)
    if dangling:
        problems.append(_line(len(dangling), "relations of current runs point to a note that is not on the board",
                              dangling))
    orphans = {i for i in current & notes.keys() if notes[i]["level"] >= 1 and i not in derived}
    if orphans:
        problems.append(_line(len(orphans), "current notes from E1 on have no derived_from relation", orphans))

    # a kept note finds its relations in its origins
    unknown = {f"{r['note_id']} from {r['origin_run']}" for r in db.execute(
        "SELECT note_id, origin_run FROM run_outputs WHERE origin_run NOT IN (SELECT id FROM runs)")}
    if unknown:
        problems.append(_line(len(unknown), "outputs name an origin run that has no record", unknown))

    missing = {i for i in current & notes.keys() if notes[i]["attachment_hash"]
               and not (board.attachment_dir / f"{notes[i]['attachment_hash']}.json.gz").is_file()}
    if missing:
        problems.append(_line(len(missing), "current notes have no attachment file", missing))

    indexed = db.execute("SELECT COUNT(*) AS n FROM notes_fts").fetchone()["n"]
    if indexed != len(notes):
        problems.append(f"the search index holds {indexed} notes, the board {len(notes)}")

    before = (now - RUNNING_TOO_LONG).strftime("%Y-%m-%dT%H:%M:%SZ")
    stuck = db.execute("SELECT thinker, frame_key, started_at FROM runs WHERE status='running' AND started_at<?",
                       (before,)).fetchall()
    if stuck:
        problems.append(_line(len(stuck), "runs are still marked as running after more than an hour",
                              {f"{r['thinker']} {r['frame_key']} since {r['started_at']}" for r in stuck}))
    return problems
