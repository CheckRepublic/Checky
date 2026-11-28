"""The write gate. Nothing reaches the board without passing it.

It checks the schema of every note, the targets of every relation and, for output of a
model, every piece of evidence. A refused note is recorded in the run, not written.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from checky import kinds
from checky.board.model import RELATION_TYPES, STATUSES, Note, Rejection, Relation
from checky.board.store import Board

MODEL_TYPES = ("llm", "decision_model")
_PR = re.compile(r"(?<![\w/])#(\d{1,6})\b")
_SHA = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b")
_TICK = re.compile(r"`([^`\n]*)`")  # every pair of back-ticks, so a short name cannot shift the pairing


def note_text(note: Note) -> str:
    """All text of a note, flattened. Evidence checks search in this."""
    parts: list[str] = [note.id, note.summary]

    def walk(value: Any, key: str = "") -> None:
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, bool) or value is None:
            return
        elif isinstance(value, int | float):
            parts.append(f"{key}:{value}" if key else str(value))
        elif isinstance(value, dict):
            for k, v in value.items():
                walk(v, k)
        elif isinstance(value, list):
            for v in value:
                walk(v, key)

    walk(note.payload)
    walk(note.subject)
    walk(note.locator)
    return "\n".join(parts)


def check_model_text(texts: list[str], haystack: str) -> str | None:
    """Every PR number, commit and back-ticked name in a model's text must occur in its evidence pack."""
    for text in texts:
        for number in _PR.findall(text):
            if not re.search(rf"(?:#|numbers?:|pr:){number}(?!\d)", haystack):
                return f"cites pull request #{number}, which is not in the evidence pack"
        for sha in _SHA.findall(text):
            if sha not in haystack:
                return f"cites commit {sha}, which is not in the evidence pack"
        for name in _TICK.findall(text):
            if len(name) >= 2 and name not in haystack:
                return f"names `{name}`, which is not in the evidence pack"
    return None


@dataclass
class GateResult:
    accepted: list[Note] = field(default_factory=list)
    rejected: list[Rejection] = field(default_factory=list)
    relations: int = 0


class WriteGate:
    def __init__(self, board: Board):
        self.board = board

    def submit(
        self,
        *,
        run_id: str,
        thinker_id: str,
        thinker_type: str,
        thinker_level: int,
        frame_key: str,
        recorded_at: str,
        notes: list[Note],
        relations: list[Relation],
        packs: dict[str, list[str]] | None = None,
    ) -> GateResult:
        result = GateResult()
        packs = packs or {}
        batch: dict[str, Note] = {}
        for note in notes:
            note.frame = frame_key
            reason = self.check_note(note, thinker_type, thinker_level)
            if reason is None:
                reason = self._check_references(note, batch)
            if reason is None and thinker_type in MODEL_TYPES:
                reason = self._check_model_note(note, packs.get(note.id), batch)
            if reason:
                result.rejected.append(Rejection("note", reason, note.kind, note.summary[:200]))
                continue
            note.run_id, note.thinker, note.frame, note.recorded_at = run_id, thinker_id, frame_key, recorded_at
            batch[note.id] = note

        good_relations: list[Relation] = []
        for rel in relations:
            reason = self._check_relation(rel, batch)
            if reason is None and thinker_type in MODEL_TYPES and rel.type == "evidence":
                pack = packs.get(rel.src)
                if pack is None:
                    reason = "a model states evidence without an evidence pack"
                elif rel.dst not in pack:
                    reason = "evidence points to a note outside the evidence pack"
            if reason:
                result.rejected.append(Rejection("relation", reason, rel.type, f"{rel.src} -> {rel.dst}"))
                continue
            good_relations.append(rel)

        # From E1 on a note must say what it was derived from. A source that was refused in this
        # batch does not count, so repeat until nothing changes.
        while True:
            good_relations = [
                rel
                for rel in good_relations
                if (rel.src in batch or self.board.has(rel.src)) and (rel.dst in batch or self.board.has(rel.dst))
            ]
            derived = {rel.src for rel in good_relations if rel.type == "derived_from"}
            orphans = {i: "no derived_from relation" for i in batch if batch[i].level >= 1 and i not in derived}
            for note_id, note in batch.items():  # the note this one is about may have been refused in this batch
                if note_id not in orphans:
                    reason = self._check_references(note, batch)
                    if reason:
                        orphans[note_id] = reason
            if not orphans:
                break
            for note_id, reason in orphans.items():
                note = batch.pop(note_id)
                result.rejected.append(Rejection("note", reason, note.kind, note.summary[:200]))

        for note in batch.values():
            if note.attachment is not None:
                self.board.put_attachment(note.attachment_hash, note.attachment)
                note.attachment = None
            self.board.insert_note(note)
            result.accepted.append(note)
        for rel in good_relations:
            self.board.insert_relation(rel, run_id)
        result.relations = len(good_relations)
        self.board.commit()
        return result

    def check_note(self, note: Note, thinker_type: str, thinker_level: int) -> str | None:
        spec = kinds.get(note.kind)
        if spec is None:
            return f"unknown kind {note.kind}"
        level = note.level if note.level >= 0 else (thinker_level if thinker_level in spec.levels else spec.levels[0])
        if level not in spec.levels:
            return f"level E{level} is not allowed for kind {note.kind}"
        note.level, note.time_model, note.schema_version = level, spec.time_model, spec.version
        if not note.summary or not note.summary.strip():
            return "summary is empty"
        note.summary = " ".join(note.summary.split())
        if not note.subject or any(set(s) != {"type", "ref"} or not s["type"] or not s["ref"] for s in note.subject):
            return "subject must be a non-empty list of {type, ref}"
        if note.status not in STATUSES:
            return f"unknown status {note.status}"
        if not note.valid_from:
            return "valid_from is missing"
        if note.locator is not None and level != 0:
            return "only E0 notes may carry a locator"
        if spec.needs_locator and not note.locator:
            return f"kind {note.kind} needs a locator"
        if note.kind in ("finding.candidate",) and not note.finding_key:
            return "a finding needs a finding_key"
        try:
            validated = spec.payload.model_validate(note.payload)
        except ValidationError as err:
            first = err.errors()[0]
            return f"payload does not match the schema: {'.'.join(str(p) for p in first['loc'])}: {first['msg']}"
        note.payload = validated.model_dump(mode="json")
        note.compute_id()
        return None

    def _check_references(self, note: Note, batch: dict[str, Note]) -> str | None:
        """The note a finding rank, a judgment or a verdict is about must be on the board."""
        spec = kinds.get(note.kind)
        for name in spec.reference_fields:
            target = note.payload.get(name)
            if not target or (target not in batch and not self.board.has(target)):
                return f"{name} {target!r} is not a note on the board"
        return None

    def _check_model_note(self, note: Note, pack: list[str] | None, batch: dict[str, Note]) -> str | None:
        spec = kinds.get(note.kind)
        texts = [str(note.payload.get(f, "")) for f in spec.text_fields]
        cited: list[tuple[str, str | None]] = []  # note id, quote
        for name in spec.citation_fields:
            value = note.payload.get(name)
            for item in value if isinstance(value, list) else [value] if value else []:
                if isinstance(item, dict):
                    cited.append((str(item.get("note")), item.get("quote")))
                else:
                    cited.append((str(item), None))
        if not texts and not cited:
            return None
        if pack is None:
            return "model output without an evidence pack"
        pack_notes = {n.id: n for n in self.board.get_many(pack)}
        pack_notes.update({i: batch[i] for i in pack if i in batch})
        for note_id, quote in cited:
            target = pack_notes.get(note_id)
            if target is None:
                return f"cited note {note_id} is not in the evidence pack"
            if quote and quote not in note_text(target):
                return f"quote is not in note {target.id} word for word"
        haystack = "\n".join(note_text(n) for n in pack_notes.values())
        return check_model_text(texts, haystack)

    def _check_relation(self, rel: Relation, batch: dict[str, Note]) -> str | None:
        if rel.type not in RELATION_TYPES:
            return f"unknown relation type {rel.type}"
        for end in (rel.src, rel.dst):
            if end not in batch and not self.board.has(end):
                return f"note {end} is not on the board"
        return None
