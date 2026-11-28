"""Shared helpers of the thinkers that call a model. This module holds no thinker.

Four things every model thinker needs: the snapshots it may spend money on, a way to
recognise work it already did, a way to cut a note down before it goes into a prompt, and
the checks of the write gate before the note is emitted, so a refused answer can be asked again.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from typing import Any

from checky.board.gate import check_code_mentions, check_references, note_text, pack_refs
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


def input_key(ctx: RunContext, notes: Iterable[Note | str], model: bool = True, sent: Any = None) -> str:
    """One hash for "the same input": the thinker, its version, the models and the ids of the input notes.

    Note ids are content hashes, so the same key means the same content went in. The models are
    ``ctx.models.identity``: a switch from fake to live, or to another model for this thinker, gives
    another key, so the model is asked again. ``model=False`` is for a note no model wrote.
    ``sent`` is what the request holds, in its order, when that is more than the notes themselves: a cut
    text, or data from relations such as the selectors of an edge. It can be any JSON value.
    The key is stored in the payload of the output note as ``input_key``.
    """
    ids = sorted({n if isinstance(n, str) else n.id for n in notes})
    parts = [ctx.thinker.id, ctx.thinker.version, ctx.models.identity if model else None, ids]
    return content_hash(parts if sent is None else [*parts, content_hash(sent, 32)])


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


def quotable(note: Note, sent: Any = None) -> list[str]:
    """The texts of a note a model may quote from: the summary, then every text of the payload as it is
    sent that has a space or a line break in it. Names, paths and ids are left out. A model names them,
    it does not quote them.

    Each of these texts is a part of one text of the note. So one line of them, or a part of one line,
    stands word for word in what the write gate searches (``gate.note_text``).
    """
    texts = [note.summary]

    def walk(value: Any) -> None:
        if isinstance(value, str):
            if (" " in value or "\n" in value) and value not in texts:
                texts.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(compact(note.payload) if sent is None else sent)
    return texts


def quote_entry(note: Note, payload: dict[str, Any] | None = None,
                pointers: dict[str, Any] | None = None) -> dict[str, Any]:
    """One note as a model sees it when it may quote from the note. Never an attachment.

    "quotable": the only texts a quote may be copied from (``quotable``). "payload": the fields of the
    note as data, cut, for reading. "pointers": navigation data that is no text of the note, for example
    the selectors of edges in a dependency graph. A pointer cannot be quoted and is no name of the pack.
    """
    sent = compact(note.payload if payload is None else payload)
    entry = {"id": note.id, "kind": note.kind, "quotable": quotable(note, sent), "payload": sent}
    if pointers:
        entry["pointers"] = compact(pointers)
    return entry


def span_entry(span: Note) -> dict[str, Any]:
    """A code.span note with its code cut to SPAN_MAX_LINES lines. Whole files are never sent.

    The code stands once, as the last quotable text. The payload holds where it is from."""
    lines = span.payload["text"].splitlines()
    payload = {"path": span.payload["path"], "start": span.payload["start"], "end": span.payload["end"],
               "role": span.payload.get("role", "")}
    if len(lines) > SPAN_MAX_LINES:
        payload["cut_after_lines"] = SPAN_MAX_LINES
    return {"id": span.id, "kind": span.kind, "quotable": [span.summary, "\n".join(lines[:SPAN_MAX_LINES])],
            "payload": payload}


def id_enum(notes: Iterable[Note]) -> dict[str, Any]:
    """JSON schema of "the id of one of these notes". Structured output then cannot name another note."""
    return {"type": "string", "enum": [n.id for n in notes]}


def pull_requests(pack: Iterable[Note]) -> list[str]:
    """The pull request numbers a text about this pack may cite, as "#123", sorted by number."""
    numbers = {int(n.payload["pr_number"]) for n in pack if n.kind == "change" and n.payload.get("pr_number")}
    return [f"#{number}" for number in sorted(numbers)]


def gate_problem(pack: Iterable[Note], texts: Iterable[Any],
                 cited: Iterable[tuple[str, str | None]] = ()) -> str | None:
    """The reason the write gate would refuse a model-written note for, or None.

    These are the gate's checks, made with the gate's functions: every cited id is a note of the pack,
    every quote stands word for word in the text of the note it cites (``note_text``), and every pull
    request, issue, commit hash and back-ticked name in ``texts`` is in the pack, by type (``check_references``),
    and every file with a line and every file path too (``check_code_mentions``).
    The gate checks again when the run ends. The thinker checks first, because only it can ask again.
    """
    by_id = {n.id: n for n in pack}
    for note_id, quote in cited:
        target = by_id.get(note_id)
        if target is None:
            return f"cited note {note_id} is not in the evidence pack"
        if quote and quote not in note_text(target):
            return f"the quote {quote!r} is not in note {note_id} word for word"
    refs, words = pack_refs(by_id.values()), [str(t or "") for t in texts]
    return check_references(words, refs) or check_code_mentions(words, refs, names=False)


def ask_checked(ask: Callable[[str], ModelResult], check: Callable[[dict[str, Any]], str | None],
                advice: str) -> tuple[ModelResult, str | None]:
    """Ask the model, and when ``check`` finds a problem in the answer ask once more with that reason.

    ``ask(extra)`` sends the request with ``extra`` added to the end of the user message. ``check(data)``
    returns the problem as a short text, or None. ``advice`` says how to avoid the problem.
    Returns the last result and the problem it still has. The caller records that with ``ctx.reject``.
    """
    result = ask("")
    problem = check(result.data)
    if problem:
        result = ask(f"\n\nYour previous answer was refused: {problem}.\n{advice}\nAnswer again with the whole "
                     f"JSON object.\nYour previous answer:\n{json.dumps(result.data, ensure_ascii=False)}")
        problem = check(result.data)
    return result, problem
