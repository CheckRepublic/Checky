"""Shared helpers of the thinkers that call a model. This module holds no thinker.

Three things every model thinker needs: the snapshots it may spend money on, a way to
recognise work it already did, and a way to cut a note down before it goes into a prompt.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from checky.board.model import Note, content_hash
from checky.llm.gateway import ModelResult
from checky.runner.manifest import RunContext

SPAN_MAX_LINES = 60  # a code span is cut to this many lines before a model sees it
LIST_MAX_ITEMS = 20
TEXT_MAX_CHARS = 2000


def in_model_snapshots(ctx: RunContext) -> bool:
    """Model thinkers work only on the snapshots named in the limit ``model_snapshots``."""
    return ctx.frame.label in ctx.repo.limit("model_snapshots", ["head"])


def top_ranked(ctx: RunContext, count: int) -> list[Note]:
    """The first ``count`` ranked findings of the frame, in the order of the ranking."""
    ranked = sorted(ctx.inputs("finding.ranked"), key=lambda n: (n.payload["rank"], n.id))
    return ranked[:count]


def input_key(ctx: RunContext, notes: Iterable[Note | str], model: bool = True) -> str:
    """One hash for "the same input": the thinker, its version, the models and the ids of the input notes.

    Note ids are content hashes, so the same key means the same content went in. The models are
    ``ctx.models.identity``: a switch from fake to live, or to another model, gives another key, so
    the model is asked again. ``model=False`` is for a note no model wrote. The key is stored in the
    payload of the output note as ``input_key``.
    """
    ids = sorted({n if isinstance(n, str) else n.id for n in notes})
    return content_hash([ctx.thinker.id, ctx.thinker.version, ctx.models.identity if model else None, ids])


def earlier(ctx: RunContext, anchor: Note, key: str) -> list[Note]:
    """Notes this thinker already derived from ``anchor`` with the same input key, sorted by id.

    The lookup reads the history of relations, not only the current ones. So a note is also found
    when the run that wrote it is not the current one, for example after an item left the top
    findings and came back. ``ctx.keep`` makes such a note current again with its relations.
    """
    ids = sorted({r.src for r in ctx.board.incoming(anchor.id, "derived_from", current_only=False)})
    return [n for n in ctx.board.get_many(ids)
            if n.thinker == ctx.thinker.id and n.frame == ctx.frame.key and n.payload.get("input_key") == key]


def answer_of(result: ModelResult, question: str) -> dict[str, Any]:
    """The answer to one typed question, or an empty dict when the model left it out."""
    answer = result.data.get(question)
    return answer if isinstance(answer, dict) else {}


def module_refs(note: Note) -> list[str]:
    """Module names in the subject of a note, sorted."""
    return sorted({s["ref"] for s in note.subject if s["type"] == "module"})


def compact(value: Any) -> Any:
    """Cut long lists and long texts, so one note cannot fill a prompt."""
    if isinstance(value, str):
        return value if len(value) <= TEXT_MAX_CHARS else value[:TEXT_MAX_CHARS]
    if isinstance(value, list):
        return [compact(v) for v in value[:LIST_MAX_ITEMS]]
    if isinstance(value, dict):
        return {k: compact(v) for k, v in value.items()}
    return value


def pack_entry(note: Note, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """One note as a model sees it: id, kind, summary and a cut payload. Never an attachment."""
    return {"id": note.id, "kind": note.kind, "summary": note.summary,
            "payload": compact(note.payload if payload is None else payload)}


def span_entry(span: Note) -> dict[str, Any]:
    """A code.span note with its text cut to SPAN_MAX_LINES lines. Whole files are never sent."""
    lines = span.payload["text"].splitlines()
    payload = {"path": span.payload["path"], "start": span.payload["start"], "end": span.payload["end"],
               "role": span.payload.get("role", ""), "text": "\n".join(lines[:SPAN_MAX_LINES])}
    if len(lines) > SPAN_MAX_LINES:
        payload["cut_after_lines"] = SPAN_MAX_LINES
    return {"id": span.id, "kind": span.kind, "summary": span.summary, "payload": payload}
