"""The blackboard: one SQLite file per repo with the tables notes, runs, their relations and what is current.

Append only. A correction is a new note with a ``supersedes`` relation. A run row is written when the run
starts and once more when it ends; after that only ``current`` changes. Large structures live as gzip files
next to the database, named by their content hash.
"""

from __future__ import annotations

import gzip
import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from checky.board.model import Note, Relation, canonical

# Whether a slot counts: its frame and its thinker are in the lists of the last analysis.
LIVE = """(
        ((SELECT value IN ('[]', 'null') FROM meta WHERE key='frames') IS NOT 0
         OR frame_key IN (SELECT json_extract(j.value, '$.key') FROM meta m, json_each(m.value) j WHERE m.key='frames'))
        AND ((SELECT value IN ('[]', 'null') FROM meta WHERE key='thinkers') IS NOT 0
             OR thinker IN (SELECT j.value FROM meta m, json_each(m.value) j WHERE m.key='thinkers')))"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    level INTEGER NOT NULL,
    summary TEXT NOT NULL,
    subject TEXT NOT NULL,
    time_model TEXT NOT NULL,
    valid_from TEXT NOT NULL,
    valid_to TEXT,
    recorded_at TEXT NOT NULL,
    status TEXT NOT NULL,
    confidence REAL,
    payload TEXT NOT NULL,
    locator TEXT,
    finding_key TEXT,
    attachment_hash TEXT,
    frame TEXT NOT NULL,
    run_id TEXT NOT NULL,
    thinker TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS notes_kind ON notes(kind, frame);
CREATE INDEX IF NOT EXISTS notes_finding_key ON notes(finding_key);
CREATE TABLE IF NOT EXISTS note_subjects (
    note_id TEXT NOT NULL,
    type TEXT NOT NULL,
    ref TEXT NOT NULL,
    PRIMARY KEY (note_id, type, ref)
);
CREATE INDEX IF NOT EXISTS note_subjects_ref ON note_subjects(type, ref);
CREATE TABLE IF NOT EXISTS runs (
    ord INTEGER PRIMARY KEY AUTOINCREMENT,  -- the order in which runs started, set once
    id TEXT NOT NULL UNIQUE,
    thinker TEXT NOT NULL,
    version TEXT NOT NULL,
    type TEXT NOT NULL,
    frame TEXT NOT NULL,
    frame_key TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    input_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    model TEXT,
    models TEXT,
    rejected TEXT NOT NULL DEFAULT '[]',
    error TEXT,
    cap INTEGER  -- the cap of findings per detector the run worked with, for a thinker that writes findings
);
CREATE INDEX IF NOT EXISTS runs_thinker ON runs(thinker, frame_key, status);
-- the relations each run stated, once per run
CREATE TABLE IF NOT EXISTS run_relations (
    run_id TEXT NOT NULL,
    src TEXT NOT NULL,
    dst TEXT NOT NULL,
    type TEXT NOT NULL,
    selector TEXT NOT NULL DEFAULT '',
    confidence REAL,
    PRIMARY KEY (run_id, src, dst, type, selector)
);
CREATE INDEX IF NOT EXISTS run_relations_src ON run_relations(src);
CREATE INDEX IF NOT EXISTS run_relations_dst ON run_relations(dst);
-- The output of a run: the notes it emitted and the notes it kept. origin_run: a run whose relations to or from
-- the note count for this run too. An emitted note has the run itself. A kept note has the origins it had in the
-- run it was kept from, and that run when it stated relations on the note, so mostly one row.
CREATE TABLE IF NOT EXISTS run_outputs (
    run_id TEXT NOT NULL,
    note_id TEXT NOT NULL,
    origin_run TEXT NOT NULL,
    PRIMARY KEY (run_id, note_id, origin_run)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS run_outputs_note ON run_outputs(note_id, origin_run);
-- the input set of a run, the ids its input hash covers
CREATE TABLE IF NOT EXISTS run_inputs (
    run_id TEXT NOT NULL,
    note_id TEXT NOT NULL,
    PRIMARY KEY (run_id, note_id)
) WITHOUT ROWID;
-- the run whose output is shown, one per thinker and frame. ord: the place of the slot in the order of the runs,
-- the start of its run, or for a run that was selected again the last start before that. before: the run that
-- held the slot until then, which the order of the runs cannot tell after a selection. live: see below.
CREATE TABLE IF NOT EXISTS current (
    thinker TEXT NOT NULL,
    frame_key TEXT NOT NULL,
    run_id TEXT NOT NULL UNIQUE,
    ord INTEGER NOT NULL,
    before TEXT,
    live INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (thinker, frame_key)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- Only frames and thinkers of the last analysis count (meta "frames" and "thinkers"; an empty or missing list
-- sets no limit). The slot of an old head, of a snapshot that is no longer configured, or of a thinker that is
-- gone stays, and is current again when its frame or thinker returns. SQLite keeps ``live`` in step with meta,
-- also for a write of another process. Reading the lists in every statement instead cost about 20 microseconds
-- per statement on a board with 44 frames, and inside a correlated subquery once per row.
CREATE TRIGGER IF NOT EXISTS current_live_new AFTER INSERT ON current BEGIN
    UPDATE current SET live = {LIVE} WHERE thinker=NEW.thinker AND frame_key=NEW.frame_key;
END;
-- set_meta replaces the row, which is an insert
CREATE TRIGGER IF NOT EXISTS current_live_meta AFTER INSERT ON meta WHEN NEW.key IN ('frames', 'thinkers') BEGIN
    UPDATE current SET live = {LIVE};
END;
CREATE VIEW IF NOT EXISTS live_current AS SELECT thinker, frame_key, run_id, ord FROM current WHERE live;
CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(id UNINDEXED, kind UNINDEXED, summary);
""".replace("{LIVE}", LIVE)

# SQLite reads the old row on the right side, so ``before`` gets the run that leaves the slot
_TAKE_SLOT = ("before=CASE WHEN current.run_id=excluded.run_id THEN current.before ELSE current.run_id END, "
              "run_id=excluded.run_id, ord=excluded.ord")

SCHEMA_VERSION = 5  # raise it when the layout or the meaning of ids changes

# A run whose output is shown. "partial" is a run of a model thinker that stopped early or had refused
# items: its output is current like that of a "done" run, but its input set does not count as processed.
_SHOWN = "status IN ('done', 'partial')"
_SHOWN_STATUS = ("done", "partial")
# a note that is the output of a current run, for a column that holds a note id
_CURRENT_NOTE = ("EXISTS (SELECT 1 FROM run_outputs o JOIN live_current c ON c.run_id=o.run_id "
                 "WHERE o.note_id={})")


class BoardOutdated(RuntimeError):
    """The board file was written by an older version. Boards are rebuilt, not migrated."""


_NOTE_COLUMNS = (
    "id, kind, schema_version, level, summary, subject, time_model, valid_from, valid_to, "
    "recorded_at, status, confidence, payload, locator, finding_key, attachment_hash, frame, run_id, thinker"
)


def _row_to_note(row: sqlite3.Row) -> Note:
    return Note(
        id=row["id"],
        kind=row["kind"],
        schema_version=row["schema_version"],
        level=row["level"],
        summary=row["summary"],
        subject=json.loads(row["subject"]),
        time_model=row["time_model"],
        valid_from=row["valid_from"],
        valid_to=row["valid_to"],
        recorded_at=row["recorded_at"],
        status=row["status"],
        confidence=row["confidence"],
        payload=json.loads(row["payload"]),
        locator=json.loads(row["locator"]) if row["locator"] else None,
        finding_key=row["finding_key"],
        attachment_hash=row["attachment_hash"],
        frame=row["frame"],
        run_id=row["run_id"],
        thinker=row["thinker"],
    )


class Board:
    """Read and write access to one board file. Thinkers never get this object for writing."""

    def __init__(self, path: str | Path, *, read_only: bool = False):
        self.path = Path(path)
        self.attachment_dir = self.path.with_suffix(".att")
        if read_only:
            # Without a WAL to read, immutable mode avoids creating SQLite sidecars.
            mode = "" if Path(f"{self.path}-wal").exists() else "&immutable=1"
            self.db = sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro{mode}", uri=True)
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA busy_timeout=60000")
        self._check_schema()
        if not read_only:
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA synchronous=NORMAL")
            self.db.executescript(SCHEMA)
            self.db.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
            self.db.commit()
        self._attachment_cache: dict[str, Any] = {}
        self._depth = 0  # open transaction() blocks: their commits wait for the outermost one

    def _check_schema(self) -> None:
        tables = {r["name"] for r in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "notes" not in tables:
            return  # a new board
        version = None
        if "meta" in tables:
            row = self.db.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
            version = int(row["value"]) if row else None
        if version != SCHEMA_VERSION:
            self.db.close()
            raise BoardOutdated(
                f"{self.path} was written by an older version of Checky. Delete the file and its .att folder "
                "and run the analysis again."
            )

    def close(self) -> None:
        self.db.commit()
        self.db.close()

    # ---- transactions ----
    # Several processes write one board: the watcher, a run or a review, and every question (docs/adr/0290).
    # SQLite in WAL mode lets them read side by side and write one at a time. A write therefore never stays
    # open across a model call: start_run commits the row of a run before its thinker works, and the gate
    # writes the output of the run in one short transaction after the thinker is done.

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """One write transaction around a read-modify-write. Other writers wait for it (busy_timeout), the
        commits of the methods inside wait for its end, and an error or a stop by a signal rolls it back."""
        if self._depth == 0 and not self.db.in_transaction:
            self.db.execute("BEGIN IMMEDIATE")
        self._depth += 1
        try:
            yield
        except BaseException:
            self._depth -= 1
            if self._depth == 0:
                self.db.rollback()
            raise
        self._depth -= 1
        self._commit()

    @contextmanager
    def snapshot(self) -> Iterator[None]:
        """Reads that see one state of the board, also while another process writes, as the export needs."""
        if self.db.in_transaction:
            yield  # this connection writes: its reads see one state already
            return
        self.db.execute("BEGIN")
        try:
            yield
        finally:
            self.db.commit()

    def _commit(self) -> None:
        if self._depth == 0:
            self.db.commit()

    # ---- writing (used by the write gate and the runner only) ----

    def insert_note(self, note: Note) -> bool:
        """Append a note. Returns False when a note with the same content already exists."""
        cur = self.db.execute(
            f"INSERT OR IGNORE INTO notes ({_NOTE_COLUMNS}) VALUES ({','.join('?' * 19)})",
            (
                note.id,
                note.kind,
                note.schema_version,
                note.level,
                note.summary,
                canonical(note.subject),
                note.time_model,
                note.valid_from,
                note.valid_to,
                note.recorded_at,
                note.status,
                note.confidence,
                canonical(note.payload),
                canonical(note.locator) if note.locator else None,
                note.finding_key,
                note.attachment_hash,
                note.frame,
                note.run_id,
                note.thinker,
            ),
        )
        if cur.rowcount == 0:
            return False
        self.db.executemany(
            "INSERT OR IGNORE INTO note_subjects (note_id, type, ref) VALUES (?, ?, ?)",
            [(note.id, s["type"], s["ref"]) for s in note.subject],
        )
        self.db.execute(
            "INSERT INTO notes_fts (id, kind, summary) VALUES (?, ?, ?)", (note.id, note.kind, note.summary)
        )
        return True

    def insert_relation(self, rel: Relation, run_id: str) -> None:
        # Stored per run, so the relations of a run stay complete when another run states some of them too,
        # and come back whole when the run is selected again.
        self.db.execute(
            "INSERT OR REPLACE INTO run_relations (run_id, src, dst, type, selector, confidence) VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, rel.src, rel.dst, rel.type, rel.selector, rel.confidence),
        )

    def put_attachment(self, content_hash: str, obj: Any) -> None:
        self.attachment_dir.mkdir(parents=True, exist_ok=True)
        target = self.attachment_dir / f"{content_hash}.json.gz"
        if not target.exists():
            partial = target.with_suffix(".partial")
            with gzip.open(partial, "wt", encoding="utf-8") as fh:
                fh.write(canonical(obj))
            partial.replace(target)  # only a complete file gets the final name

    def commit(self) -> None:
        self._commit()

    # ---- runs ----

    def find_done_run(self, thinker: str, version: str, frame_key: str, input_hash: str) -> str | None:
        """The id of the run that processed this input set completely. A "partial" run does not match, so the
        thinker runs again and asks for what is missing. The id is the stored one: a retry has its own."""
        row = self.db.execute(
            "SELECT id FROM runs WHERE thinker=? AND version=? AND frame_key=? AND input_hash=? AND status='done' "
            "ORDER BY ord DESC LIMIT 1",
            (thinker, version, frame_key, input_hash),
        ).fetchone()
        return row["id"] if row else None

    def start_run(self, run: dict[str, Any]) -> str:
        """Record a run as running and commit it, so no write stays open while the thinker works. Returns the
        id the run got."""
        with self.transaction():
            return self._start_run(run)

    def _start_run(self, run: dict[str, Any]) -> str:
        # A retry of a failed, skipped or partial run has the same input and so the same id as the earlier
        # attempt. The earlier row stays as it is, with its tokens, its cost and, for a partial attempt, its
        # notes and relations, which stay current while the retry runs. The retry gets the id with its place in
        # the order behind it.
        ord_ = self.db.execute("SELECT COALESCE(MAX(ord), 0) + 1 AS o FROM runs").fetchone()["o"]
        run_id = run["id"]
        if self.db.execute("SELECT 1 FROM runs WHERE id=?", (run_id,)).fetchone():
            run_id = f"{run_id}~{ord_}"
        self.db.execute(
            "INSERT INTO runs (ord, id, thinker, version, type, frame, frame_key, input_hash, input_count, "
            "status, started_at, models, cap) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?)",
            (
                ord_,
                run_id,
                run["thinker"],
                run["version"],
                run["type"],
                canonical(run["frame"]),
                run["frame_key"],
                run["input_hash"],
                run["input_count"],
                run["started_at"],
                run.get("models"),  # model thinkers: the identity of the gateway the run worked with
                run.get("cap"),
            ),
        )
        self.db.executemany("INSERT OR IGNORE INTO run_inputs (run_id, note_id) VALUES (?, ?)",
                            [(run_id, note_id) for note_id in run.get("inputs", ())])
        return run_id

    def finish_run(self, run_id: str, *, outputs: Iterable[str] = (), kept: Iterable[str] = (),
                   **fields: Any) -> None:
        """Record the end of a run: its fields, its output (the notes it emitted and those it kept) and, when it
        is shown, that it is the current run of its thinker and frame. One transaction holds all of it."""
        if "rejected" in fields and not isinstance(fields["rejected"], str):
            fields["rejected"] = canonical(fields["rejected"])
        with self.transaction():
            sets = ", ".join(f"{k}=?" for k in fields)
            self.db.execute(f"UPDATE runs SET {sets} WHERE id=?", (*fields.values(), run_id))
            rows = [(run_id, note_id, run_id) for note_id in sorted(set(outputs))]
            if kept:
                rows += [(run_id, note_id, origin) for note_id, origin in self._origins(run_id, sorted(set(kept)))]
            self.db.executemany("INSERT OR IGNORE INTO run_outputs (run_id, note_id, origin_run) VALUES (?, ?, ?)",
                                rows)
            if fields.get("status") in _SHOWN_STATUS:
                # A run that started before the slot was set does not take it: the run that started later, or
                # the run that was selected again meanwhile, saw the newer input.
                self.db.execute(
                    "INSERT INTO current (thinker, frame_key, run_id, ord) "
                    "SELECT thinker, frame_key, id, ord FROM runs WHERE id=? "
                    f"ON CONFLICT (thinker, frame_key) DO UPDATE SET {_TAKE_SLOT} WHERE excluded.ord > current.ord",
                    (run_id,),
                )

    def select_run(self, run_id: str) -> None:
        """Make an earlier completed run the current one of its thinker and frame again."""
        with self.transaction():
            self.db.execute(
                "INSERT INTO current (thinker, frame_key, run_id, ord) "
                "SELECT thinker, frame_key, id, (SELECT MAX(ord) FROM runs) FROM runs WHERE id=? "
                f"ON CONFLICT (thinker, frame_key) DO UPDATE SET {_TAKE_SLOT}",
                (run_id,),
            )

    def input_diff(self, run_a: str, run_b: str) -> tuple[list[str], list[str]]:
        """The ids that the input set of ``run_b`` has and that of ``run_a`` has not, and the other way round."""
        def only(first: str, second: str) -> list[str]:
            return [row["note_id"] for row in self.db.execute(
                "SELECT note_id FROM run_inputs WHERE run_id=? EXCEPT SELECT note_id FROM run_inputs WHERE run_id=? "
                "ORDER BY note_id", (first, second))]

        return only(run_b, run_a), only(run_a, run_b)

    def output_ids(self, run_id: str) -> list[str]:
        return [row["note_id"] for row in self.db.execute(
            "SELECT DISTINCT note_id FROM run_outputs WHERE run_id=? ORDER BY note_id", (run_id,))]

    def current_run(self, thinker: str, frame_key: str) -> dict[str, Any] | None:
        """The run in the slot of a thinker and frame, also when the frame or the thinker is not live."""
        row = self.db.execute("SELECT c.run_id, r.cap FROM current c JOIN runs r ON r.id=c.run_id "
                              "WHERE c.thinker=? AND c.frame_key=?", (thinker, frame_key)).fetchone()
        return {"id": row["run_id"], "cap": row["cap"], "output_ids": self.output_ids(row["run_id"])} if row else None

    def analysis_completed(self, thinker: str, frame_key: str) -> bool:
        """An observed successful run, including one that emitted zero notes: the current run is done without an
        error or a refused item, and no run of this thinker and frame started after its slot was set."""
        row = self.db.execute(
            "SELECT r.status, r.error, r.rejected FROM live_current c JOIN runs r ON r.id=c.run_id "
            "WHERE c.thinker=? AND c.frame_key=? AND NOT EXISTS (SELECT 1 FROM runs n "
            "WHERE n.thinker=c.thinker AND n.frame_key=c.frame_key AND n.ord > c.ord)",
            (thinker, frame_key),
        ).fetchone()
        return row is not None and row["status"] == "done" and row["error"] is None and not json.loads(row["rejected"])

    def _origins(self, run_id: str, kept: list[str]) -> list[tuple[str, str]]:
        """(note, origin) for the notes a run keeps (docs/adr/0135). The source of a note is the last shown run of
        the thinker and frame that held it: the current run, or an older one when the thinker found the note in
        the history. The note takes the origins it had there, and the source itself when that run stated
        relations on it. A note no earlier run held has the keeping run as its origin."""
        return [(row["note_id"], row["origin"]) for row in self.db.execute(
            "WITH me AS (SELECT id, thinker, frame_key FROM runs WHERE id=:run), "
            "held AS (SELECT k.value AS note_id, COALESCE("
            "  (SELECT c.run_id FROM current c JOIN me ON c.thinker=me.thinker AND c.frame_key=me.frame_key "
            "   JOIN run_outputs o ON o.run_id=c.run_id AND o.note_id=k.value WHERE c.run_id<>:run), "
            "  (SELECT r.id FROM run_outputs o JOIN runs r ON r.id=o.run_id JOIN me ON r.thinker=me.thinker "
            f"   AND r.frame_key=me.frame_key WHERE o.note_id=k.value AND r.{_SHOWN} AND r.id<>:run "
            "   ORDER BY r.ord DESC LIMIT 1)) AS source FROM json_each(:kept) k) "
            "SELECT h.note_id, o.origin_run AS origin FROM held h "
            "JOIN run_outputs o ON o.run_id=h.source AND o.note_id=h.note_id "
            # one lookup per end, each with an index: an OR over both reads every relation of the source run
            # for every kept note, inside the write of finish_run
            "UNION SELECT h.note_id, h.source FROM held h WHERE EXISTS (SELECT 1 FROM run_relations m "
            "WHERE m.run_id=h.source AND m.src=h.note_id) OR EXISTS (SELECT 1 FROM run_relations m "
            "WHERE m.dst=h.note_id AND m.run_id=h.source) "
            "UNION SELECT h.note_id, :run FROM held h WHERE h.source IS NULL",
            {"run": run_id, "kept": json.dumps(kept)})]

    def run_has_relations(self, run_id: str) -> bool:
        """Whether a run states relations, those of the notes it kept included."""
        return self.db.execute(
            "SELECT 1 FROM run_relations WHERE run_id=:run UNION ALL SELECT 1 FROM run_outputs o "
            "JOIN run_relations m ON m.run_id=o.origin_run AND m.src=o.note_id WHERE o.run_id=:run "
            "UNION ALL SELECT 1 FROM run_outputs o JOIN run_relations m ON m.run_id=o.origin_run "
            "AND m.dst=o.note_id WHERE o.run_id=:run LIMIT 1", {"run": run_id}).fetchone() is not None

    def set_meta(self, key: str, value: Any) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, canonical(value)))
        self._commit()

    def get_meta(self, key: str) -> Any:
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else None

    def runs(self, outputs: bool = True) -> list[dict[str, Any]]:
        """Every run in the order it started, with the ids of its output. ``outputs=False`` leaves the ids
        out: a board with many kept notes has far more output rows than runs."""
        found: dict[str, list[str]] = {}
        for row in () if not outputs else self.db.execute("SELECT DISTINCT run_id, note_id FROM run_outputs ORDER BY run_id, note_id"):
            found.setdefault(row["run_id"], []).append(row["note_id"])
        out = []
        for row in self.db.execute("SELECT * FROM runs ORDER BY ord"):
            item = dict(row)
            item["frame"] = json.loads(item["frame"])
            if outputs:
                item["output_ids"] = found.get(item["id"], [])
            item["rejected"] = json.loads(item["rejected"])
            out.append(item)
        return out

    def _ids(self, sql: str) -> set[str]:
        cursor = self.db.cursor()
        cursor.row_factory = None  # a Row per id costs more than the query
        return {row[0] for row in cursor.execute(sql)}

    def current_run_ids(self) -> set[str]:
        """The run in the slot of every live thinker and frame. Their outputs are what a view shows."""
        return self._ids("SELECT run_id FROM live_current")

    def look_ahead(self, frames: Iterable[str], thinkers: Iterable[str]) -> None:
        """This connection reads the board as if these frames and thinkers were the recorded ones. The runner
        works that way during a round and records them when the round has ended, so every other reader sees
        the state of the last complete round until then (docs/adr/0316).

        SQLite looks up a name in ``temp`` before ``main``, so a temporary ``live_current`` of this connection
        stands in for the view of the board. Its lists are keyed tables, not JSON: an ``IN`` over them is built
        once per statement, also inside a correlated subquery."""
        db = self.db
        db.execute("CREATE TEMP TABLE IF NOT EXISTS ahead_frames (key TEXT PRIMARY KEY) WITHOUT ROWID")
        db.execute("CREATE TEMP TABLE IF NOT EXISTS ahead_thinkers (id TEXT PRIMARY KEY) WITHOUT ROWID")
        db.execute("DELETE FROM temp.ahead_frames")
        db.execute("DELETE FROM temp.ahead_thinkers")
        db.executemany("INSERT OR IGNORE INTO temp.ahead_frames (key) VALUES (?)", [(key,) for key in frames])
        db.executemany("INSERT OR IGNORE INTO temp.ahead_thinkers (id) VALUES (?)", [(id_,) for id_ in thinkers])
        db.execute("CREATE TEMP VIEW IF NOT EXISTS live_current AS SELECT thinker, frame_key, run_id, ord "
                   "FROM main.current WHERE frame_key IN (SELECT key FROM temp.ahead_frames) "
                   "AND thinker IN (SELECT id FROM temp.ahead_thinkers)")
        self._commit()

    def outdated(self) -> list[dict[str, Any]]:
        """The last attempt per thinker and frame that failed or was skipped while an earlier run is still
        shown: what the board shows from that thinker is older than its input."""
        return [dict(row) for row in self.db.execute(
            "SELECT r.thinker, r.frame_key, r.status, r.error FROM live_current c JOIN runs r "
            "ON r.thinker=c.thinker AND r.frame_key=c.frame_key WHERE r.status IN ('failed', 'skipped') "
            "AND r.ord > c.ord AND r.ord = (SELECT MAX(ord) FROM runs n WHERE n.thinker=r.thinker "
            "AND n.frame_key=r.frame_key) ORDER BY r.thinker, r.frame_key")]

    def current_note_ids(self) -> set[str]:
        # from the few slots to their outputs, not from every output to its slot
        return self._ids("SELECT o.note_id FROM live_current c CROSS JOIN run_outputs o ON o.run_id=c.run_id")

    def is_current(self, note_id: str) -> bool:
        """Whether a note is the output of a current run, without reading the notes of its kind."""
        return self.db.execute(f"SELECT {_CURRENT_NOTE.format('?')}", (note_id,)).fetchone()[0] == 1

    # ---- reading ----

    def has(self, note_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM notes WHERE id=?", (note_id,)).fetchone() is not None

    def get(self, note_id: str) -> Note | None:
        row = self.db.execute(f"SELECT {_NOTE_COLUMNS} FROM notes WHERE id=?", (note_id,)).fetchone()
        return _row_to_note(row) if row else None

    def get_many(self, ids: Iterable[str]) -> list[Note]:
        ids = list(ids)
        out: list[Note] = []
        for start in range(0, len(ids), 500):
            chunk = ids[start : start + 500]
            rows = self.db.execute(
                f"SELECT {_NOTE_COLUMNS} FROM notes WHERE id IN ({','.join('?' * len(chunk))})", chunk
            ).fetchall()
            out.extend(_row_to_note(r) for r in rows)
        out.sort(key=lambda n: n.id)
        return out

    def notes(
        self,
        kind: str | None = None,
        frames: Iterable[str] | None = None,
        subject: tuple[str, str] | None = None,
        current_only: bool = True,
        valid_from: str | None = None,
        valid_to: str | None = None,
    ) -> list[Note]:
        """Exact lookup by kind, frame, subject and time. Sorted by id, so the order is stable."""
        where, args = [], []
        if kind:
            where.append("kind=?")
            args.append(kind)
        if frames is not None:
            frames = list(frames)
            where.append(f"frame IN ({','.join('?' * len(frames))})")
            args.extend(frames)
        if subject:
            where.append("id IN (SELECT note_id FROM note_subjects WHERE type=? AND ref=?)")
            args.extend(subject)
        if valid_from:
            where.append("valid_from>=?")
            args.append(valid_from)
        if valid_to:
            where.append("valid_from<=?")
            args.append(valid_to)
        if current_only:
            where.append(_CURRENT_NOTE.format("notes.id"))
        sql = f"SELECT {_NOTE_COLUMNS} FROM notes"
        if where:
            sql += " WHERE " + " AND ".join(where)
        return [_row_to_note(r) for r in self.db.execute(sql + " ORDER BY id", args)]

    def note_ids(self, kind: str, frames: Iterable[str] | None = None) -> list[str]:
        """The ids of the current notes that ``notes(kind, frames)`` gives, without reading the notes."""
        frames = list(frames) if frames is not None else None
        sql = "SELECT id FROM notes WHERE kind=?"
        if frames is not None:
            sql += f" AND frame IN ({','.join('?' * len(frames))})"
        sql += f" AND {_CURRENT_NOTE.format('notes.id')} ORDER BY id"
        return [row["id"] for row in self.db.execute(sql, [kind, *(frames or [])])]

    def attachment(self, note: Note) -> Any:
        if not note.attachment_hash:
            return None
        if note.attachment_hash not in self._attachment_cache:
            if len(self._attachment_cache) > 12:
                self._attachment_cache.clear()
            with gzip.open(self.attachment_dir / f"{note.attachment_hash}.json.gz", "rt", encoding="utf-8") as fh:
                self._attachment_cache[note.attachment_hash] = json.load(fh)
        return self._attachment_cache[note.attachment_hash]

    def outgoing(self, note_id: str, type_: str | None = None, current_only: bool = True,
                 run_id: str | None = None, models: str | None = None) -> list[Relation]:
        """Relations that start at a note. By default those of a current run.

        run_id: the relations of exactly that run, for the trace of a replaced note.
        models: only relations of a run with this model identity.
        """
        return self._rels("m.src=?", [note_id], type_, current_only, run_id, models)

    def incoming(self, note_id: str, type_: str | None = None, current_only: bool = True,
                 run_id: str | None = None, models: str | None = None) -> list[Relation]:
        return self._rels("m.dst=?", [note_id], type_, current_only, run_id, models)

    def relations(self, current_only: bool = True) -> list[Relation]:
        return self._rels("", [], None, current_only, None, None)

    def outgoing_of_revision(self, note: Note) -> list[Relation]:
        """The relations of a replaced note: those of its own run, and those other thinkers stated
        from it (for example the evidence a later thinker attached to a finding)."""
        return self._select("m.src=?", [note.id], "({x}=? OR EXISTS (SELECT 1 FROM runs r WHERE r.id={x} AND r.thinker<>?))",
                            [note.run_id, note.thinker])

    def _rels(self, where: str, args: list[Any], type_: str | None, current_only: bool,
              run_id: str | None, models: str | None) -> list[Relation]:
        if type_:
            where, args = " AND ".join(c for c in (where, "m.type=?") if c), [*args, type_]
        member, member_args = [], []
        if run_id:
            member.append("{x}=?")
            member_args.append(run_id)
        elif current_only:
            member.append("EXISTS (SELECT 1 FROM live_current c WHERE c.run_id={x})")
        if models:
            member.append("EXISTS (SELECT 1 FROM runs r WHERE r.id={x} AND r.models=?)")
            member_args.append(models)
        return self._select(where, args, " AND ".join(member), member_args)

    def _select(self, where: str, args: list[Any], member: str, member_args: list[Any]) -> list[Relation]:
        """The relations that match ``where`` and belong to a run that matches ``member`` (a condition on the
        run id ``{x}``). A relation belongs to the run that stated it, and to every run that keeps a note at one
        of its ends with that run as the origin. When two runs state the same relation with another confidence,
        the later statement wins."""
        clauses = [where] if where else []
        if member:
            carried = ("EXISTS (SELECT 1 FROM run_outputs o WHERE o.note_id IN (m.src, m.dst) "
                       f"AND o.origin_run=m.run_id AND {member.format(x='o.run_id')})")
            clauses.append(f"({member.format(x='m.run_id')} OR {carried})")
            args = [*args, *member_args, *member_args]
        sql = ("SELECT m.src, m.dst, m.type, m.selector, m.confidence FROM run_relations m"
               + (" WHERE " + " AND ".join(clauses) if clauses else "") + " ORDER BY m.rowid")
        found = {(row["src"], row["dst"], row["type"], row["selector"]): self._rel(row)
                 for row in self.db.execute(sql, args)}
        return [found[key] for key in sorted(found)]

    @staticmethod
    def _rel(row: sqlite3.Row) -> Relation:
        return Relation(row["src"], row["dst"], row["type"], row["selector"], row["confidence"])

    def search(self, text: str, limit: int = 20, kinds: Iterable[str] | None = None) -> list[Note]:
        """Full-text search over the summaries (SQLite FTS5), best match first."""
        terms = [t for t in "".join(c if c.isalnum() else " " for c in text).split() if len(t) > 1]
        if not terms:
            return []
        query = " OR ".join(f'"{t}"' for t in terms)
        # The index holds the kind of each note, so SQLite ranks only the notes of the wanted kinds; the ranks do
        # not change, bm25 counts over the whole index.
        kinds = sorted(set(kinds)) if kinds else []
        by_kind = f" AND kind IN ({','.join('?' * len(kinds))})" if kinds else ""
        # The ids are ranked first and checked for being current after that, until there are enough. "LIMIT -1"
        # keeps SQLite from moving the check before the sort, where it would run for every match.
        ids = [row["id"] for row in self.db.execute(
            f"SELECT s.id FROM (SELECT id FROM notes_fts WHERE notes_fts MATCH ?{by_kind} "
            f"ORDER BY bm25(notes_fts), id LIMIT -1) s WHERE {_CURRENT_NOTE.format('s.id')} LIMIT ?",
            (query, *kinds, limit),
        )]
        found = {note.id: note for note in self.get_many(ids)}
        return [found[i] for i in ids if i in found]

    def counts_by_kind(self, current_only: bool = True) -> dict[str, int]:
        if current_only:
            sql = ("SELECT n.kind, COUNT(DISTINCT n.id) AS n FROM live_current c CROSS JOIN run_outputs o "
                   "ON o.run_id=c.run_id JOIN notes n ON n.id=o.note_id GROUP BY n.kind ORDER BY n.kind")
        else:
            sql = "SELECT kind, COUNT(*) AS n FROM notes GROUP BY kind ORDER BY kind"
        return {row["kind"]: row["n"] for row in self.db.execute(sql)}
