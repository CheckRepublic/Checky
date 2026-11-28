"""View specs: the catalogue of components, the check of a spec, and the board query.

A view spec says which components show which notes and which queries. It never holds a
number, a graph or code itself: the dashboard fetches those from the board. So a view
cannot state a wrong fact, only choose badly.

docs/views.md is the reference. The dashboard implements the same queries in TypeScript.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from checky import kinds
from checky.board.gate import check_references, note_text
from checky.board.model import Frame, Note

MAX_DEPTH = 3  # blocks inside Stack and Tabs count, the top level is depth 1
MARKS = ("line", "bar")
BASE_FIELDS = ("summary", "valid_from", "status", "level", "confidence", "id", "subject", "subject.ref")
QUERY_KEYS = ("kind", "where", "from", "to", "frame", "limit")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}Z)?$")
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?!\w)")  # not the digits inside an id, a hash or a name


@dataclass(frozen=True)
class Prop:
    """One prop of a component. ``type`` is one of the keys of PROP_TYPES."""

    type: str
    required: bool = True
    kind: str | None = None  # note and notes: the kind these notes must have


@dataclass(frozen=True)
class Component:
    description: str
    props: dict[str, Prop]


PROP_TYPES = {
    "text": "text",
    "note": "note id",
    "notes": "[note id]",
    "query": "query",
    "field": "field",
    "fields": "[field]",
    "mark": " | ".join(f'"{m}"' for m in MARKS),
    "snapshot": "snapshot label",
    "pair": "pair label",
    "module": "module name",
    "modules": "[module name]",
    "blocks": "[block]",
    "tabs": "[{title, blocks}]",
}

COMPONENTS: dict[str, Component] = {
    # domain components: they know what a finding, a module or a decision is
    "FindingList": Component(
        "Ranked findings, each with its measurements, its judgment and the way to its code.",
        {"notes": Prop("notes", kind="finding.ranked")},
    ),
    "ModuleMap": Component(
        "The modules of the repository and their dependencies at one snapshot (default: the latest).",
        {"snapshot": Prop("snapshot", required=False), "highlight": Prop("modules", required=False)},
    ),
    "GraphFocus": Component(
        "One module with the modules it uses and the modules that use it.",
        {"module": Prop("module"), "snapshot": Prop("snapshot", required=False)},
    ),
    "DiffGraph": Component(
        "What changed in the module graph between two snapshots (default: from the first to the last snapshot).",
        {"pair": Prop("pair", required=False)},
    ),
    "AdrTimeline": Component(
        "Architecture decisions in order of time (default: all of them).",
        {"notes": Prop("notes", required=False, kind="adr")},
    ),
    "CodeExcerpt": Component("The lines of code of one code.span note.", {"note": Prop("note", kind="code.span")}),
    "MascotCallout": Component(
        "The mascot points at one note. Without text it says the summary of the note.",
        {"note": Prop("note"), "text": Prop("text", required=False)},
    ),
    # generic components: a board query plus a mapping of fields
    "Table": Component("One row per note of the query.", {"query": Prop("query"), "columns": Prop("fields")}),
    "Chart": Component(
        "A line or bar chart over the notes of the query.",
        {"query": Prop("query"), "mark": Prop("mark"), "x": Prop("field"), "y": Prop("field"),
         "color": Prop("field", required=False)},
    ),
    "Graph": Component(
        "The notes of the query as nodes and the relations between them as edges.", {"query": Prop("query")}
    ),
    "Timeline": Component(
        "The notes of the query on a time axis. The prop at names the field that holds the time.",
        {"query": Prop("query"), "at": Prop("field")},
    ),
    "Text": Component(
        "A short text. It may only name numbers that occur in the notes it lists.",
        {"text": Prop("text"), "notes": Prop("notes", required=False)},
    ),
    "Stack": Component("Blocks below each other.", {"blocks": Prop("blocks")}),
    "Tabs": Component("Blocks behind tabs.", {"tabs": Prop("tabs")}),
}

QUERY_GRAMMAR = """\
query = {"kind": kind, "where"?: {field: value}, "from"?: date, "to"?: date, "frame"?: frame, "limit"?: n}
- kind: one note kind. The query returns the current notes of this kind.
- where: every entry must match. The value is text, a number, true, false or null. A field that
  holds a list matches when the list contains the value.
- from, to: bounds on valid_from, both inclusive. "YYYY-MM-DD" or "YYYY-MM-DDTHH:MM:SSZ".
- frame: a snapshot label ("t0", "head"), a pair label ("t0..head") or "repo". Without it the
  notes of all snapshots are returned together.
- limit: the first n notes. The order is valid_from, then id.

field = "summary" | "valid_from" | "status" | "level" | "confidence" | "id"
      | "subject" (a list of "type:ref", for example "module:exam") | "subject.ref"
      | a payload field of the kind, dotted for nested values ("factors.severity").
        "payload.<name>" reaches a payload field that has the name of a base field."""


def catalogue_text() -> str:
    """The component catalogue as text, one line per component. The model prompt uses it."""
    lines = []
    for name, component in COMPONENTS.items():
        props = []
        for prop_name, prop in component.props.items():
            kind = f" of {prop.kind}" if prop.kind else ""
            props.append(f"{prop_name}{'' if prop.required else '?'}: {PROP_TYPES[prop.type]}{kind}")
        lines.append(f"- {name} {{{', '.join(props)}}}: {component.description}")
    return "\n".join(lines)


def queryable_kinds_text() -> str:
    """The kinds a query may read, each with the payload fields its schema names."""
    return "\n".join(
        f"- {kind}: {', '.join(spec.payload.model_fields)}. {spec.description}"
        for kind, spec in kinds.all_kinds().items()
        if spec.export
    )


class CurrentNotes:
    """Which notes are current, through the read-only lookups a thinker has.

    For every kind the current notes are what ``board.notes(kind)`` returns: the output of the
    selected run per thinker and frame. Events get no special treatment. Cached per kind.
    """

    def __init__(self, board: Any):
        self._board = board
        self._notes: dict[str, list[Note]] = {}
        self._ids: dict[str, set[str]] = {}

    def of_kind(self, kind: str) -> list[Note]:
        if kind not in self._notes:
            self._notes[kind] = self._board.notes(kind)
            self._ids[kind] = {n.id for n in self._notes[kind]}
        return self._notes[kind]

    def __call__(self, note: Note) -> bool:
        self.of_kind(note.kind)
        return note.id in self._ids[note.kind]


def field_value(note: Note, field: str) -> Any:
    """The value of a field of a note, or None when the note does not have it."""
    if field == "subject":
        return [f"{s['type']}:{s['ref']}" for s in note.subject]
    if field == "subject.ref":
        return [s["ref"] for s in note.subject]
    if field in BASE_FIELDS:
        return getattr(note, field)
    found, value = _payload_value(note.payload, field)
    return value if found else None


def _payload_value(payload: dict[str, Any], field: str) -> tuple[bool, Any]:
    value: Any = payload
    for part in field.removeprefix("payload.").split("."):
        if not isinstance(value, dict) or part not in value:
            return False, None
        value = value[part]
    return True, value


def _same(a: Any, b: Any) -> bool:
    return a == b and isinstance(a, bool) == isinstance(b, bool)  # true is not 1


def _matches(value: Any, expected: Any) -> bool:
    if isinstance(value, list):
        return any(_same(item, expected) for item in value)
    return _same(value, expected)


def run_query(board: Any, query: dict[str, Any], frames: Iterable[Frame] = ()) -> list[Note]:
    """The current notes that match a query, sorted by valid_from, then id."""
    keys = None
    if query.get("frame"):
        name = query["frame"]
        keys = [next((f.key for f in frames if name in (f.key, f.label)), name)]
    notes = board.notes(query["kind"], frames=keys)
    for field, expected in (query.get("where") or {}).items():
        notes = [n for n in notes if _matches(field_value(n, field), expected)]
    # a bound may be a day or a second: compare on as many characters as the bound has
    if query.get("from"):
        notes = [n for n in notes if n.valid_from[: len(query["from"])] >= query["from"]]
    if query.get("to"):
        notes = [n for n in notes if n.valid_from[: len(query["to"])] <= query["to"]]
    notes.sort(key=lambda n: (n.valid_from, n.id))
    return notes[: query["limit"]] if query.get("limit") else notes


def named_notes(spec: Any) -> list[str]:
    """Every note id a view spec names, in the order of the blocks, each once."""
    return list(dict.fromkeys(_walk_ids(spec.get("blocks") if isinstance(spec, dict) else None)))


def _walk_ids(blocks: Any) -> Iterator[str]:
    for block in blocks if isinstance(blocks, list) else []:
        if not isinstance(block, dict):
            continue
        name = block.get("component")
        component = COMPONENTS.get(name) if isinstance(name, str) else None
        for name, prop in component.props.items() if component else ():
            value = block.get(name)
            if prop.type == "note" and isinstance(value, str):
                yield value
            elif prop.type == "notes" and isinstance(value, list):
                yield from (v for v in value if isinstance(v, str))
            elif prop.type == "blocks":
                yield from _walk_ids(value)
            elif prop.type == "tabs" and isinstance(value, list):
                for tab in value:
                    yield from _walk_ids(tab.get("blocks") if isinstance(tab, dict) else None)


def check_text(text: str, notes: list[Note]) -> str | None:
    """A text selects, it does not calculate: its numbers and names must come from the notes it lists.

    Every number with two or more digits must occur, with the same value, in the flattened text
    of the listed notes. Pull request numbers, commit hashes and back-ticked names follow the
    rule of the write gate (``check_references``).
    """
    haystack = "\n".join(note_text(n) for n in notes)
    known = {float(number) for number in _NUMBER.findall(haystack)}
    for number in _NUMBER.findall(text):
        if sum(c.isdigit() for c in number) >= 2 and float(number) not in known:
            return f"states the number {number}, which no listed note contains"
    return check_references([text], notes)


def validate_view(spec: Any, board: Any, frames: Iterable[Frame] | None = None) -> list[str]:
    """Check a view spec against the catalogue, the kind schemas and the board. Returns the errors.

    ``board`` needs ``get``, ``get_many`` and ``notes``. With ``frames`` the snapshot, pair and
    frame labels are checked too.
    """
    check = _Check(board, None if frames is None else list(frames))
    if not isinstance(spec, dict):
        return ["the view spec must be an object with title and blocks"]
    for key in sorted(set(spec) - {"title", "blocks"}):
        check.error("view", f"unknown key {key}")
    if not isinstance(spec.get("title"), str) or not spec["title"].strip():
        check.error("title", "must be a text")
    check.blocks(spec.get("blocks"), "blocks", 1)
    return check.errors


class _Check:
    def __init__(self, board: Any, frames: list[Frame] | None):
        self.board, self.frames = board, frames
        self.current = CurrentNotes(board)
        self.errors: list[str] = []

    def error(self, path: str, message: str) -> None:
        self.errors.append(f"{path}: {message}")

    def blocks(self, value: Any, path: str, depth: int) -> None:
        if not isinstance(value, list):
            self.error(path, "must be a list of blocks")
            return
        for index, block in enumerate(value):
            self.block(block, f"{path}[{index}]", depth)

    def block(self, block: Any, path: str, depth: int) -> None:
        if depth > MAX_DEPTH:
            self.error(path, f"nesting deeper than {MAX_DEPTH}")
            return
        if not isinstance(block, dict) or not isinstance(block.get("component"), str):
            self.error(path, "a block is an object with a component")
            return
        component = COMPONENTS.get(block["component"])
        if component is None:
            self.error(path, f"unknown component {block['component']}")
            return
        for name in sorted(set(block) - {"component"} - set(component.props)):
            self.error(path, f"{block['component']} has no prop {name}")
        kind = self.query(block["query"], f"{path}.query") if "query" in block and "query" in component.props else None
        for name, prop in component.props.items():
            if name not in block:
                if prop.required:
                    self.error(path, f"{block['component']} needs the prop {name}")
            elif prop.type != "query":
                self.prop(block[name], prop, f"{path}.{name}", depth, kind)
        if isinstance(block.get("text"), str) and "text" in component.props:
            listed = block.get("notes") if "notes" in component.props else [block.get("note")]
            ids = [i for i in listed or [] if isinstance(i, str)]
            reason = check_text(block["text"], self.board.get_many(ids))
            if reason:
                self.error(f"{path}.text", reason)

    def prop(self, value: Any, prop: Prop, path: str, depth: int, kind: str | None) -> None:
        many = prop.type in ("notes", "fields", "modules")
        if many and (not isinstance(value, list) or (prop.required and not value)):
            self.error(path, f"must be a list: {PROP_TYPES[prop.type]}")
        elif prop.type == "text":
            if not isinstance(value, str) or not value.strip():
                self.error(path, "must be a text")
        elif prop.type in ("note", "notes"):
            for note_id in value if many else [value]:
                self.note(note_id, prop.kind, path)
        elif prop.type in ("field", "fields"):
            for field in value if many else [value]:
                self.field(field, kind, path)
        elif prop.type == "mark":
            if value not in MARKS:
                self.error(path, f"must be one of {', '.join(MARKS)}")
        elif prop.type in ("snapshot", "pair"):
            self.label(value, prop.type, path)
        elif prop.type in ("module", "modules"):
            for name in value if many else [value]:
                if not isinstance(name, str) or not self.board.notes(subject=("module", name)):
                    self.error(path, f"no note on the board is about a module {name}")
        elif prop.type == "blocks":
            self.blocks(value, path, depth + 1)
        elif prop.type == "tabs":
            self.tabs(value, path, depth)

    def tabs(self, value: Any, path: str, depth: int) -> None:
        if not isinstance(value, list) or not value:
            self.error(path, "must be a list of {title, blocks}")
            return
        for index, tab in enumerate(value):
            if not isinstance(tab, dict) or set(tab) != {"title", "blocks"} or not isinstance(tab["title"], str):
                self.error(f"{path}[{index}]", "a tab is {title, blocks}")
            else:
                self.blocks(tab["blocks"], f"{path}[{index}].blocks", depth + 1)

    def note(self, note_id: Any, kind: str | None, path: str) -> None:
        note = self.board.get(note_id) if isinstance(note_id, str) else None
        if note is None or not self.current(note):
            self.error(path, f"{note_id} is not a current note on the board")
        elif kind and note.kind != kind:
            self.error(path, f"{note_id} is a {note.kind} note, this prop takes {kind}")

    def label(self, value: Any, frame_type: str, path: str) -> None:
        if not isinstance(value, str) or not value:
            self.error(path, f"must be a {frame_type} label")
        elif self.frames is not None and not any(f.type == frame_type and f.label == value for f in self.frames):
            self.error(path, f"{value} is not a {frame_type} of this repository")

    def query(self, query: Any, path: str) -> str | None:
        """Check a query. Returns its kind when a view may query it, so the fields can be checked."""
        if not isinstance(query, dict) or not isinstance(query.get("kind"), str):
            self.error(path, "a query is an object with a kind")
            return None
        for key in sorted(set(query) - set(QUERY_KEYS)):
            self.error(path, f"a query has no key {key}")
        kind = query["kind"]
        spec = kinds.get(kind)
        if spec is None:
            self.error(path, f"kind {kind} is not registered")
            return None
        if not spec.export:
            self.error(path, f"kind {kind} is not exported, so a view cannot query it")
            return None
        where = query.get("where", {})
        if not isinstance(where, dict):
            self.error(f"{path}.where", "must be an object {field: value}")
            where = {}
        for field, value in where.items():
            self.field(field, kind, f"{path}.where")
            if isinstance(value, dict | list):
                self.error(f"{path}.where", f"the value of {field} must be text, a number, true, false or null")
        for bound in ("from", "to"):
            if bound in query and not (isinstance(query[bound], str) and _DATE.match(query[bound])):
                self.error(f"{path}.{bound}", "must be YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ")
        if "frame" in query:
            frame = query["frame"]
            if not isinstance(frame, str) or not frame:
                self.error(f"{path}.frame", "must be a frame key or a label")
            elif self.frames is not None and not any(frame in (f.key, f.label) for f in self.frames):
                self.error(f"{path}.frame", f"{frame} is not a frame of this repository")
        limit = query.get("limit", 1)
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            self.error(f"{path}.limit", "must be a whole number from 1")
        return kind

    def field(self, field: Any, kind: str | None, path: str) -> None:
        if not isinstance(field, str) or not field:
            self.error(path, "a field is a text")
        elif field in BASE_FIELDS or kind is None:  # without a kind the query was refused already
            return
        elif field.removeprefix("payload.") in kinds.get(kind).payload.model_fields:
            return
        elif not any(_payload_value(n.payload, field)[0] for n in self.current.of_kind(kind)):
            # payload models allow extra fields, so an unknown one counts when a current note has it
            self.error(path, f"{field} is not a field of {kind}")
