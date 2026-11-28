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
from checky.board.gate import _COUNTED, check_code_mentions, check_references, note_text
from checky.board.model import Frame, Note
from checky.board.relevance import upper_bound

MAX_DEPTH = 3  # blocks inside Stack and Tabs count, the top level is depth 1
MARKS = ("line", "bar")
BASE_FIELDS = ("summary", "valid_from", "status", "level", "confidence", "id", "subject", "subject.ref")
QUERY_KEYS = ("kind", "where", "from", "to", "frame", "limit")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2}Z)?$")
# A number with what stands around it: a currency before it ("USD 42", "$42") and the letters directly behind
# it ("42ms", "120Mbps", "37x"). Not the digits inside an id or a name: "v2", "n_12ab" (docs/adr/0222).
# The digits may be grouped by thousands: "1,200" and "11,152" are one number each. A sign directly before the
# quantity belongs to it ("-$1,200", "-0.12"). The hyphen of a range or a date is no sign ("10-12").
_NUMBER = re.compile(r"(?<![\w.])([-+\u2212])?(?:(USD|EUR|GBP|CHF)[ \u00a0]?|([$€£])[ \u00a0]?)?"
                     r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)([A-Za-z]+)?(?!\w)")
_MONEY = {"USD": "USD", "EUR": "EUR", "GBP": "GBP", "CHF": "CHF", "$": "USD", "€": "EUR", "£": "GBP"}
_HEX = re.compile(r"[0-9a-f]{7,40}")  # Git writes a hash in lower case: "500000B" is bytes, not a hash
# Units of measure, in the spellings a text uses, with one name each. A unit may also stand after a blank.
# Time, percent and money are read in any case.
_UNITS = {
    "ms": "ms", "msec": "ms", "millisecond": "ms", "milliseconds": "ms",
    "s": "s", "sec": "s", "secs": "s", "second": "s", "seconds": "s",
    "min": "min", "mins": "min", "minute": "min", "minutes": "min",
    "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h",
    "d": "d", "day": "d", "days": "d", "week": "w", "weeks": "w", "month": "mo", "months": "mo",
    "year": "y", "years": "y", "percent": "%", "pct": "%",
    "usd": "USD", "dollar": "USD", "dollars": "USD", "eur": "EUR", "euro": "EUR", "euros": "EUR",
    "cent": "cent", "cents": "cent",
    "byte": "B", "bytes": "B", "kilobyte": "kB", "kilobytes": "kB", "megabyte": "MB", "megabytes": "MB",
    "gigabyte": "GB", "gigabytes": "GB", "terabyte": "TB", "terabytes": "TB",
    "bit": "bit", "bits": "bit", "kilobit": "kbit", "kilobits": "kbit", "megabit": "Mbit", "megabits": "Mbit",
    "gigabit": "Gbit", "gigabits": "Gbit",
}
# Short size units keep their case: "MB" is megabytes and "Mb" is megabits, eight times less. A spelling that
# is neither ("mb") stays as it is written and matches only itself.
_SIZES = {"B": "B", "kB": "kB", "KB": "kB", "MB": "MB", "GB": "GB", "TB": "TB",
          "kb": "kbit", "Kb": "kbit", "Mb": "Mbit", "Gb": "Gbit"}
_UNIT_WORD = re.compile(r"[ \u00a0]?(%)|[ \u00a0]([A-Za-z]+)(?![\w-])")


def _unit(word: str, attached: bool) -> str:
    """The one name of a unit of measure. A word after a blank that is no unit of measure is no unit ("23
    commits"). Letters directly behind the digits are a unit in any case, by their own spelling ("37x")."""
    if word in _SIZES:
        return _SIZES[word]
    if attached and word.lower() in ("st", "nd", "rd", "th"):
        return ""  # "22nd" and "99.4th" are the numbers 22 and 99.4
    return _UNITS.get(word.lower(), word if attached else "")


# "N times" is a multiplier ("44.9 times the median", "22 times as many") only before one of these words. Before the
# end of a clause or a word of frequency ("22 times a day", "22 times, at t0") it is a count without a unit. Before
# any other word it is "times", which only the same wording vouches for (docs/adr/0245).
_COMPARE = frozenset(("the", "as", "more", "larger", "bigger", "higher", "greater", "smaller", "lower", "less",
                      "fewer", "faster", "slower", "longer", "shorter", "that", "what", "its", "their"))
_FREQUENCY = frozenset(("a", "an", "per", "each", "every", "in", "at", "on", "over", "during", "since", "before",
                        "after", "across", "within", "between", "this", "last", "by", "and", "or", "from", "to",
                        "for", "so", "until", "while", "when", "out", "of"))


def _times_unit(text: str, end: int) -> str | None:
    """The unit of "N times" after the digits ending at ``end``, or None when no "times" follows."""
    found = re.match(r"[ \u00a0]times\b(?:[ \u00a0]+([A-Za-z]+))?", text[end:], re.IGNORECASE)
    if not found:
        return None
    following = (found.group(1) or "").lower()
    if following in _COMPARE:
        return "x"
    return "" if not following or following in _FREQUENCY else "times"


def numbers(text: str) -> list[tuple[str, str]]:
    """Every number of a text with its unit, or "" when it has none.

    The unit is what stands directly behind the digits ("42ms", "120Mbps", "37x"), or a unit of measure after
    a blank ("42 milliseconds", "5 percent"), or a currency before the number ("USD 42", "$42"). Units of
    measure get one name, so "42 ms" and "42ms" are the same and "42 seconds" is another. A word that is no
    unit of measure ("23 commits") is no unit. A commit hash that starts with digits is no number. Digits
    grouped by thousands are one number, returned without the commas ("1,200" as "1200"). A sign directly
    before the quantity stays in front of the value ("-1200", "+5")."""
    return [(value, unit) for _, value, unit, _ in _quantities(text)]


# A change that a note recorded with its direction: the payload field "delta", as the flattened text holds it
_DELTA = re.compile(r"^\w*delta\w*:(-?\d+(?:\.\d+)?)$", re.MULTILINE | re.IGNORECASE)
_RISE = r"increas(?:e|ed|es|ing)|rose|ris(?:e|es|en|ing)|grew|grow(?:s|n|ing)?|climb(?:ed|s)?|gain(?:ed|s)?|up|higher"
_FALL = (r"decreas(?:e|ed|es|ing)|fell|fall(?:s|en|ing)?|drop(?:ped|s)?|shrank|shrink(?:s)?|declin(?:e|ed|es)|"
         r"reduc(?:e|ed|es)|lost|down|lower")
_APPROX = r"(?:about\s+|around\s+|roughly\s+|nearly\s+|almost\s+)?"
# "rose by 12", "a rise of 12", "an increase of 12": the number that follows is the size of the change
_DIRECTION = re.compile(rf"\b(?:({_RISE})|({_FALL}))\s+by\s+{_APPROX}$|\ba[n]?\s+(?:(rise|increase|gain|growth)|"
                        rf"(drop|fall|decline|decrease|reduction|loss))\s+of\s+{_APPROX}$", re.IGNORECASE)
# "fell 38%", "rose 5 percent": a verb of direction directly before a percentage
_DIRECTION_SHORT = re.compile(rf"\b(?:({_RISE})|({_FALL}))\s+{_APPROX}$", re.IGNORECASE)
# "rose from 32 to 20": a verb of change directly before the two values
_FROM_TO = re.compile(rf"\b(?:(?:({_RISE})|({_FALL})|went|moved|changed|go(?:es)?|grown)\s+)from\s+{_APPROX}"
                      r"([-+]?\d[\d,]*(?:\.\d+)?)\s*(%|[A-Za-z]+)?\s+to\s+([-+]?\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
_PAIR = re.compile(r"\bfrom\s+([-+]?\d[\d,]*(?:\.\d+)?)\S*\s+to\s+([-+]?\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
# Words of a clause that name no measure
_STOP = frozenset((
    "the", "a", "an", "of", "in", "at", "on", "for", "to", "from", "between", "and", "or", "its", "their", "this",
    "that", "these", "those", "number", "count", "total", "amount", "it", "they", "there", "which", "while", "since",
    "by", "with", "as", "has", "have", "had", "overall", "repo", "repository", "so", "then", "also", "both", "all",
    "is", "was", "were", "are", "been", "be", "here", "now", "over", "time", "period", "head", "snapshot",
    "we", "our", "you", "your", "of", "much", "many", "some", "who", "what", "where", "how", "measured"))
# Labels that name the same measure as other words
_ALIASES = {"dependency": ("edge",), "coupling": ("edge", "reference"), "loc": ("line",), "ref": ("reference",),
            "import": ("reference",), "size": ("loc", "line", "file")}


def _stem(word: str) -> str:
    word = word.lower()
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("sses") or word.endswith("xes"):
        return word[:-2]
    return word[:-1] if word.endswith("s") and not word.endswith("ss") and len(word) > 3 else word


def _words(text: str) -> set[str]:
    """The measure words of a text, in one form: "module_edges" and "Module edges" give {"module", "edge"}."""
    found = set()
    for word in re.findall(r"[A-Za-z]+", text.replace("_", " ")):
        stem = _stem(word)
        if stem not in _STOP and len(stem) > 1:
            found.add(stem)
            found.update(_ALIASES.get(stem, ()))
    return found


@dataclass(frozen=True)
class _Change:
    """A change that a note records, with the words of the measure it belongs to."""

    value: float
    unit: str
    words: frozenset[str]
    pairs: frozenset[tuple[float, float]]


def _changes(notes: Iterable[Note]) -> list[_Change]:
    """Every recorded change of the notes. A note that names its measure (payload "metric", also inside
    "measures") binds all its changes to that measure and its subject. Otherwise a quantity with a sign belongs
    to its sentence, and a delta field to the whole note."""
    found: list[_Change] = []
    for note in notes:
        text = note_text(note)
        measures = note.payload.get("measures") if isinstance(note.payload.get("measures"), dict) else {}
        metric = note.payload.get("metric") or measures.get("metric")
        subjects = " ".join(str(s.get("ref", "")) for s in note.subject if s.get("type") != "repo")
        pairs: set[tuple[float, float]] = set()
        for holder in (note.payload, measures):
            if isinstance(holder.get("before"), int | float) and isinstance(holder.get("after"), int | float):
                pairs.add((float(holder["before"]), float(holder["after"])))
        for sentence in re.split(r"(?<=[.;!?])\s+|\n", text):
            for a, b in _PAIR.findall(sentence):
                pairs.add((float(a.replace(",", "")), float(b.replace(",", ""))))
        bound = _words(f"{metric} {subjects}") if isinstance(metric, str) and metric else None
        for sentence in re.split(r"(?<=[.;!?])\s+|\n", text):
            for _, value, unit, _ in _quantities(sentence):
                if value[0] in "+-":
                    found.append(_Change(float(value), unit, frozenset(bound if bound is not None else _words(sentence)),
                                         frozenset(pairs)))
        for value in _DELTA.findall(text):
            found.append(_Change(float(value), "", frozenset(bound if bound is not None else _words(text)),
                                 frozenset(pairs)))
        if pairs and not any(True for _ in _DELTA.findall(text)):
            # a note with values before and after and no delta: its change is the difference
            for a, b in pairs:
                found.append(_Change(b - a, "", frozenset(bound if bound is not None else _words(text)), frozenset(pairs)))
    return found


def _subject(text: str, start: int) -> set[str]:
    """The measure words of the clause before a statement of change: "Module edges rose by 14" gives {"module",
    "edge"}. Empty for a pronoun ("It rose by 14")."""
    before = text[:start]
    cut = max(before.rfind(sign) for sign in (".", ";", ":", "!", "?", "\n", ", ", " while ", " but ", " and "))
    return _words(before[cut + 1:] if cut >= 0 else before)


def _bound(changes: list[_Change], subject: set[str]) -> list[_Change] | None:
    """The changes that belong to the measure the clause names: those whose measure shares the most words with
    it. All changes when the clause names no measure. None when it names one that no note records a change of."""
    if not subject:
        return changes
    scores = [len(subject & c.words) for c in changes]
    best = max(scores, default=0)
    return [c for c, score in zip(changes, scores, strict=True) if score == best] if best else None


def direction_problem(text: str, notes: Iterable[Note]) -> str | None:
    """A text that states a change needs one change of that size and direction in its notes, of the measure it names.

    The forms read: "rose by N", "fell by N", "a rise of N", "a drop of N", a verb of direction before a
    percentage ("fell 38%"), and "rose from A to B". A change is what a note records with a sign: the payload
    field ``delta``, every quantity written with "+" or "-" ("-38%"), and values before and after. A value
    before or after a change is no change: "20" in "fell from 32 to 20" does not vouch for "by 20". The clause
    before the verb names the measure ("Module edges rose by 14"): only the changes of that measure count, so the
    change of the files does not vouch for the edges. When the notes hold a rise and a fall of the same size of
    that measure, the sentence could mean either, and it is refused too (docs/adr/0222, 0245)."""
    changes = _changes(notes)
    for start, number, unit, _end in _quantities(text):
        window = text[max(0, start - 60):start]
        said = _DIRECTION.search(window) or (_DIRECTION_SHORT.search(window) if unit == "%" else None)
        value = abs(float(number))  # the word states the direction, also before a number with a sign ("by +20")
        if not said or not value:
            continue
        rises = bool(said.group(1) or (said.lastindex and said.lastindex >= 3 and said.group(3)))
        stated = f"{number.lstrip('+-')}{unit}"
        bound = _bound(changes, _subject(text, max(0, start - 60) + said.start()))
        if bound is None:
            return (f"states a change by {stated} of a measure that no listed note records a change of: name the "
                    "measure as the notes name it, or state the values before and after")
        rise = any(c.value == value and c.unit == unit for c in bound)
        fall = any(c.value == -value and c.unit == unit for c in bound)
        if not rise and not fall:
            return (f"states a change by {stated}, and no listed note records a change of that size: "
                    "state the values before and after instead")
        if rise and fall:
            return (f"states a change by {stated}, and the listed notes record a rise and a fall of that size: "
                    "state the values before and after instead")
        if rises and not rise:
            return f"states a rise by {stated}, and the listed notes record a fall by that amount"
        if not rises and not fall:
            return f"states a fall by {stated}, and the listed notes record a rise by that amount"
    for claim in _FROM_TO.finditer(text):
        first, last = float(claim.group(3).replace(",", "")), float(claim.group(5).replace(",", ""))
        if (claim.group(1) and last < first) or (claim.group(2) and last > first):
            return (f"states a {'rise' if claim.group(1) else 'fall'} from {claim.group(3)} to {claim.group(5)}, "
                    "which is the other direction")
        bound = _bound(changes, _subject(text, claim.start()))
        if not any((first, last) in c.pairs for c in bound or []):
            return (f"states a change from {claim.group(3)} to {claim.group(5)}, and no listed note records these "
                    "values before and after for that measure")
    return None


def _quantities(text: str) -> list[tuple[int, str, str, int]]:
    """Position, value, unit and end of every number of a text (see ``numbers``)."""
    found = []
    for match in _NUMBER.finditer(text):
        sign, code, symbol, value, attached = match.groups()
        known = bool(attached) and (attached in _SIZES or attached.lower() in _UNITS)
        if attached and not known and _HEX.fullmatch(value + attached):
            continue  # "1234abc" is a hash, and the write gate checks hashes
        value = {"+": "+", "-": "-", "\u2212": "-"}.get(sign or "", "") + value.replace(",", "")
        unit = _unit(attached, attached=True) if attached else ""
        if not unit and text[match.end():match.end() + 1] == "\u00d7":
            unit = "x"  # "37×"
        if not unit:
            times = _times_unit(text, match.end())
            word = _UNIT_WORD.match(text, match.end()) if times is None else None
            if times is not None:
                unit = times
            elif word:
                unit = "%" if word.group(1) else _unit(word.group(2), attached=False)
        # a currency before the number and a scale behind it belong together: "$42k" is not "€42k"
        money = _MONEY.get(code or symbol or "", "")
        found.append((match.start(), value, f"{money} {unit}" if money and unit and unit != money else unit or money,
                      match.end()))
    return found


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
        "Architecture decisions in order of time. List note ids for a scoped question or a cutoff.",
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


def _listed(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [] if value is None else [value]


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
    """Every note id a view spec names, in the order of the blocks, each once.

    A query with an equality filter on "id" selects that one note, so it names it too (docs/adr/0183).
    """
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
            elif prop.type == "query" and isinstance(value, dict) and isinstance(value.get("where"), dict):
                if isinstance(value["where"].get("id"), str):
                    yield value["where"]["id"]
            elif prop.type == "blocks":
                yield from _walk_ids(value)
            elif prop.type == "tabs" and isinstance(value, list):
                for tab in value:
                    yield from _walk_ids(tab.get("blocks") if isinstance(tab, dict) else None)


# Counted things that a number in a text may name: "23 files" (docs/adr/0245). The singular is the same thing.
_NOUNS = frozenset(_stem(w) for w in _COUNTED if w not in ("others", "times", "days", "weeks", "months", "years"))
_SAME_NOUN = {"dependency": "edge", "ref": "reference", "pr": "pull", "change": "change"}
# Units of measure that a payload key names at its end: "duration_seconds", "size_bytes"
_KEY_UNITS = {"ms": "ms", "seconds": "s", "secs": "s", "minutes": "min", "hours": "h", "days": "d", "weeks": "w",
              "months": "mo", "years": "y", "pct": "%", "percent": "%", "usd": "USD", "eur": "EUR", "bytes": "B"}


def _noun(word: str) -> str:
    stem = _stem(word)
    return _SAME_NOUN.get(stem, stem)


def _noun_after(text: str, end: int) -> str:
    """The counted thing that a number names, from the words right after it: "23 files", "23 changed files",
    "11,152 file edges". "" when none of the next two words is one, or a conjunction comes first ("23 and
    files")."""
    words = re.match(r"(?:[ \u00a0]+([A-Za-z]+))?(?:[ \u00a0]+([A-Za-z]+))?", text[end:])
    for word in (words.group(1), words.group(2)) if words else ():
        if not word or word.lower() in ("and", "or", "but", "of", "in", "at", "to", "by", "from", "was", "were", "is"):
            return ""
        if _stem(word) in _NOUNS:
            return _noun(word)
    return ""


def _typed(notes: Iterable[Note]) -> dict[float, set[str]]:
    """For every number of the notes, the counted things it is written with: a noun right after it, the key of
    its payload field ("commits:23", "file_edges:11152"), the unit and the metric of a metric.value note."""
    typed: dict[float, set[str]] = {}
    for note in notes:
        text = note_text(note)
        for _, value, _, end in _quantities(text):
            noun = _noun_after(text, end)
            line = text[:end].rsplit("\n", 1)[-1]
            key = re.fullmatch(r"([\w.]+):[-+]?[\d.]+", line + text[end:].split("\n", 1)[0])
            names = {noun} if noun else set()
            if key:
                names |= {_noun(w) for w in re.findall(r"[A-Za-z]+", key.group(1).replace("_", " ")) if _stem(w) in _NOUNS}
            typed.setdefault(abs(float(value)), set()).update(names)
        value, unit = note.payload.get("value"), note.payload.get("unit")
        if isinstance(value, int | float) and not isinstance(value, bool) and note.payload.get("scope") != "file_table":
            # "module.files" counts files: the part before the dot is the scope
            names = {_noun(w) for w in re.findall(r"[A-Za-z]+", f"{unit or ''} {str(note.payload.get('metric', '')).split('.')[-1]}".replace("_", " "))
                     if _stem(w) in _NOUNS}
            typed.setdefault(abs(float(value)), set()).update(names)
    return typed


def _key_units(notes: Iterable[Note]) -> set[tuple[float, str]]:
    """Numbers whose payload key names a unit of measure ("duration_seconds": 42 vouches for "42 seconds"), and
    the value of a metric.value note with a unit of measure."""
    found: set[tuple[float, str]] = set()

    def walk(value: Any, key: str = "") -> None:
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, k)
        elif isinstance(value, list):
            for v in value:
                walk(v, key)
        elif isinstance(value, int | float) and not isinstance(value, bool):
            parts = key.lower().split("_")
            if len(parts) > 1 and "per" not in parts and parts[-1] in _KEY_UNITS:
                found.add((float(value), _KEY_UNITS[parts[-1]]))

    for note in notes:
        walk(note.payload)
        value, unit = note.payload.get("value"), note.payload.get("unit")
        if isinstance(value, int | float) and isinstance(unit, str) and note.payload.get("scope") != "file_table":
            measure = _unit(unit, attached=False) or ("%" if unit == "%" else "")
            if measure:
                found.add((float(value), measure))
    return found


def check_text(text: str, notes: list[Note], context: Iterable[Note] = ()) -> str | None:
    """A text selects, it does not calculate: its numbers and names must come from the notes it lists.

    Every number with two or more digits must occur, with the same value and the same unit, in the
    flattened text of the listed notes: "42ms" in a note vouches for "42ms" and "42 ms", not for "42",
    "42s" or "42 seconds" (``numbers``). A payload key that names a unit vouches for it too
    ("duration_seconds": 42 for "42 seconds"). A number that names a counted thing ("23 files") needs that
    thing next to the number in a note, or in the key of its field (docs/adr/0245).
    Pull request numbers, commit hashes and back-ticked names follow the
    rule of the write gate. Code references need listed evidence even if the question mentions them.
    """
    with_context = [*notes, *context]
    haystack = "\n".join(note_text(n) for n in with_context)
    known = {(float(number), unit) for number, unit in numbers(haystack)} | _key_units(with_context)
    typed: dict[float, set[str]] | None = None
    for _, number, unit, end in _quantities(text):
        value = float(number)
        # a number without a sign may state the size of a negative value of a note ("fell by 0.12" for -0.12).
        # A number with a sign must have that sign in a note: "+$1,200" is not "-$1,200".
        wanted = {value} if number[0] in "+-" else {value, -value}
        if sum(c.isdigit() for c in number) < 2:
            continue
        if not any((v, unit) in known for v in wanted):
            return f"states the number {number}{unit}, which no listed note contains"
        noun = _noun_after(text, end) if not unit else ""
        if noun:
            typed = _typed(with_context) if typed is None else typed
            things = typed.get(abs(value), set())
            if noun not in things:
                held = ", ".join(sorted(things)) if things else "without a counted thing"
                return f"states {number} as {noun}, and the listed notes hold {number} as {held}"
    return (direction_problem(text, with_context) or check_references([text], with_context)
            or check_code_mentions([text], notes))


def validate_view(spec: Any, board: Any, frames: Iterable[Frame] | None = None, context: Iterable[Note] = ()) -> list[str]:
    """Check a view spec against the catalogue, the kind schemas and the board. Returns the errors.

    ``board`` needs ``get``, ``get_many`` and ``notes``. With ``frames`` the snapshot, pair and
    frame labels are checked too. A visible heading follows the rule of a Text: the title against the
    notes the whole view names, a tab title against the notes its blocks name. ``context`` are notes
    whose numbers and typed references a heading may repeat, for example from the question.
    """
    check = _Check(board, None if frames is None else list(frames), list(context))
    if not isinstance(spec, dict):
        return ["the view spec must be an object with title and blocks"]
    for key in sorted(set(spec) - {"title", "blocks"}):
        check.error("view", f"unknown key {key}")
    if not isinstance(spec.get("title"), str) or not spec["title"].strip():
        check.error("title", "must be a text")
    else:
        check.heading(spec["title"], spec.get("blocks"), "title")
    check.blocks(spec.get("blocks"), "blocks", 1)
    return check.errors


def bind_view(spec: Any, scope: str | None, as_of: str | None) -> list[str]:
    """Write the scope and the cutoff of a question into every query of a spec. Returns the conflicts.

    The scope "type:ref" becomes ``where.subject`` and ``as_of`` becomes the bound ``to`` (the earlier
    one wins when the query has a bound). A query that names another subject is a conflict: it is
    left as it is and named in the errors (docs/adr/0183).
    """
    from checky.retrieve import parse_scope  # retrieve reads this module

    errors: list[str] = []
    wanted = parse_scope(scope)
    for path, block in _blocks(spec.get("blocks") if isinstance(spec, dict) else None, "blocks"):
        query = block.get("query")
        if not isinstance(query, dict):
            continue
        if wanted:
            where = query.get("where") if isinstance(query.get("where"), dict) else {}
            ref = f"{wanted[0]}:{wanted[1]}"
            if where.get("subject", ref) != ref:
                errors.append(f"{path}.query.where: the question is about {ref}, the query reads {where['subject']}")
                continue
            query["where"] = {**where, "subject": ref}
        if as_of:
            to = query.get("to", as_of)
            if isinstance(to, str) and _DATE.fullmatch(to):
                try:
                    query["to"] = to if upper_bound(to) <= upper_bound(as_of) else as_of
                except ValueError:
                    errors.append(f"{path}.query.to: the bound and cutoff must be valid dates")
    return errors


def bounds_errors(spec: Any, board: Any, frames: Iterable[Frame], scope: str | None, as_of: str | None) -> list[str]:
    """What a view shows outside the scope or after the cutoff of its question (docs/adr/0183).

    Every named note must be about the subject of the scope and valid at ``as_of``. With ``as_of`` a graph
    component needs a snapshot (or pair) that ends at the cutoff or before, because its default is the
    latest. With a module scope GraphFocus shows that module, ModuleMap highlights only it, and DiffGraph,
    which shows every module, is refused.
    """
    from checky.retrieve import in_scope, parse_scope  # retrieve reads this module

    wanted, frames = parse_scope(scope), list(frames)
    errors: list[str] = []
    for note in board.get_many(named_notes(spec)):
        if not in_scope(note, wanted):
            errors.append(f"note {note.id} is not about {wanted[0]}:{wanted[1]}")  # type: ignore[index]
        elif as_of and note.valid_from[: len(as_of)] > as_of:
            errors.append(f"note {note.id} is from {note.valid_from[:10]}, after the cutoff {as_of}")
    graph_frames = {(f.type, f.label): f for f in frames if f.key_frame}
    for path, block in _blocks(spec.get("blocks") if isinstance(spec, dict) else None, "blocks"):
        name = block.get("component")
        if (wanted or as_of) and name == "AdrTimeline" and not (isinstance(block.get("notes"), list) and block["notes"]):
            errors.append(f"{path}: AdrTimeline needs decision note ids for a scope or cutoff")
        if as_of and isinstance(name, str) and name in _GRAPH_PROPS:
            prop = _GRAPH_PROPS[name]
            label = block.get(prop)
            frame = graph_frames.get((prop, label)) if isinstance(label, str) else None
            date = frame.date if frame else None
            if date is None:
                errors.append(f"{path}: {name} needs a {'pair' if name == 'DiffGraph' else 'snapshot'} that ends "
                              f"at the cutoff {as_of} or before, its default is the latest")
            elif date[: len(as_of)] > as_of:
                errors.append(f"{path}: {label} is from {date[:10]}, after the cutoff {as_of}")
        if wanted and wanted[0] == "module":
            if name == "GraphFocus" and block.get("module") != wanted[1]:
                errors.append(f"{path}: the question is about the module {wanted[1]}, not {block.get('module')}")
            elif name == "ModuleMap" and block.get("highlight") != [wanted[1]]:
                errors.append(f"{path}: ModuleMap must highlight only the module {wanted[1]} of the question")
            elif name == "DiffGraph":
                errors.append(f"{path}: DiffGraph shows every module, the question is about {wanted[1]} only")
    return errors


_GRAPH_PROPS = {"ModuleMap": "snapshot", "GraphFocus": "snapshot", "DiffGraph": "pair"}


def graph_frame_keys(frames: Iterable[Frame]) -> dict[str, str]:
    """The key frame behind each graph label."""
    return {f"{f.type}:{f.label}": f.key for f in frames if f.key_frame and f.type in ("snapshot", "pair")}


def named_graph_frames(spec: dict[str, Any], frames: dict[str, str]) -> dict[str, str | None]:
    """The key frames which the explicitly named graphs resolve to."""
    bindings = {}
    for _, block in _blocks(spec.get("blocks"), "blocks"):
        name = block.get("component")
        prop = _GRAPH_PROPS.get(name) if isinstance(name, str) else None
        label = block.get(prop) if prop else None
        if isinstance(label, str):
            ref = f"{prop}:{label}"
            bindings[ref] = frames.get(ref)
    return bindings


def _blocks(blocks: Any, path: str) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every block of a spec with its path, nested ones too."""
    for index, block in enumerate(blocks if isinstance(blocks, list) else []):
        if not isinstance(block, dict):
            continue
        here = f"{path}[{index}]"
        yield here, block
        yield from _blocks(block.get("blocks"), f"{here}.blocks")
        for number, tab in enumerate(block.get("tabs") if isinstance(block.get("tabs"), list) else []):
            if isinstance(tab, dict):
                yield from _blocks(tab.get("blocks"), f"{here}.tabs[{number}].blocks")


class _Check:
    def __init__(self, board: Any, frames: list[Frame] | None, context: list[Note] | None = None):
        self.board, self.frames, self.context = board, frames, context or []
        self.current = CurrentNotes(board)
        self.errors: list[str] = []

    def error(self, path: str, message: str) -> None:
        self.errors.append(f"{path}: {message}")

    def heading(self, text: str, blocks: Any, path: str) -> None:
        """A title or tab title may state only what the notes below it, or the context, contain."""
        ids = list(dict.fromkeys(_walk_ids(blocks)))
        reason = check_text(text, self.board.get_many(ids), self.context)
        if reason:
            self.error(path, reason)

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
            ids = [i for i in listed if isinstance(i, str)] if isinstance(listed, list) else []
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
                self.heading(tab["title"], tab["blocks"], f"{path}[{index}].title")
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
        elif self.frames is not None and not any(f.type == frame_type and f.label == value and f.key_frame
                                                 for f in self.frames):
            # the dashboard draws graphs only for key snapshots and key pairs (docs/adr/0183)
            keys = [f.label for f in self.frames if f.type == frame_type and f.key_frame]
            self.error(path, f"{value} is a light {frame_type} without a graph, use one of: {', '.join(keys)}")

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
            elif field == "id":  # selects one note: it must exist and be current, like a note prop
                self.note(value, kind, f"{path}.where.id")
            elif isinstance(value, str) and isinstance(field, str) and field not in ("subject", "subject.ref"):
                # a text value that no note of the kind has is a guess ("category": "hotspot"), and the block
                # would show an empty table. A number or a subject may well match nothing (docs/adr/0245)
                seen = {str(v) for n in self.current.of_kind(kind) for v in _listed(field_value(n, field))}
                if seen and value not in seen:
                    values = ", ".join(sorted(seen)[:8]) + (", ..." if len(seen) > 8 else "")
                    self.error(f"{path}.where", f"no {kind} note has {field} = {value!r}; its values are: {values}")
        for bound in ("from", "to"):
            if bound not in query:
                continue
            value = query[bound]
            try:
                if not isinstance(value, str) or not _DATE.fullmatch(value):
                    raise ValueError
                upper_bound(value)
            except ValueError:
                self.error(f"{path}.{bound}", "must be a valid YYYY-MM-DD or YYYY-MM-DDTHH:MM:SSZ")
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
