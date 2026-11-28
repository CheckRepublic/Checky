"""Decay is a read function. Nothing on the board is deleted or changed when it ages.

relevance = weight of the kind x 0.5 ^ (age / half-life). Every query names its point in
time (``as_of``), so the same board and the same ``as_of`` give the same answer.
"""

from __future__ import annotations

from datetime import UTC, datetime, time

from checky import kinds
from checky.board.model import Note


def _parse(value: str) -> datetime:
    value = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def upper_bound(value: str) -> datetime:
    """A date includes the rest of its UTC day."""
    parsed = _parse(value)
    return datetime.combine(parsed.date(), time.max, UTC) if len(value) == 10 else parsed


def relevance(note: Note, as_of: str | datetime) -> float:
    """How much a note counts at ``as_of``, 0..weight.

    Events fade with the half-life of their kind. States and decisions do not fade: they hold
    until something supersedes them. A note outside the validity period or with an invalid time counts 0.
    """
    spec = kinds.get(note.kind)
    weight = spec.weight if spec else 1.0
    if note.status in ("superseded", "rejected"):
        return 0.0
    try:
        moment = _parse(as_of) if isinstance(as_of, str) else as_of
        age_days = (moment - _parse(note.valid_from)).total_seconds() / 86400
        expired = note.time_model != "event" and note.valid_to and _parse(note.valid_to) < moment
    except ValueError:
        return 0.0
    if age_days < 0 or expired:
        return 0.0
    if spec is None or spec.time_model != "event" or not spec.half_life_days:
        return weight
    return weight * 0.5 ** (age_days / spec.half_life_days)


def rank_by_relevance(notes: list[Note], as_of: str) -> list[tuple[float, Note]]:
    """Notes with their relevance, most relevant first, ties by id."""
    scored = [(relevance(n, as_of), n) for n in notes]
    return sorted(scored, key=lambda item: (-item[0], item[1].id))
