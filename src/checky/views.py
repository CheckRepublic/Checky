"""View specs: the catalogue of components, the check of a spec, and the board query.

A view spec says which components show which notes and which queries. It never holds a
number, a graph or code itself: the dashboard fetches those from the board. So a view
cannot state a wrong fact, only choose badly.

docs/views.md is the reference. The dashboard implements the same queries in TypeScript.
"""

from __future__ import annotations

import dataclasses
import functools
import inspect
import re
import typing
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
# Who asked what and what was answered (docs/adr/0228): no view built by a model may read these kinds, so a
# typed question of one login never reaches the prompt of another login's question (docs/adr/0298).
PRIVATE_KINDS = frozenset({"question", "answer", "persona"})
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
                      "fewer", "faster", "slower", "longer", "shorter", "that", "what", "its", "their", "a", "an"))
_FREQUENCY = frozenset(("per", "each", "every", "in", "at", "on", "over", "during", "since", "before",
                        "after", "across", "within", "between", "by", "and", "or", "from", "to",
                        "for", "so", "until", "while", "when", "out", "of"))
_ADVERBS = frozenset(("altogether", "overall", "already", "now", "today", "since", "so", "total", "again", "too",
                      "alone", "together", "then", "there", "here", "still", "yet", "ago"))
_AS_COMPARE = frozenset(("many", "much", "often", "large", "big", "high", "long", "fast", "slow", "few", "little",
                         "frequently", "likely", "complex", "deep", "wide", "old", "costly", "expensive", "heavy"))
_POINTING = frozenset(("previous", "last", "next", "same", "following", "first", "whole", "entire", "single",
                       "preceding", "prior"))
# Words of a period: "22 times a day" and "22 times the previous day" count, "22 times the median" compares
_PERIOD = frozenset(("day", "days", "week", "weeks", "month", "months", "year", "years", "hour", "hours", "minute",
                     "minutes", "quarter", "quarters", "night", "morning", "evening", "sprint", "release", "run",
                     "build", "deploy", "time"))


def _times_unit(text: str, end: int) -> str | None:
    """The unit of "N times" after the digits ending at ``end``, or None when no "times" follows.

    "x" before a comparison ("the median", "as many", "a typical module"), "" for a count (the end of a clause,
    a word of frequency, or a period within the next words: "a day", "the previous day"), else "times"."""
    found = re.match(r"[ \u00a0]times\b((?:[ \u00a0]+[A-Za-z']+){0,3})", text[end:], re.IGNORECASE)
    if not found:
        return None
    following = [w.lower().removesuffix("'s") for w in found.group(1).split()]
    if not following or following[0] in _FREQUENCY:
        return ""
    if following[0] == "as" and not (following[1:2] and following[1] in _AS_COMPARE) and "as" not in following[2:3]:
        return ""  # "22 times as the queue grew": "as" starts a clause of time
    if following[0] in _COMPARE:
        # "a day", "the previous day": a period right after the article, or after a word that points at one
        period = following[1:2] and following[1] in _PERIOD or (
            following[1:2] and following[1] in _POINTING and following[2:3] and following[2] in _PERIOD)
        return "" if period else "x"
    if following[0].endswith("ly") or following[0] in _ADVERBS:
        return ""  # "changed 29 times recently"
    return "times"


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
_DIRECTION = re.compile(rf"\b(?:({_RISE})|({_FALL}))\s+(?:\w+ly\s+)?by\s+{_APPROX}$|\ba[n]?\s+(?:(rise|increase|gain|growth)|"
                        rf"(drop|fall|decline|decrease|reduction|loss))\s+of\s+{_APPROX}$", re.IGNORECASE)
# "fell 38%", "rose 5 percent": a verb of direction directly before a percentage
_DIRECTION_SHORT = re.compile(rf"\b(?:({_RISE})|({_FALL}))\s+{_APPROX}$", re.IGNORECASE)
# "rose from 32 to 20": a verb of change directly before "from"
_CHANGE_VERB = re.compile(rf"\b(?:({_RISE})|({_FALL}|cut)|went|moved|changed|shifted|goes|go|grown)\s+(?:\w+ly\s+)?$",
                          re.IGNORECASE)
# Words of a clause that name no measure
_STOP = frozenset((
    "the", "a", "an", "of", "in", "at", "on", "for", "to", "from", "between", "and", "or", "its", "their", "this",
    "that", "these", "those", "number", "count", "total", "amount", "it", "they", "there", "which", "while", "since",
    "by", "with", "as", "has", "have", "had", "overall", "repo", "repository", "so", "then", "also", "both", "all",
    "is", "was", "were", "are", "been", "be", "here", "now", "over", "time", "period", "head", "snapshot", "saw",
    "we", "our", "you", "your", "much", "many", "some", "who", "what", "where", "how", "measured", "value",
    "however", "though", "also", "still", "only", "just", "even", "sharply", "slightly", "strongly", "clearly"))
_PREPOSITIONS = frozenset(("of", "between", "in", "at", "for", "from", "across", "inside", "within", "among", "into"))
# The words that name a metric of Checky (kinds/stage2.py, MetricValue), by the name after its scope. Each set is
# one word the text must use. A metric that is not listed needs every word of its name.
_METRIC_WORDS: dict[str, tuple[frozenset[str], ...]] = {
    "fan_in": (frozenset(("fanin", "incoming", "dependent")),),
    "fan_out": (frozenset(("fanout", "outgoing")),),
    "instability": (frozenset(("instability", "unstable", "stability")),),
    "loc": (frozenset(("loc", "line", "code", "codebase")),),
    "files": (frozenset(("file",)),),
    "in_cycle": (frozenset(("cycle",)),),
    "complexity": (frozenset(("complexity", "decision")),),
    "churn_12m": (frozenset(("churn",)),),
    "modules": (frozenset(("module",)),),
    "module_edges": (frozenset(("edge", "dependency")),),
    "cross_module_refs": (frozenset(("reference", "ref", "import", "coupling")),),
    "cycle_count": (frozenset(("cycle",)),),
    "file_cycle_count": (frozenset(("file",)), frozenset(("cycle",))),
    "resolution_rate": (frozenset(("resolution",)),),
}
# The counted thing of a metric: "23" of repo.module_edges is 23 edges, not 23 modules
_METRIC_NOUN = {"fan_in": "module", "fan_out": "module", "loc": "line", "files": "file", "churn_12m": "commit",
                "modules": "module", "module_edges": "edge", "cross_module_refs": "reference", "cycle_count": "cycle",
                "file_cycle_count": "cycle"}


def _stem(word: str) -> str:
    word = word.lower()
    if word in ("prs", "pr"):
        return "pr"
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("sses") or word.endswith("xes"):
        return word[:-2]
    return word[:-1] if word.endswith("s") and not word.endswith("ss") and len(word) > 3 else word


def _tokens(text: str) -> list[str]:
    """The words of a text in one form: "fan-in", "fan in" and "fan_in" are "fanin"; "Module edges" are
    "module", "edge"."""
    text = re.sub(r"\bfan[-_ ]?(in|out)\b", r"fan\1", text, flags=re.IGNORECASE).replace("_", " ")
    return [_stem(word) for word in re.findall(r"[A-Za-z]+", text)]


def _words(text: str) -> set[str]:
    return {w for w in _tokens(text) if w not in _STOP and len(w) > 1}


def _metric_groups(metric: str) -> tuple[frozenset[str], ...]:
    name = metric.split(".")[-1]
    return _METRIC_WORDS.get(name) or tuple(frozenset((w,)) for w in _words(name))


@dataclass(frozen=True)
class _Change:
    """A change that a note records: its size and unit, the metric it belongs to (the word sets of the metric, or
    empty), the subjects of its note, the words of the measurement it belongs to (its sentence, or the key of a
    payload pair: "commits" of "commits_before"), and its values before and after, if it has them."""

    value: float
    unit: str
    metric: tuple[frozenset[str], ...]
    subjects: frozenset[str]
    words: frozenset[str]
    pair: tuple[float, str, float, str] | None = None
    keyed: bool = False  # a pair under keys that name its measurement ("commits_before")
    edge: tuple[str, str] | None = None  # the dependency a drift item measures, from src to dst


def _decimals(text: str, start: int) -> tuple[int, int]:
    """The decimal places of the two values of the "from A to B" at ``start``."""
    found = re.search(r"from\s+\S*?([-+]?\d[\d,]*(?:\.(\d+))?)\S*\s+(?:[A-Za-z%]+\s+)?to\s+\D{0,4}\d[\d,]*(?:\.(\d+))?",
                      text[start:])
    return (len(found.group(2) or ""), len(found.group(3) or "")) if found else (6, 6)


def _from_to(text: str) -> list[tuple[int, float, str, float, str, str]]:
    """Every "from A to B" of a text: position, the two values with their units, and the direction a verb right
    before "from" states ("rise", "fall", "" for "went" and the like, "-" when no verb of change stands there)."""
    found = []
    quantities = _quantities(text)
    for (start, a, unit_a, end), (next_start, b, unit_b, _) in zip(quantities, quantities[1:], strict=False):
        before = re.search(rf"\bfrom\s+{_APPROX}$", text[max(0, start - 30):start], re.IGNORECASE)
        # between the two quantities only a unit word and "to": a sign or a currency belongs to the second one
        between = re.fullmatch(r"\s*(?:[A-Za-z%]+\s+)?to\s+", text[end:next_start])
        if not before or not between:
            continue
        at = max(0, start - 30) + before.start()
        verb = _CHANGE_VERB.search(text[max(0, at - 30):at])
        direction = "-" if not verb else "rise" if verb.group(1) else "fall" if verb.group(2) else ""
        found.append((at if not verb else max(0, at - 30) + verb.start(), float(a), unit_a, float(b), unit_b, direction))
    return found


_GENERIC_KEYS = frozenset(("weight", "value", "count", "score", "share", "level", "size", "total", "amount"))


def _before_after(holder: dict[str, Any]) -> list[tuple[str, float, float]]:
    """The values before and after that a payload holds, with the words of their key: "before"/"after" (no
    words), and "<x>_before"/"<x>_after" or "before_<x>"/"after_<x>" ("weight_before": 262, "weight_after": 268)."""
    def number(value: Any) -> bool:
        return isinstance(value, int | float) and not isinstance(value, bool)

    found = []
    for key, value in holder.items():
        parts = key.split("_")
        if not number(value) or "before" not in parts:
            continue
        partner = "_".join("after" if part == "before" else part for part in parts)
        if number(holder.get(partner)):
            found.append((" ".join(p for p in parts if p != "before"), float(value), float(holder[partner])))
    return found


def _changes(notes: Iterable[Note]) -> list[_Change]:
    """Every recorded change of the notes. A note that names its metric (payload "metric", also inside "measures")
    binds the changes of its own measurement to that metric and its subjects. A pair under keys of their own
    ("commits_before") belongs to the words of its key, and a quantity with a sign or a change from A to B in a
    sentence to the words of that sentence."""
    found: list[_Change] = []
    for note in notes:
        first = len(found)
        text = note_text(note)
        measures = note.payload.get("measures") if isinstance(note.payload.get("measures"), dict) else {}
        metric = note.payload.get("metric") or measures.get("metric")
        groups = _metric_groups(metric) if isinstance(metric, str) and metric else ()
        subjects = frozenset(str(s.get("ref", "")).lower() for s in note.subject)
        unit = _unit(str(note.payload.get("unit") or ""), attached=False)
        # a dependency that a drift item adds or removes has no value on the other side: it is 0 there
        edge = {"edge_removed": ("weight_before", "weight_after"), "new_usage": ("weight_after", "weight_before")}
        held, missing = edge.get(str(note.payload.get("type")), ("", ""))
        if held in measures and missing not in measures:
            measures = {**measures, missing: 0}
        for holder in (note.payload, measures):
            for key, a, b in _before_after(holder):
                own = groups if not key else ()  # "before"/"after" is the measurement of the note's metric
                # a key that names its measurement ("commits_before") keeps to it; a generic one ("weight") is
                # the measurement the summary of the note names
                specific = bool(_words(key) - _GENERIC_KEYS)
                said = key if specific else f"{key} {note.summary}"
                found.append(_Change(b - a, unit, own, subjects, frozenset(_words(said or text)), (a, unit, b, unit),
                                     keyed=specific))
        for sentence in re.split(r"(?<=[.;!?])\s+|\n", text):
            words = frozenset(_words(sentence))
            for _, value, unit_of, _ in _quantities(sentence):
                if value[0] in "+-":
                    found.append(_Change(float(value), unit_of, groups, subjects, words))
            for _, a, ua, b, ub, said in _from_to(sentence):
                if said != "-":  # "rose from 6 to 11"; "lines from 120 to 134" is a range, not a change
                    found.append(_Change(b - a if ua == ub else float("nan"), ua, groups, subjects, words, (a, ua, b, ub)))
        for value in _DELTA.findall(text):
            found.append(_Change(float(value), "", groups, subjects, frozenset(_words(text))))
        if isinstance(measures.get("src"), str) and isinstance(measures.get("dst"), str):
            edge = (measures["src"].lower(), measures["dst"].lower())
            found[first:] = [dataclasses.replace(c, edge=edge) for c in found[first:]]
    return found


def _measure(text: str, start: int, end: int, noun_form: bool) -> tuple[set[str], list[str], int, str]:
    """The measure a statement of change names: the words of its clause, its tokens in order, how many of them
    come before the first preposition (the head part), and the clause in lower case. The clause is the text
    before the statement ("Module edges rose by 14"), or for "a rise of 14 in module edges" the words after the
    number."""
    if noun_form:
        after = re.match(r"\S*\s+(?:in|of)\s+([^.;:!?,]*)", text[end:])
        clause = after.group(1) if after else ""
    else:
        before = text[:start]
        # " and its", " and the" start a new clause; "Between 2026-04 and pre-13013" does not
        cut = max(before.rfind(sign) for sign in (". ", ";", ": ", "!", "?", "\n", " while ", " but ", ", and ",
                                                  " and its ", " and the ", " and their ", " and his ", " and her "))
        clause = before[cut + 1:] if cut >= 0 else before
    tokens = _tokens(clause)
    head = next((i for i, t in enumerate(tokens) if t in _PREPOSITIONS and i), len(tokens))
    return {t for t in tokens if t not in _STOP and len(t) > 1}, tokens, head, clause.lower()


def _scope(clause: str, modules: set[str]) -> list[str]:
    """The modules and other units a clause names: the names of modules of the notes, as whole names, every
    name with a hyphen ("client-shared"), and the word after "of" that names no measure ("Fan-in of lecture"), in
    the order they stand. Frame labels ("pre-13013", "2026-04") are no names."""
    text = re.sub(r"\b[\w]+-\d[\w.-]*|\b\d[\w.:-]*", " ", clause)
    text = re.sub(r"\bfan[-_ ](in|out)\b", r"fan\1", text)
    found: list[tuple[int, str]] = []
    for module in modules:
        for hit in re.finditer(rf"(?<![\w-]){re.escape(module)}(?![\w-])", text):
            found.append((hit.start(), module))
    for hit in re.finditer(r"(?<![\w-])([a-z][a-z0-9]*(?:-[a-z0-9]+)+)(?![\w-])", text):
        found.append((hit.start(), hit.group(1)))
    of_names = [(hit.start(1), hit.group(1)) for hit in re.finditer(r"\bof\s+(?:the\s+)?([a-z][\w-]*)", text)]
    owners = [(hit.start(1), hit.group(1)) for hit in re.finditer(r"\b([a-z][\w-]*)'s\b", text)]  # "lecture's"
    for start, word in of_names + owners:
        if _stem(word) not in _STOP and not any(_stem(word) in group for groups in _METRIC_WORDS.values()
                                                for group in groups) and _stem(word) not in _GENERIC_SCOPE:
            found.append((start, word))
    return list(dict.fromkeys(name for _, name in sorted(found)))


# Words that say where without naming a unit: "module edges", "production code"
_GENERIC_SCOPE = frozenset(("module", "repo", "repository", "code", "production", "project", "system", "app",
                            "application", "whole", "codebase", "file", "line", "class", "package"))


def _direction_of(clause: str) -> tuple[str, str] | None:
    """The dependency a clause states with "from" and "to", in either order: (source, target)."""
    name = r"([a-z][\w-]*)"
    forward = re.search(rf"\bfrom\s+{name}\s+to\s+{name}", clause)
    if forward:
        return forward.group(1), forward.group(2)
    backward = re.search(rf"\bto\s+{name}\s+from\s+{name}", clause)
    return (backward.group(2), backward.group(1)) if backward else None


def _claimed_metric(tokens: list[str], head: int, words: set[str]) -> str | None:
    """The metric of Checky a clause names, if any: of the metrics whose word sets all have a word of the clause,
    the one whose word stands last in the head part, then the one with more word sets ("File cycles" is
    file_cycle_count, not cycle_count; "Module edges" is module_edges, not modules)."""
    def rank(groups: tuple[frozenset[str], ...]) -> tuple[int, int]:
        hits = [i for i, t in enumerate(tokens) if any(t in group for group in groups)]
        return max((i + (len(tokens) if i < head else 0) for i in hits), default=-1), len(groups)

    named = [(rank(groups), name) for name, groups in _METRIC_WORDS.items() if all(group & words for group in groups)]
    # "outgoing dependencies" are the fan-out of a module, not the module edges of the repository
    fan = [entry for entry in named if entry[1] in ("fan_in", "fan_out")]
    return max(fan or named)[1] if named else None


def _bound(changes: list[_Change], measure: tuple[set[str], list[str], int, str],
           modules: set[str]) -> list[_Change] | None:
    """The changes of the measure a clause names.

    The clause names a metric of Checky ("File cycles", "Fan-in"): only the changes of that metric count. It
    names modules or a dependency ("client-shared", "Fan-in of lecture", "from client-a to client-b"): only the
    changes of notes about them count, a dependency in its direction. A change without a metric belongs to the
    clause whose words its measurement shares most. All changes for a clause that names nothing ("It rose by
    14"); None when it names a measure that no note records a change of."""
    words, tokens, head, clause = measure
    if not words:
        return changes
    clause = clause.replace("`", "")  # a module name in back-ticks is the same name
    scope = _scope(clause, modules)
    named = words - {w for m in scope for w in _words(m)} or words

    stated = _direction_of(clause)

    def about(change: _Change) -> bool:
        if stated and change.edge:
            return change.edge == stated  # "from a to b" and "to b from a" name exactly this dependency
        if change.edge and change.edge[0] in scope and change.edge[1] in scope:
            return scope.index(change.edge[0]) < scope.index(change.edge[1])  # the order of the names
        return all(name in change.subjects or (change.edge and name in change.edge)
                   or (not change.edge and _words(name) <= change.words) for name in scope)

    metric = _claimed_metric(tokens, head, named)
    if metric is not None:
        groups = _METRIC_WORDS[metric]
        found = [c for c in changes if c.metric == groups and about(c)]
        if found:
            return found
        changes = [c for c in changes if not c.metric]  # the change of another metric never vouches for it
    keyed = [c for c in changes if c.keyed and c.words and c.words <= named and about(c)]
    if keyed:
        return keyed  # "its commits rose from 1 to 8": the pair under "commits_before" and "commits_after"
    scores = [len(named & c.words) if about(c) else 0 for c in changes]
    top = max(scores, default=0)
    return [c for c, score in zip(changes, scores, strict=True) if score == top] if top else None


def _same_pair(claim: tuple[float, str, float, str], pairs: Iterable[tuple[float, str, float, str]],
               decimals: tuple[int, int]) -> bool:
    """True when a note records the claimed values before and after, rounded as the text writes them: "0.999" is
    the recorded 0.99874."""
    first, unit_a, last, unit_b = claim
    return any(unit_a == ua and unit_b == ub and round(a, decimals[0]) == first and round(b, decimals[1]) == last
               for a, ua, b, ub in pairs)


def direction_problem(text: str, notes: Iterable[Note]) -> str | None:
    """A text that states a change needs one change of that size and direction in its notes, of the measure it names.

    The forms read: "rose by N", "fell by N", "a rise of N", "a drop of N", a verb of direction before a
    percentage ("fell 38%"), and "rose from A to B". A change is what a note records with a sign: the payload
    field ``delta``, every quantity written with "+" or "-" ("-38%"), and values before and after with their
    units. A value before or after a change is no change: "20" in "fell from 32 to 20" does not vouch for "by 20".
    The clause names the measure ("Module edges rose by 14"), and only the changes of that metric count, so the
    change of the files does not vouch for the edges and fan-in not for fan-out. When the notes hold a rise and a
    fall of the same size of that measure, the sentence could mean either, and it is refused too (docs/adr/0222,
    0245)."""
    notes = list(notes)
    changes = _changes(notes)
    modules = {str(s.get("ref", "")).lower() for n in notes for s in n.subject if s.get("type") == "module"}
    for start, number, unit, end in _quantities(text):
        window = text[max(0, start - 60):start]
        said = _DIRECTION.search(window) or (_DIRECTION_SHORT.search(window) if unit == "%" else None)
        value = abs(float(number))  # the word states the direction, also before a number with a sign ("by +20")
        if not said or not value:
            continue
        noun_form = bool(said.lastindex and said.lastindex >= 3)
        rises = bool(said.group(1) or (noun_form and said.group(3)))
        stated = f"{number.lstrip('+-')}{unit}"
        bound = _bound(changes, _measure(text, max(0, start - 60) + said.start(), end, noun_form), modules)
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
    for start, first, unit_a, last, unit_b, direction in _from_to(text):
        if direction == "-":
            continue  # no verb of change: "from 2025 to 2026" may be a period
        said = f"{first:g}{unit_a} to {last:g}{unit_b}"
        if (direction == "rise" and last < first) or (direction == "fall" and last > first):
            return f"states a {direction} from {said}, which is the other direction"
        bound = _bound(changes, _measure(text, start, start, False), modules)
        decimals = _decimals(text, start)
        if not _same_pair((first, unit_a, last, unit_b), [c.pair for c in bound or [] if c.pair], decimals):
            return (f"states a change from {said}, and no listed note records these values before and after for "
                    "that measure")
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
    "rows": "field that holds a list or an object",
    "field_or_fields": "field | [field]",
    "prepare": "{filter?, derive?, group?, sort?, limit?}",
    "show": '{field: "bar" | "badge" | "delta"}',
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
    "Table": Component(
        "One row per note of the query. With rows (a list or object inside the payload, for example "
        '"signals" or "mix.rows"): one row per entry of it, and columns name fields of an entry. '
        "show: how a column is drawn: \"bar\" a bar beside the number, sized against the largest of the "
        "column; \"badge\" a pill for a word of few values; \"delta\" a number with its sign and an arrow. "
        "title: a short heading in plain words.",
        {"query": Prop("query"), "columns": Prop("fields"), "rows": Prop("rows", required=False),
         "prepare": Prop("prepare", required=False), "show": Prop("show", required=False),
         "title": Prop("text", required=False)},
    ),
    "Chart": Component(
        "A line or bar chart over the notes of the query. With rows: one mark per entry of that list, and x, y "
        "and color name fields of an entry. y may be a list of fields: then every field gets a small chart of "
        "its own, side by side. title: a short heading in plain words.",
        {"query": Prop("query"), "mark": Prop("mark"), "x": Prop("field"), "y": Prop("field_or_fields"),
         "color": Prop("field", required=False), "rows": Prop("rows", required=False),
         "prepare": Prop("prepare", required=False), "title": Prop("text", required=False)},
    ),
    "Cards": Component(
        "A row of tiles, one per note of the query or, with rows, one per entry of that list: label (a short name of a few words, never a summary), "
        "value? (the number or the word that stands large), compare? (the number the value is set against, "
        "a baseline or a before: the tile shows the change) and text? (one sentence below). For a handful of "
        "things, from two to eight; one number alone belongs in the Text. title: a short heading in plain words.",
        {"query": Prop("query"), "label": Prop("field"), "value": Prop("field", required=False),
         "compare": Prop("field", required=False), "text": Prop("field", required=False),
         "rows": Prop("rows", required=False), "prepare": Prop("prepare", required=False),
         "title": Prop("text", required=False)},
    ),
    "Compare": Component(
        "Before and after, one line per note or per entry: label, then a track with the two numbers \"from\" and "
        "\"to\" as points and the change between them. For a baseline against the latest value, or one snapshot "
        "against another. At most twenty lines. title: a short heading in plain words.",
        {"query": Prop("query"), "label": Prop("field"), "from": Prop("field"), "to": Prop("field"),
         "rows": Prop("rows", required=False), "prepare": Prop("prepare", required=False),
         "title": Prop("text", required=False)},
    ),
    "Graph": Component(
        "The notes of the query as nodes and the relations between them as edges.", {"query": Prop("query")}
    ),
    "Timeline": Component(
        "The notes of the query on a time axis. The prop at names the field that holds the time.",
        {"query": Prop("query"), "at": Prop("field")},
    ),
    "Text": Component(
        "A short text. It may only name numbers that occur in the notes it lists. A blank line starts a new "
        "paragraph, lines that start with \"- \" are a list, and **two stars** mark the few words that matter.",
        {"text": Prop("text"), "notes": Prop("notes", required=False)},
    ),
    "Stack": Component("Blocks below each other.", {"blocks": Prop("blocks")}),
    "Columns": Component("Two or three small blocks side by side, for example Cards beside a Chart.",
                         {"blocks": Prop("blocks")}),
    "Section": Component("A heading in plain words above blocks that belong together.",
                         {"title": Prop("text"), "blocks": Prop("blocks")}),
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


PREPARE_GRAMMAR = """\
prepare = {"filter"?: {field: value}, "derive"?: [{"name": new field, "op": op, "of": [field, field]}],
           "group"?: {"by": field, "agg": [{"name": new field, "op": agg, "field"?: field}]},
           "sort"?: {"by": field, "dir"?: "asc" | "desc"}, "limit"?: n}
The dashboard runs these steps on the rows of the block, in this order: filter, derive, group, sort, limit.
So you prepare the data and every number is still computed from the board.
- filter: keep the rows where every entry matches. The value is text, a number, true or false (equal), a list
  (one of them) or {"gt" | "gte" | "lt" | "lte" | "ne": number}.
- derive: a new field per row from two fields a and b: "diff" a - b, "ratio" a / b, "pct_change" (a - b) / b
  (the change of a against b, shown as a signed percentage), "sum" a + b.
- group: one row per value of "by". agg: "count" (no field), "sum", "mean", "median", "min", "max" of a field.
  After a group the rows have only "by" and the new fields.
- sort, limit: order the rows and keep the first n. Use them: the most important row comes first.
A new field can be used like any field of the row: as a column, as y, as value."""
DERIVE_OPS = ("diff", "ratio", "pct_change", "sum")
AGG_OPS = ("count", "sum", "mean", "median", "min", "max")
SHOW_AS = ("bar", "badge", "delta")
_FILTER_OPS = ("gt", "gte", "lt", "lte", "ne")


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
        if spec.export and kind not in PRIVATE_KINDS
    )


class CurrentNotes:
    """Which notes are current, through the read-only lookups a thinker has.

    For every kind the current notes are what ``board.notes(kind)`` returns: the output of the
    selected run per thinker and frame. Events get no special treatment. Cached per kind.
    Whether one note is current is a look-up in the ids of the current runs: reading every note of its kind
    for that made a question wait seconds on a board with many answers.
    """

    def __init__(self, board: Any):
        self._board = board
        self._notes: dict[str, list[Note]] = {}

    def of_kind(self, kind: str) -> list[Note]:
        if kind not in self._notes:
            self._notes[kind] = self._board.notes(kind)
        return self._notes[kind]

    def __call__(self, note: Note) -> bool:
        return self._board.is_current(note.id)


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


def rows_of(payload: dict[str, Any], path: str) -> list[dict[str, Any]]:
    """The entries of a list or an object inside a payload, as rows (docs/adr/0345).

    An entry of a list is a row; a plain value becomes {"value": v}. An object gives one row per key:
    {"key": k, ...} with the fields of its value, or {"key": k, "value": v} for a plain value.
    """
    _, value = _payload_value(payload, path)
    if isinstance(value, list):
        return [v if isinstance(v, dict) else {"value": v} for v in value]
    if isinstance(value, dict):
        return [{"key": k, **v} if isinstance(v, dict) else {"key": k, "value": v} for k, v in value.items()]
    return []


def _nested(value: Any) -> bool:
    return isinstance(value, dict) or (isinstance(value, list) and any(isinstance(v, dict) for v in value))


@functools.cache
def _allowed(kind: str, field: str) -> tuple[str, ...]:
    """The values that the schema of a kind names for a field: a Literal, or the list in the comment of a text
    field ("verdict: str  # confirmed | disputed | needs_context"). A view may ask for one of them."""
    payload = kinds.get(kind).payload
    name = field.removeprefix("payload.")
    info = payload.model_fields.get(name)
    if info is None:
        return ()
    if typing.get_origin(info.annotation) is typing.Literal:
        return tuple(a for a in typing.get_args(info.annotation) if isinstance(a, str))
    try:
        source = inspect.getsource(payload)
    except (OSError, TypeError):
        return ()
    listed = re.search(rf"^\s*{re.escape(name)}: str\s*#\s*([\w.]+(?:\s*\|\s*[\w.]+)+)\s*$", source, re.MULTILINE)
    return tuple(v.strip() for v in listed.group(1).split("|")) if listed else ()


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
_NOUNS = frozenset(_stem(w) for w in _COUNTED if w not in ("others", "times", "days", "weeks", "months", "years")) | {"pr"}
_SAME_NOUN = {"dependency": "edge", "ref": "reference"}
_NOT_NOUN = frozenset(("and", "or", "but", "of", "in", "at", "to", "by", "from", "was", "were", "is", "are", "with"))
# Units of measure that a payload key names at its end: "duration_seconds", "size_bytes"
_KEY_UNITS = {"ms": "ms", "seconds": "s", "secs": "s", "minutes": "min", "hours": "h", "days": "d", "weeks": "w",
              "months": "mo", "years": "y", "pct": "%", "percent": "%", "usd": "USD", "eur": "EUR", "bytes": "B"}


def _noun(word: str) -> str:
    stem = _stem(word)
    return _SAME_NOUN.get(stem, stem)


def _noun_after(text: str, end: int) -> str:
    """The counted thing that a number names: the last of the counted nouns in a row within the next three words,
    so the head of a compound ("680 module edges" counts edges, "23 recently changed files" files). "PRs" and
    "pull requests" are "pr". "" when a word such as "and" or "of" comes first ("23 and files", "23 of the
    files")."""
    phrase = re.split(r"[.,;:!?()\n]", text[end:end + 60], maxsplit=1)[0]  # the words up to the end of the clause
    words = re.findall(r"[A-Za-z]+", phrase)[:4] if re.match(r"[ \u00a0]", text[end:end + 1]) else []
    found = ""
    for i, word in enumerate(words[:3]):
        lower = word.lower()
        if lower in _NOT_NOUN:
            break
        if lower == "pull" and i + 1 < len(words) and words[i + 1].lower().startswith("request"):
            return "pr"
        if _stem(word) in _NOUNS:
            found = _noun(word)
        elif found:
            break  # the compound ends: "23 files changed"
    return found


def _metric_noun(metric: Any) -> str:
    name = str(metric or "").split(".")[-1]
    if name in _METRIC_NOUN:
        return _METRIC_NOUN[name]
    tokens = [t for t in _tokens(name) if t in _NOUNS]
    return _noun(tokens[-1]) if tokens else ""


def _typed(notes: Iterable[Note]) -> dict[float, set[str]]:
    """For every number of the notes, the counted things it is written with: the head noun right after it, the
    last noun of the key of its payload field ("commits": 23, "file_edges": 11152 counts edges), the unit and the
    metric of a metric.value note, and the metric of the values before and after of a drift item."""
    typed: dict[float, set[str]] = {}
    for note in notes:
        text = note_text(note)
        for _, value, _, end in _quantities(text):
            noun = _noun_after(text, end)
            line = text[:end].rsplit("\n", 1)[-1]
            key = re.fullmatch(r"([\w.]+):[-+]?[\d.]+", line + text[end:].split("\n", 1)[0])
            names = {noun} if noun else set()
            if key:
                tokens = [t for t in _tokens(key.group(1)) if t in _NOUNS]
                names |= {_noun(tokens[-1])} if tokens else set()
            typed.setdefault(abs(float(value)), set()).update(names)
        measures = note.payload.get("measures") if isinstance(note.payload.get("measures"), dict) else {}
        metric_noun = _metric_noun(note.payload.get("metric") or measures.get("metric"))
        value, unit = note.payload.get("value"), note.payload.get("unit")
        if isinstance(value, int | float) and not isinstance(value, bool) and note.payload.get("scope") != "file_table":
            unit_noun = _noun(str(unit)) if isinstance(unit, str) and _stem(unit) in _NOUNS else ""
            typed.setdefault(abs(float(value)), set()).update({n for n in (unit_noun or metric_noun,) if n})
        for _, a, b in _before_after(measures):
            for number in (a, b):
                typed.setdefault(abs(number), set()).update({metric_noun} if metric_noun else set())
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
            # "commits_last_30_days" counts commits in a window of days: a key with a window names no unit
            window = any(p.isdigit() or p in ("per", "last", "since", "window", "in") for p in parts)
            if len(parts) > 1 and not window and parts[-1] in _KEY_UNITS:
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
            # a number that the notes hold only as other things: "23 files" for "23 commits". A number the notes
            # hold without a thing says nothing about it, so it passes
            if things and noun not in things:
                return f"states {number} as {noun}, and the listed notes hold {number} as {', '.join(sorted(things))}"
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
        rows = block.get("rows") if "rows" in component.props else None
        rows = rows if isinstance(rows, str) and rows else None

        def source(field: Any, where: str) -> None:
            """A field of the rows before the steps of prepare: of an entry of the list, or of the note."""
            if rows:
                self.row_field(field, kind, rows, where)  # type: ignore[arg-type]
            else:
                self.field(field, kind, where)
                self.single(field, kind, where)  # type: ignore[arg-type]

        made, grouped = (self.prepare(block["prepare"], f"{path}.prepare", source) if kind is not None
                         and "prepare" in component.props and "prepare" in block else (set(), None))
        for name, prop in component.props.items():
            if name not in block:
                if prop.required:
                    self.error(path, f"{block['component']} needs the prop {name}")
            elif prop.type == "rows":
                self.rows(block[name], kind, f"{path}.{name}")
            elif prop.type == "prepare":
                continue  # checked above, before the fields that may name what it makes
            elif prop.type == "show":
                self.show(block[name], block.get("columns"), f"{path}.{name}")
            elif prop.type in ("field", "fields", "field_or_fields") and "rows" in component.props and kind is not None:
                value = block[name]
                for field in value if isinstance(value, list) else [value]:
                    if not isinstance(field, str) or not field:
                        self.error(f"{path}.{name}", "a field is a text")
                    elif grouped is not None:
                        if field not in grouped:
                            self.error(f"{path}.{name}", f"after the group the rows have only: {', '.join(sorted(grouped))}")
                    elif field not in made:
                        source(field, f"{path}.{name}")
            elif prop.type != "query":
                self.prop(block[name], prop, f"{path}.{name}", depth, kind)
        if isinstance(block.get("title"), str) and "title" in component.props:
            if "query" in component.props:
                self.heading(block["title"], [block], f"{path}.title")
            elif "blocks" in component.props:  # a Section: its heading rests on the notes below it
                self.heading(block["title"], block.get("blocks"), f"{path}.title")
        if isinstance(block.get("text"), str) and "text" in component.props and component.props["text"].type == "text":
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
        if kind in PRIVATE_KINDS:
            self.error(path, f"kind {kind} holds what readers asked, so a view cannot query it")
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
                # a text value that no note of the kind has, and that its schema does not name, is a guess
                # ("category": "hotspot"): the block would show an empty table. A number or a subject may well
                # match nothing (docs/adr/0245)
                notes = self.current.of_kind(kind)
                if not any(_matches(field_value(n, field), value) for n in notes) and value not in _allowed(kind, field):
                    seen = sorted({str(v) for n in notes for v in _listed(field_value(n, field))})
                    values = ", ".join(seen[:8]) + (", ..." if len(seen) > 8 else "") if seen else "none"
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

    def prepare(self, value: Any, path: str, source: Any) -> tuple[set[str], set[str] | None]:
        """Check the steps of a prepare. Returns the fields it makes, and the fields of the rows after a group
        (None without one)."""
        made: set[str] = set()
        if not isinstance(value, dict):
            self.error(path, "prepare is an object with filter, derive, group, sort and limit")
            return made, None
        for key in sorted(set(value) - {"filter", "derive", "group", "sort", "limit"}):
            self.error(path, f"prepare has no step {key}")
        flt = value.get("filter", {})
        if not isinstance(flt, dict):
            self.error(f"{path}.filter", "must be an object {field: value}")
            flt = {}
        for field, wanted in flt.items():
            source(field, f"{path}.filter")
            if isinstance(wanted, dict) and (not wanted or set(wanted) - set(_FILTER_OPS)):
                self.error(f"{path}.filter", f"a comparison of {field} uses one of: {', '.join(_FILTER_OPS)}")
        derive = value.get("derive", [])
        for index, step in enumerate(derive if isinstance(derive, list) else [None]):
            where = f"{path}.derive[{index}]"
            fields = step.get("of") if isinstance(step, dict) else None
            if (not isinstance(step, dict) or not isinstance(step.get("name"), str) or not step["name"]
                    or step.get("op") not in DERIVE_OPS or not isinstance(fields, list) or len(fields) != 2):
                self.error(where, f"a derived field is {{name, op, of: [field, field]}} with op one of: {', '.join(DERIVE_OPS)}")
                continue
            for field in fields:
                if not isinstance(field, str) or field not in made:
                    source(field, where)
            made.add(step["name"])
        grouped: set[str] | None = None
        group = value.get("group")
        if group is not None:
            aggs = group.get("agg", []) if isinstance(group, dict) else None
            if not isinstance(group, dict) or not isinstance(group.get("by"), str) or not isinstance(aggs, list):
                self.error(f"{path}.group", "a group is {by: field, agg: [{name, op, field?}]}")
            else:
                if group["by"] not in made:
                    source(group["by"], f"{path}.group.by")
                grouped = {group["by"]}
                for index, agg in enumerate(aggs):
                    where = f"{path}.group.agg[{index}]"
                    if (not isinstance(agg, dict) or not isinstance(agg.get("name"), str) or not agg["name"]
                            or agg.get("op") not in AGG_OPS or (agg["op"] != "count" and not isinstance(agg.get("field"), str))):
                        self.error(where, f"an aggregate is {{name, op, field}} with op one of: {', '.join(AGG_OPS)}")
                        continue
                    if agg["op"] != "count" and agg["field"] not in made:
                        source(agg["field"], where)
                    grouped.add(agg["name"])
        sort = value.get("sort")
        if sort is not None:
            if not isinstance(sort, dict) or not isinstance(sort.get("by"), str) or sort.get("dir", "asc") not in ("asc", "desc"):
                self.error(f"{path}.sort", 'a sort is {by: field, dir?: "asc" | "desc"}')
            elif grouped is not None:
                if sort["by"] not in grouped:
                    self.error(f"{path}.sort", f"after the group the rows have only: {', '.join(sorted(grouped))}")
            elif sort["by"] not in made:
                source(sort["by"], f"{path}.sort")
        limit = value.get("limit", 1)
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            self.error(f"{path}.limit", "must be a whole number from 1")
        return made, grouped

    def show(self, value: Any, columns: Any, path: str) -> None:
        if not isinstance(value, dict):
            self.error(path, f"show is an object {{field: one of {', '.join(SHOW_AS)}}}")
            return
        for field, how in value.items():
            if not isinstance(how, str) or how not in SHOW_AS:
                self.error(path, f"{field} is shown as one of: {', '.join(SHOW_AS)}")
            elif isinstance(columns, list) and field not in columns:
                self.error(path, f"{field} is not one of the columns")

    def _sample(self, kind: str) -> list[Note]:
        return self.current.of_kind(kind)[-40:]

    def rows(self, value: Any, kind: str | None, path: str) -> None:
        """The prop rows names a list or an object that a current note of the kind holds."""
        if not isinstance(value, str) or not value:
            self.error(path, "rows is the name of a payload field that holds a list")
        elif kind is not None and not any(rows_of(n.payload, value) for n in self._sample(kind)):
            self.error(path, f"{value} is not a list or an object in a current {kind} note")

    def row_field(self, field: Any, kind: str, rows: str, path: str) -> None:
        """With rows, a field is a field of an entry, and it holds one value."""
        if not isinstance(field, str) or not field:
            self.error(path, "a field is a text")
            return
        entries = [row for n in self._sample(kind) for row in rows_of(n.payload, rows)[:60]]
        if not entries:
            return  # the prop rows was refused already
        values = [_payload_value(row, field) for row in entries]
        if not any(found for found, _ in values):
            names = sorted({k for row in entries[:20] for k in row})
            self.error(path, f"{field} is not a field of an entry of {rows}; an entry has: {', '.join(names)}")
        elif any(_nested(v) for _, v in values):
            inner = next(v for _, v in values if _nested(v))
            keys = sorted(inner) if isinstance(inner, dict) else sorted({k for v in inner if isinstance(v, dict) for k in v})
            self.error(path, f"{field} of an entry of {rows} is not one value; name one with a dot, for example "
                             f"{field}.{keys[0] if keys else 'name'} (it has: {', '.join(keys[:12])})"
                       if isinstance(inner, dict) else
                       f"{field} of an entry of {rows} is a list again; use \"rows\": \"{rows}\" only for single values")

    def single(self, field: Any, kind: str, path: str) -> None:
        """A column, an axis or a colour shows one value per note: a list of entries or an object needs rows."""
        if not isinstance(field, str) or field in BASE_FIELDS:
            return
        for note in self._sample(kind):
            value = _payload_value(note.payload, field)[1]
            if not _nested(value):
                continue
            entries = rows_of(note.payload, field)
            names = sorted({k for row in entries[:20] for k in row})
            self.error(path, f"{field} of {kind} holds {len(entries)} entries, not one value. Show them with "
                             f"\"rows\": \"{field}\" and name fields of an entry: {', '.join(names[:14])}")
            return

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
