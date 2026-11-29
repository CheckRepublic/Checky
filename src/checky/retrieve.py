"""Find the notes for a question without a model: exact keys, full text, then relations.

Most questions name a module, a file or a role. For those an exact key hits better than
similarity. Full text over the summaries covers the rest, and one or two relations further
lie the evidence and what was derived from a hit. There are no embeddings.
"""

from __future__ import annotations

import re
from typing import Any

from checky import kinds as kind_registry
from checky.board.model import Note
from checky.board.relevance import relevance, upper_bound
from checky.views import CurrentNotes

# who asks and what was answered is not evidence; comment text and who wrote what stay off every answer (ADR 0308)
EXCLUDED_KINDS = frozenset({"question", "answer", "persona", "github.comment", "github.discussion", "comment.tone"})
# a team figure: its sources are the review records of single pull requests, with logins, so no step goes down
NO_SOURCE_STEPS = frozenset({"team.harmony"})
SUBJECT_TYPES = ("module", "file", "persona", "adr", "rule")
# words that say nothing about the topic. Without this list "is" and "the" would count as full-text hits
STOP_WORDS = frozenset(
    "a about an and are as at be by can did do does for from has have how i in is it its me my of on or our "
    "should show tell that the there this to was we what when where which who why with you".split()
)
GRAPH_STEPS = 2
FAN_LIMIT = 50  # a note with more relations in one direction is a hub: no step from it in that direction
GRAPH_POOL = 5  # notes one graph step may look at, as a multiple of ``limit``
_TOKEN = re.compile(r"[\w./#-]+")


def parse_scope(scope: str | None) -> tuple[str, str] | None:
    """ "module:exam" gives ("module", "exam"). The repo scope and an empty scope set no limit."""
    type_, _, ref = (scope or "").partition(":")
    return (type_, ref) if ref and type_ != "repo" else None


def in_scope(note: Note, scope: tuple[str, str] | None) -> bool:
    return scope is None or any((s["type"], s["ref"]) == scope for s in note.subject)


def find(board: Any, text: str, scope: str | None = None, as_of: str | None = None, limit: int = 40) -> list[Note]:
    """Current notes for a question, best first, at most ``limit``.

    1. Exact: every word of the text is looked up in the subject index as a module name, a file
       path, a persona id, a decision id and a rule id. The subject of the scope counts as named.
    2. Full text over the summaries (SQLite FTS5) without stop words, within the scope.
    3. Only when 1 and 2 give fewer than ``limit`` notes: up to two relations further. Down along
       derived_from and evidence, up along incoming derived_from.

    The order is fixed: exact (ranked findings first), full text, graph step (levels E2 to E4 first), then relevance at
    ``as_of``, then the newer note, then id. Without ``as_of`` the newest note found sets the time,
    so no clock is read. A note that is superseded, rejected or not yet valid at ``as_of`` is left
    out, and so are questions, answers and personas.

    ``board`` needs ``notes``, ``is_current``, ``search``, ``get_many``, ``outgoing`` and ``incoming``.
    """
    try:
        cutoff = upper_bound(as_of) if as_of else None
    except ValueError:
        return []
    current = CurrentNotes(board)
    wanted = parse_scope(scope)
    found: dict[str, Note] = {}
    tiers: dict[str, int] = {}

    def add(note: Note, tier: int) -> bool:
        if note.id in found or note.kind in EXCLUDED_KINDS or relevance(note, cutoff or note.valid_from) <= 0:
            return False
        found[note.id], tiers[note.id] = note, tier
        return True

    for key in _subject_keys(text) + ([wanted] if wanted else []):
        for note in board.notes(subject=key):
            if in_scope(note, wanted):
                add(note, 0)
    words = " ".join(w for w in re.findall(r"\w+", text) if w.lower() not in STOP_WORDS)
    # filtered in the search itself: thousands of excluded summaries would otherwise take every slot
    searched = [kind for kind in kind_registry.all_kinds() if kind not in EXCLUDED_KINDS]
    for note in board.search(words, limit=limit + 10, kinds=searched):
        if in_scope(note, wanted):
            add(note, 1)

    if len(found) < limit:
        frontier = list(found)
        for _ in range(GRAPH_STEPS):
            ids = [i for src in frontier for i in _neighbours(board, src, found[src].kind) if i not in found]
            ids = list(dict.fromkeys(ids))[: GRAPH_POOL * limit]
            frontier = [
                note.id
                for note in board.get_many(ids)
                if current(note) and add(note, 2 if 2 <= note.level <= 4 else 3)
            ]

    if not found:
        return []
    moment = cutoff or max(note.valid_from for note in found.values())
    # Keep the best findings for a named subject even when its direct hits fill the candidate budget.
    ranked = sorted(found.values(), key=lambda n: (
        n.payload["rank"] if tiers[n.id] == 0 and n.kind == "finding.ranked" else 0, n.id
    ))
    ranked.sort(key=lambda n: n.valid_from, reverse=True)
    ranked.sort(key=lambda n: (tiers[n.id], n.kind != "finding.ranked" or tiers[n.id] != 0, -relevance(n, moment)))
    return ranked[:limit]


def _subject_keys(text: str) -> list[tuple[str, str]]:
    """Every word of the text as a possible subject, as written and in lower case."""
    keys: list[tuple[str, str]] = []
    for token in _TOKEN.findall(text):
        token = token.strip(".#-/")
        for ref in dict.fromkeys((token, token.lower())):
            keys.extend((type_, ref) for type_ in SUBJECT_TYPES if ref)
    return list(dict.fromkeys(keys))


def _neighbours(board: Any, note_id: str, kind: str = "") -> list[str]:
    out: list[str] = []
    down = kind not in NO_SOURCE_STEPS
    for relations, end in (
        (board.outgoing(note_id, "derived_from") if down else [], "dst"),
        (board.outgoing(note_id, "evidence") if down else [], "dst"),
        (board.incoming(note_id, "derived_from"), "src"),
    ):
        if len(relations) <= FAN_LIMIT:
            out.extend(getattr(rel, end) for rel in relations)
    return out
