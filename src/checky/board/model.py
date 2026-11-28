"""The note envelope and the relation between notes.

One envelope carries every kind of content. The payload differs per kind and is
checked against the schema of the kind (see ``checky.kinds``).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

TIME_MODELS = ("event", "state", "decision")
STATUSES = ("proposed", "active", "stale", "superseded", "rejected")
RELATION_TYPES = (
    "derived_from",
    "evidence",
    "supersedes",
    "patches",
    "violates",
    "relates_to",
    "answers",
)
# valid_from for notes that hold "always" (hand-written rules, personas, the module map)
ALWAYS = "1970-01-01T00:00:00Z"


def canonical(obj: Any) -> str:
    """Stable JSON text: sorted keys, no whitespace. Basis of every content hash."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def content_hash(obj: Any, length: int = 16) -> str:
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()[:length]


def subject(type_: str, ref: str) -> dict[str, str]:
    return {"type": type_, "ref": ref}


@dataclass
class Note:
    """One entry on the board.

    Thinkers fill ``kind``, ``summary``, ``subject``, ``payload``, ``valid_from`` and the
    optional fields. The write gate fills the rest (id, level, time model, run, frame).
    """

    kind: str
    summary: str
    subject: list[dict[str, str]]
    payload: dict[str, Any]
    valid_from: str
    valid_to: str | None = None
    confidence: float | None = None
    locator: dict[str, Any] | None = None  # only on E0: commit, path, start, end, url
    finding_key: str | None = None  # findings only: detector plus subject
    status: str = "active"
    attachment: Any = None  # large structure, stored as a file next to the board
    # filled by the runner and the write gate
    id: str = ""
    level: int = -1
    time_model: str = ""
    schema_version: int = 1
    recorded_at: str = ""
    frame: str = ""
    run_id: str = ""
    thinker: str = ""
    attachment_hash: str | None = None

    def compute_id(self) -> str:
        """Content hash of everything a reader sees: kind, summary, status, confidence, subject, time,
        payload, locator and frame. Same input, same id; any visible change is a new note.

        The frame is part of the id, so the same statement about two snapshots is two notes.
        """
        if self.attachment is not None and self.attachment_hash is None:
            self.attachment_hash = content_hash(self.attachment, 32)
        self.id = "n_" + content_hash(
            {
                "kind": self.kind,
                "summary": self.summary,
                "status": self.status,
                "confidence": self.confidence,
                "subject": self.subject,
                "valid_from": self.valid_from,
                "valid_to": self.valid_to,
                "payload": self.payload,
                "locator": self.locator,
                "finding_key": self.finding_key,
                "attachment": self.attachment_hash,
                "frame": self.frame,
            }
        )
        return self.id

    def to_json(self) -> dict[str, Any]:
        """The exported form. The attachment itself is not part of it."""
        return {
            "id": self.id,
            "kind": self.kind,
            "schema_version": self.schema_version,
            "level": self.level,
            "summary": self.summary,
            "subject": self.subject,
            "time_model": self.time_model,
            "valid_from": self.valid_from,
            "valid_to": self.valid_to,
            "recorded_at": self.recorded_at,
            "status": self.status,
            "confidence": self.confidence,
            "payload": self.payload,
            "locator": self.locator,
            "frame": self.frame,
            "finding_key": self.finding_key,
            "thinker": self.thinker,
            "has_attachment": self.attachment_hash is not None,
        }


@dataclass(frozen=True)
class Relation:
    src: str
    dst: str
    type: str
    selector: str = ""  # points into a large note, for example an edge "a->b" of a graph
    confidence: float | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "from": self.src,
            "to": self.dst,
            "type": self.type,
            "selector": self.selector,
            "confidence": self.confidence,
        }


@dataclass
class Rejection:
    """A note or relation the write gate refused, kept in the run record."""

    what: str
    reason: str
    kind: str = ""
    summary: str = ""

    def to_json(self) -> dict[str, str]:
        return {"what": self.what, "reason": self.reason, "kind": self.kind, "summary": self.summary}


@dataclass
class Frame:
    """What a run is about: the whole repo, one snapshot, or a pair of snapshots."""

    type: str  # repo | snapshot | pair
    key: str  # "repo" | "snap:<sha12>" | "pair:<sha12>..<sha12>"
    label: str  # "repo" | "t0" | "head" | "t0..head"
    commit: str | None = None  # snapshot: the commit. pair: the later commit
    date: str | None = None  # commit date (ISO, UTC) of ``commit``
    commit_from: str | None = None  # pair only: the earlier commit
    date_from: str | None = None
    label_from: str | None = None
    label_to: str | None = None
    key_frame: bool = True  # False: a light frame, only for metrics and drift over time
    relative: bool = False  # snapshot only: counted back from the head commit, so it moves with the head
    extra: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "key": self.key,
            "label": self.label,
            "commit": self.commit,
            "date": self.date,
            "commit_from": self.commit_from,
            "date_from": self.date_from,
            "label_from": self.label_from,
            "label_to": self.label_to,
            "key_frame": self.key_frame,
            "relative": self.relative,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Frame:
        """A frame as a run recorded it. The export reads frames from the board, not from the clone."""
        return cls(type=data["type"], key=data["key"], label=data.get("label") or data["key"],
                   commit=data.get("commit"), date=data.get("date"), commit_from=data.get("commit_from"),
                   date_from=data.get("date_from"), label_from=data.get("label_from"),
                   label_to=data.get("label_to"), key_frame=data.get("key_frame", True),
                   relative=data.get("relative", False))
