"""Percentiles within one table of values, and a reader for the metric notes of a snapshot.

Shared by the metric, detector and ranking thinkers. This module holds no thinker.
Two readings of "percentile" are used, and each has one function here (see docs/adr/0043):

- the rank of a value: the share of the other rows with a smaller value. The lowest value has
  rank 0, a single highest value has rank 1, equal values share the lower rank. A table with
  many zeros therefore gives rank 0 to every zero.
- the cut of a table: the value at a percentile, interpolated between the two neighbours, the
  same way ``_hotspots.top_hotspot_paths`` cuts the hotspot table. "At or above the percentile"
  means at or above this value.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable
from math import floor
from typing import Any

from checky.board.model import Note
from checky.runner.manifest import RunContext


def percentile_ranks(rows: dict[str, float]) -> dict[str, float]:
    """Rank 0..1 of every row within the table, rounded to four places."""
    values = sorted(rows.values())
    if len(values) < 2:
        return dict.fromkeys(rows, 0.0)
    last = len(values) - 1
    return {key: round(bisect_left(values, value) / last, 4) for key, value in rows.items()}


def quantile(values: Iterable[float], percentile: float) -> float | None:
    """The value at a percentile (0..1) of the table, or None for an empty table."""
    ordered = sorted(values)
    if not ordered:
        return None
    position = min(1.0, max(0.0, percentile)) * (len(ordered) - 1)
    lower = floor(position)
    cut = ordered[lower]
    if position > lower:
        cut += (position - lower) * (ordered[lower + 1] - cut)
    return cut


class Metrics:
    """The metric.value notes of one snapshot: module values by metric and module, file tables by metric."""

    def __init__(self, ctx: RunContext, notes: list[Note]):
        self._ctx = ctx
        self.module: dict[str, dict[str, Note]] = {}
        self.tables: dict[str, Note] = {}
        self.repo: dict[str, Note] = {}
        for note in notes:
            p = note.payload
            if p["scope"] == "module":
                self.module.setdefault(p["metric"], {})[note.subject[0]["ref"]] = note
            elif p["scope"] == "file_table":
                self.tables[p["metric"]] = note
            elif p["scope"] == "repo":
                self.repo[p["metric"]] = note

    def values(self, metric: str) -> dict[str, float]:
        """module -> value of one module metric. Modules without a value are left out."""
        return {m: whole(n.payload["value"]) for m, n in sorted(self.module.get(metric, {}).items())
                if n.payload["value"] is not None}

    def rows(self, metric: str) -> dict[str, Any]:
        """path -> value of one file table, empty when the table is missing."""
        note = self.tables.get(metric)
        return self._ctx.board.attachment(note)["rows"] if note else {}


def whole(value: float) -> float:
    """A stored number without the ".0" a float field adds to a count."""
    return int(value) if float(value).is_integer() else value


def count(number: float, noun: str, plural: str | None = None) -> str:
    """"1 commit", "5 commits"."""
    return f"{whole(number)} {noun if number == 1 else plural or noun + 's'}"
