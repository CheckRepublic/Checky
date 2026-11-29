"""The blackboard: one SQLite file per repo with the tables notes, relations and runs.

Append only. A correction is a new note with a ``supersedes`` relation. Large
structures live as gzip files next to the database, named by their content hash.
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
CREATE TABLE IF NOT EXISTS relations (
    src TEXT NOT NULL,
    dst TEXT NOT NULL,
    type TEXT NOT NULL,
    selector TEXT NOT NULL DEFAULT '',
    confidence REAL,
    run_id TEXT NOT NULL,
    PRIMARY KEY (src, dst, type, selector)
);
CREATE INDEX IF NOT EXISTS relations_dst ON relations(dst, type);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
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
    seq INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    model TEXT,
    models TEXT,
    output_ids TEXT NOT NULL DEFAULT '[]',
    rejected TEXT NOT NULL DEFAULT '[]',
    error TEXT
);
CREATE INDEX IF NOT EXISTS runs_thinker ON runs(thinker, frame_key, status);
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
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(id UNINDEXED, kind UNINDEXED, summary);
"""

SCHEMA_VERSION = 4  # raise it when the layout or the meaning of ids changes

# A run whose output is shown. "partial" is a run of a model thinker that stopped early or had refused
# items: its output is current like that of a "done" run, but its input set does not count as processed.
_SHOWN = "status IN ('done', 'partial')"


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
        # What is current is computed from the runs and cached. The cache is dropped by itself when the board
        # changes: ``_seen`` is the state of the board the cache was computed from (docs/adr/0316).
        self._current_ids: set[str] | None = None
        self._current_runs: set[str] | None = None
        self._seen: tuple[Any, ...] | None = None
        self._ahead: tuple[frozenset[str], frozenset[str]] | None = None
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
                self._seen = None  # a rollback takes changes back, and no counter says so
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
        # The relation itself is stored once. Which runs stated it is stored per run, so the relations of
        # a run stay complete when another run states some of them too, and come back whole when the run
        # is selected again.
        self.db.execute(
            "INSERT INTO relations (src, dst, type, selector, confidence, run_id) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(src, dst, type, selector) DO UPDATE SET confidence=excluded.confidence",
            (rel.src, rel.dst, rel.type, rel.selector, rel.confidence, run_id),
        )
        self.db.execute(
            "INSERT OR REPLACE INTO run_relations (run_id, src, dst, type, selector, confidence) VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, rel.src, rel.dst, rel.type, rel.selector, rel.confidence),
        )

    def put_attachment(self, content_hash: str, obj: Any) -> None:
        self.attachment_dir.mkdir(parents=True, exist_ok=True)
        target = self.attachment_dir / f"{content_hash}.json.gz"
        if not target.exists():
            partial = target.with_suffix(".partial")
            # Level 6, not the 9 that gzip.open defaults to: on the 800 MB of attachments of a Kafka board, 9 took
            # 19 s and 6 took 7 s for files 5 % larger.
            with gzip.open(partial, "wt", encoding="utf-8", compresslevel=6) as fh:
                fh.write(canonical(obj))
            partial.replace(target)  # only a complete file gets the final name

    def commit(self) -> None:
        self._commit()

    # ---- runs ----

    def find_done_run(self, thinker: str, version: str, frame_key: str, input_hash: str) -> str | None:
        """The run that processed this input set completely. A "partial" run does not match, so the
        thinker runs again and asks for what is missing."""
        row = self.db.execute(
            "SELECT id FROM runs WHERE thinker=? AND version=? AND frame_key=? AND input_hash=? AND status='done'",
            (thinker, version, frame_key, input_hash),
        ).fetchone()
        return row["id"] if row else None

    def start_run(self, run: dict[str, Any]) -> None:
        """Record a run as running and commit it, so no write stays open while the thinker works."""
        with self.transaction():
            self._start_run(run)

    def _start_run(self, run: dict[str, Any]) -> None:
        seq = self.db.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS s FROM runs").fetchone()["s"]
        # A retry of a failed, skipped or partial run starts clean. The earlier attempt stays as its own
        # row, because its tokens and cost were spent. A partial attempt wrote notes and relations: they
        # move along with its row, so its output stays current and can be kept while the retry runs.
        earlier = self.db.execute("SELECT seq FROM runs WHERE id=?", (run["id"],)).fetchone()
        if earlier:
            attempt = f"{run['id']}~{earlier['seq']}"
            for table, column in (("run_relations", "run_id"), ("notes", "run_id"), ("runs", "id")):
                self.db.execute(f"UPDATE {table} SET {column}=? WHERE {column}=?", (attempt, run["id"]))
        self.db.execute(
            "INSERT OR REPLACE INTO runs (id, thinker, version, type, frame, frame_key, input_hash, input_count, "
            "status, started_at, seq, models) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'running', ?, ?, ?)",
            (
                run["id"],
                run["thinker"],
                run["version"],
                run["type"],
                canonical(run["frame"]),
                run["frame_key"],
                run["input_hash"],
                run["input_count"],
                run["started_at"],
                seq,
                run.get("models"),  # model thinkers: the identity of the gateway the run worked with
            ),
        )

    def finish_run(self, run_id: str, **fields: Any) -> None:
        for key in ("output_ids", "rejected"):
            if key in fields and not isinstance(fields[key], str):
                fields[key] = canonical(fields[key])
        sets = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE runs SET {sets} WHERE id=?", (*fields.values(), run_id))
        self._commit()

    def select_run(self, run_id: str) -> None:
        """Make an earlier completed run the current one of its thinker and frame again."""
        with self.transaction():
            seq = self.db.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS s FROM runs").fetchone()["s"]
            self.db.execute("UPDATE runs SET seq=? WHERE id=?", (seq, run_id))

    def current_run(self, thinker: str, frame_key: str) -> dict[str, Any] | None:
        row = self.db.execute(
            f"SELECT id, output_ids FROM runs WHERE thinker=? AND frame_key=? AND {_SHOWN} ORDER BY seq DESC LIMIT 1",
            (thinker, frame_key),
        ).fetchone()
        return {"id": row["id"], "output_ids": json.loads(row["output_ids"])} if row else None

    def analysis_completed(self, thinker: str, frame_key: str) -> bool:
        """An observed successful run, including one that emitted zero notes."""
        row = self.db.execute(
            "SELECT id, status, error, rejected FROM runs WHERE thinker=? AND frame_key=? "
            "ORDER BY seq DESC LIMIT 1",
            (thinker, frame_key),
        ).fetchone()
        return (row is not None and row["status"] == "done" and row["error"] is None
                and not json.loads(row["rejected"]) and row["id"] in self.current_run_ids())

    def carry_relations(self, note_ids: list[str], thinker: str, frame_key: str, to_run: str) -> None:
        """Kept notes take the relations along that an earlier run of the thinker stated to or from them.

        The source is the last completed run of the thinker and frame that held the note. That is the
        run before this one, or an older one when the thinker found the note in the history.
        """
        left = set(note_ids)
        rows = self.db.execute(
            f"SELECT id, output_ids FROM runs WHERE thinker=? AND frame_key=? AND {_SHOWN} AND id<>? "
            "ORDER BY seq DESC", (thinker, frame_key, to_run)).fetchall()
        for row in rows:
            held = sorted(left.intersection(json.loads(row["output_ids"])))
            for start in range(0, len(held), 400):
                chunk = held[start : start + 400]
                marks = ",".join("?" * len(chunk))
                self.db.execute(
                    "INSERT OR IGNORE INTO run_relations (run_id, src, dst, type, selector, confidence) "
                    f"SELECT ?, src, dst, type, selector, confidence FROM run_relations WHERE run_id=? "
                    f"AND (src IN ({marks}) OR dst IN ({marks}))",
                    (to_run, row["id"], *chunk, *chunk),
                )
            left.difference_update(held)
            if not left:
                break
        self._commit()

    def run_has_relations(self, run_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM run_relations WHERE run_id=? LIMIT 1", (run_id,)).fetchone() is not None

    def set_meta(self, key: str, value: Any) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, canonical(value)))
        self._commit()

    def get_meta(self, key: str) -> Any:
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else None

    def runs(self) -> list[dict[str, Any]]:
        rows = self.db.execute("SELECT * FROM runs ORDER BY seq").fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["frame"] = json.loads(item["frame"])
            item["output_ids"] = json.loads(item["output_ids"])
            item["rejected"] = json.loads(item["rejected"])
            out.append(item)
        return out

    def current_run_ids(self) -> set[str]:
        """The last completed or partial run per thinker and frame. Their outputs are what a view shows."""
        self._drop_stale()
        if self._current_runs is None:
            self._current_runs = self._query_current_runs()
        return self._current_runs

    def _drop_stale(self) -> None:
        """Forget what was computed from another state of the board. ``data_version`` moves when another
        connection commits, ``total_changes`` with every row this connection writes."""
        seen = (self.db.execute("PRAGMA data_version").fetchone()[0], self.db.total_changes, self._ahead)
        if seen != self._seen:
            self._seen, self._current_ids, self._current_runs = seen, None, None

    def look_ahead(self, frames: Iterable[str], thinkers: Iterable[str]) -> None:
        """This connection reads the board as if these frames and thinkers were the recorded ones. The runner
        works that way during a round and records them when the round has ended, so every other reader sees
        the state of the last complete round until then (docs/adr/0316)."""
        self._ahead = (frozenset(frames), frozenset(thinkers))

    def _query_current_runs(self) -> set[str]:
        """Only frames and thinkers of the last analysis count. The run of an old head, of a snapshot
        that is no longer configured, or of a thinker that is gone stays on the board as history."""
        if self._ahead:
            live_frames, live_thinkers = self._ahead
        else:
            frames, thinkers = self.get_meta("frames"), self.get_meta("thinkers")
            live_frames = {f["key"] for f in frames} if frames else None
            live_thinkers = set(thinkers) if thinkers else None
        rows = self.db.execute(
            f"SELECT id, thinker, frame_key FROM runs r WHERE {_SHOWN} AND seq = (SELECT MAX(seq) FROM runs r2 "
            f"WHERE r2.thinker=r.thinker AND r2.frame_key=r.frame_key AND r2.{_SHOWN})"
        ).fetchall()
        return {
            row["id"] for row in rows
            if (live_frames is None or row["frame_key"] in live_frames)
            and (live_thinkers is None or row["thinker"] in live_thinkers)
        }

    def outdated(self) -> list[dict[str, Any]]:
        """The last attempt per thinker and frame that failed or was skipped while an earlier run is still
        shown: what the board shows from that thinker is older than its input."""
        current = self.current_run_ids()
        shown = {(row["thinker"], row["frame_key"])
                 for row in self.db.execute("SELECT id, thinker, frame_key FROM runs") if row["id"] in current}
        rows = self.db.execute(
            "SELECT thinker, frame_key, status, error FROM runs r WHERE status IN ('failed', 'skipped') "
            "AND seq = (SELECT MAX(seq) FROM runs r2 WHERE r2.thinker=r.thinker AND r2.frame_key=r.frame_key) "
            "ORDER BY thinker, frame_key").fetchall()
        return [dict(row) for row in rows if (row["thinker"], row["frame_key"]) in shown]

    def current_note_ids(self) -> set[str]:
        current = self.current_run_ids()  # drops a stale cache first
        if self._current_ids is None:
            ids: set[str] = set()
            for row in self.db.execute(f"SELECT id, output_ids FROM runs WHERE {_SHOWN}"):
                if row["id"] in current:
                    ids.update(json.loads(row["output_ids"]))
            self._current_ids = ids
        return self._current_ids

    def is_current(self, note_id: str) -> bool:
        """Whether a note is the output of a current run, without reading the notes of its kind."""
        return note_id in self.current_note_ids()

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
        sql = f"SELECT {_NOTE_COLUMNS} FROM notes"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY id"
        rows = self.db.execute(sql, args)
        if current_only:
            current = self.current_note_ids()
            return [_row_to_note(r) for r in rows if r["id"] in current]
        return [_row_to_note(r) for r in rows]

    def note_ids(self, kind: str, frames: Iterable[str] | None = None) -> list[str]:
        """The ids of the current notes that ``notes(kind, frames)`` gives, without reading the notes."""
        frames = list(frames) if frames is not None else None
        sql = "SELECT id FROM notes WHERE kind=?"
        if frames is not None:
            sql += f" AND frame IN ({','.join('?' * len(frames))})"
        current = self.current_note_ids()
        return [row["id"] for row in self.db.execute(sql + " ORDER BY id", [kind, *(frames or [])])
                if row["id"] in current]

    def note_keys(self, kind: str, frames: Iterable[str] | None = None, *, payload_key: str | None = None,
                  subject_type: str | None = None) -> list[tuple[str, str, Any]]:
        """(id, valid_from, key) of the current notes that ``note_ids(kind, frames)`` gives, sorted by id, without
        decoding them in Python. The key is the payload field ``payload_key``, or the ref of the subject of type
        ``subject_type``: then a note has one row per such subject, and one with None when it has none."""
        frames = list(frames) if frames is not None else None
        if subject_type is not None:
            sql = ("SELECT n.id, n.valid_from, s.ref AS key FROM notes n LEFT JOIN note_subjects s "
                   "ON s.note_id = n.id AND s.type = ? WHERE n.kind = ?")
            args: list[Any] = [subject_type, kind]
        else:
            sql = "SELECT n.id, n.valid_from, json_extract(n.payload, ?) AS key FROM notes n WHERE n.kind = ?"
            args = [f"$.{payload_key}", kind]
        if frames is not None:
            sql += f" AND n.frame IN ({','.join('?' * len(frames))})"
            args.extend(frames)
        current = self.current_note_ids()
        return [(row["id"], row["valid_from"], row["key"]) for row in self.db.execute(sql + " ORDER BY n.id", args)
                if row["id"] in current]

    def attachment(self, note: Note) -> Any:
        if not note.attachment_hash:
            return None
        if note.attachment_hash not in self._attachment_cache:
            if len(self._attachment_cache) > 12:
                self._attachment_cache.clear()
            with gzip.open(self.attachment_dir / f"{note.attachment_hash}.json.gz", "rt", encoding="utf-8") as fh:
                self._attachment_cache[note.attachment_hash] = json.load(fh)
        return self._attachment_cache[note.attachment_hash]

    _REL_SQL = (
        # the confidence is the one the stating run gave, not the one of the last writer
        "SELECT r.src, r.dst, r.type, r.selector, m.confidence, m.run_id AS member FROM relations r "
        "JOIN run_relations m ON m.src=r.src AND m.dst=r.dst AND m.type=r.type AND m.selector=r.selector"
    )

    def outgoing(self, note_id: str, type_: str | None = None, current_only: bool = True,
                 run_id: str | None = None, models: str | None = None) -> list[Relation]:
        """Relations that start at a note. By default those a current run stated.

        run_id: the relations of exactly that run, for the trace of a replaced note.
        models: only relations that a run with this model identity stated.
        """
        return self._rels("r.src=?", [note_id], type_, current_only, run_id, models)

    def incoming(self, note_id: str, type_: str | None = None, current_only: bool = True,
                 run_id: str | None = None, models: str | None = None) -> list[Relation]:
        return self._rels("r.dst=?", [note_id], type_, current_only, run_id, models)

    def relations(self, current_only: bool = True) -> list[Relation]:
        return self._rels("", [], None, current_only, None, None)

    def outgoing_of_revision(self, note: Note) -> list[Relation]:
        """The relations of a replaced note: those its own run stated, and those other thinkers stated
        from it (for example the evidence a later thinker attached to a finding)."""
        rows = self.db.execute(
            self._REL_SQL + " JOIN runs ON runs.id=m.run_id WHERE r.src=? AND (m.run_id=? OR runs.thinker<>?)",
            (note.id, note.run_id, note.thinker),
        )
        found = {(r["src"], r["dst"], r["type"], r["selector"]): self._rel(r) for r in rows}
        return [found[key] for key in sorted(found)]

    def _rels(self, where: str, args: list[Any], type_: str | None, current_only: bool,
              run_id: str | None, models: str | None) -> list[Relation]:
        clauses = [c for c in (where, "r.type=?" if type_ else "", "m.run_id=?" if run_id else "",
                               "m.run_id IN (SELECT id FROM runs WHERE models=?)" if models else "") if c]
        args = args + ([type_] if type_ else []) + ([run_id] if run_id else []) + ([models] if models else [])
        current = self.current_run_ids() if current_only and not run_id else None
        if current is None and not run_id and not models:
            # Every relation, whichever run stated it. A run that keeps a note states its relations again, so the
            # rows per run grow with every run: an answer kept by the runs of 150 later questions has 150 rows
            # per relation. The relations table holds each one once, with the confidence its last statement gave.
            sql = "SELECT src, dst, type, selector, confidence FROM relations r"
            rows = self.db.execute(sql + (" WHERE " + " AND ".join(clauses) if clauses else ""), args)
            return sorted((self._rel(row) for row in rows), key=lambda rel: (rel.src, rel.dst, rel.type, rel.selector))
        sql = self._REL_SQL + (" WHERE " + " AND ".join(clauses) if clauses else "")
        found: dict[tuple[str, str, str, str], Relation] = {}
        for row in self.db.execute(sql, args):
            if current is None or row["member"] in current:
                found[(row["src"], row["dst"], row["type"], row["selector"])] = self._rel(row)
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
        # No SQL limit: the filters for kind and current notes apply first, the loop stops when it has enough.
        # The index holds the kind of each note, so SQLite ranks only the notes of the wanted kinds; the ranks do
        # not change, bm25 counts over the whole index.
        kinds = sorted(set(kinds)) if kinds else []
        by_kind = f" AND kind IN ({','.join('?' * len(kinds))})" if kinds else ""
        rows = self.db.execute(
            f"SELECT id FROM notes_fts WHERE notes_fts MATCH ?{by_kind} ORDER BY bm25(notes_fts), id", (query, *kinds)
        )
        current = self.current_note_ids()
        out = []
        for row in rows:
            if row["id"] not in current:
                continue
            note = self.get(row["id"])
            if note:
                out.append(note)
            if len(out) >= limit:
                break
        return out

    def counts_by_kind(self, current_only: bool = True) -> dict[str, int]:
        current = self.current_note_ids() if current_only else None
        counts: dict[str, int] = {}
        for row in self.db.execute("SELECT id, kind FROM notes"):
            if current is None or row["id"] in current:
                counts[row["kind"]] = counts.get(row["kind"], 0) + 1
        return dict(sorted(counts.items()))
