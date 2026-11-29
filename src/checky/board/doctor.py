"""The board check: what must hold on every board, whatever the thinkers wrote.

The write gate checks each note when it comes in. This check reads the board as a whole afterwards and
names every place where the tables no longer agree with each other. It only reads. See docs/adr/0311.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from checky.board.store import Board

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
    runs = board.current_run_ids()
    current = board.current_note_ids()
    notes = {row["id"]: row for row in db.execute("SELECT id, level, attachment_hash, run_id FROM notes")}

    gone = current - notes.keys()
    if gone:
        problems.append(_line(len(gone), "notes are the output of a current run but not on the board", gone))

    known_runs = {row["id"] for row in db.execute("SELECT id FROM runs")}
    lost = {i for i, row in notes.items() if row["run_id"] not in known_runs}
    if lost:
        problems.append(_line(len(lost), "notes name a run that has no record", lost))

    # what the current runs state: every end of a relation is a note, and every note from E1 on has a source
    derived: set[str] = set()
    dangling: set[str] = set()
    for row in db.execute("SELECT run_id, src, dst, type FROM run_relations"):
        if row["run_id"] not in runs:
            continue
        if row["src"] not in notes or row["dst"] not in notes:
            dangling.add(f"{row['src']} -> {row['dst']}")
        elif row["type"] == "derived_from":
            derived.add(row["src"])
    if dangling:
        problems.append(_line(len(dangling), "relations of current runs point to a note that is not on the board",
                              dangling))
    orphans = {i for i in current & notes.keys() if notes[i]["level"] >= 1 and i not in derived}
    if orphans:
        problems.append(_line(len(orphans), "current notes from E1 on have no derived_from relation", orphans))

    # a relation is stored once and once per run that states it: both tables must hold the same relations
    same = "m.src=r.src AND m.dst=r.dst AND m.type=r.type AND m.selector=r.selector"
    for sql, what in (
        (f"SELECT m.src, m.dst FROM run_relations m LEFT JOIN relations r ON {same} WHERE r.src IS NULL",
         "relations are stated by a run but missing in the relations table"),
        (f"SELECT r.src, r.dst FROM relations r LEFT JOIN run_relations m ON {same} WHERE m.src IS NULL",
         "relations are stated by no run"),
    ):
        rows = db.execute(sql).fetchall()
        if rows:
            problems.append(_line(len(rows), what, {f"{r['src']} -> {r['dst']}" for r in rows}))

    missing = {i for i in current & notes.keys() if notes[i]["attachment_hash"]
               and not (board.attachment_dir / f"{notes[i]['attachment_hash']}.json.gz").is_file()}
    if missing:
        problems.append(_line(len(missing), "current notes have no attachment file", missing))

    indexed = db.execute("SELECT COUNT(*) AS n FROM notes_fts").fetchone()["n"]
    if indexed != len(notes):
        problems.append(f"the search index holds {indexed} notes, the board {len(notes)}")

    twice = db.execute(
        "SELECT thinker, frame_key FROM runs WHERE status IN ('done', 'partial') "
        "GROUP BY thinker, frame_key, seq HAVING COUNT(*) > 1").fetchall()
    if twice:
        problems.append(_line(len(twice), "thinkers have two runs with the same place in the order",
                              {f"{r['thinker']} {r['frame_key']}" for r in twice}))

    before = (now - RUNNING_TOO_LONG).strftime("%Y-%m-%dT%H:%M:%SZ")
    stuck = db.execute("SELECT thinker, frame_key, started_at FROM runs WHERE status='running' AND started_at<?",
                       (before,)).fetchall()
    if stuck:
        problems.append(_line(len(stuck), "runs are still marked as running after more than an hour",
                              {f"{r['thinker']} {r['frame_key']} since {r['started_at']}" for r in stuck}))
    return problems
