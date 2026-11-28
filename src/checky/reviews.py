"""The review log of a repository: what humans said about derived decisions.

One file per repository, ``<data dir>/reviews/<repo>.jsonl``, one JSON object per line. Lines are only
appended, never changed: the file is its own history. The last line about a decision is the verdict in
force. "withdrawn" takes the earlier verdicts back.

A line holds the decision as the reviewer saw it (``draft``), so a confirmed decision keeps that text when
a later run would write another one, and ``refs``: the pull requests, issues and commits its sources stood
for. ``checky review`` writes the lines, ``feed.reviews`` reads them. See docs/adr/0234.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

VERDICTS = ("confirmed", "corrected", "rejected", "withdrawn")
ACCEPTING = ("confirmed", "corrected")  # the decision holds: it is frozen and may stand behind a rule
# Why a decision was rejected, when the reviewer says so. "not_architecture": the choice is real, but it is a
# feature or product decision, so the sorting of changes was wrong here (docs/adr/0264).
GROUNDS = ("not_architecture",)


def read_reviews(path: Path) -> list[dict[str, Any]]:
    """The lines of a review log in file order. A line that is no review is skipped."""
    if not path.is_file():
        return []
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("adr_id") and entry.get("verdict") in VERDICTS:
            entries.append(entry)
    return entries


def append_review(path: Path, entry: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as out:  # one write per line: two reviewers at once do not mix
        out.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")


def in_force(entries: list[dict[str, Any]]) -> dict[str, int]:
    """Decision id -> index of the line whose verdict holds. A withdrawn decision has none."""
    last = {entry["adr_id"]: index for index, entry in enumerate(entries)}
    return {adr_id: index for adr_id, index in last.items() if entries[index]["verdict"] != "withdrawn"}


SOURCE = "adr.review"
FOLLOWED = "reviews_followed"  # board meta: the line of the review log up to which a run covered everything behind


def affected(thinkers: list[Any]) -> set[str]:
    """The thinkers a new review can change: those that read reviews, and those that read what these write."""
    kinds, found = {SOURCE}, {t.id for t in thinkers if SOURCE in t.produces}
    grew = True
    while grew:
        grew = False
        for thinker in thinkers:
            if thinker.id not in found and kinds & {c.kind for c in thinker.consumes}:
                found.add(thinker.id)
                kinds.update(thinker.produces)
                grew = True
    return found


def read_lines(board: Any) -> int:
    """The last line of the review log that the board holds as a note. The log is only appended, so every
    line up to this one is on the board."""
    return max((int(n.payload.get("line") or 0) for n in board.notes(SOURCE)), default=0)


def waiting(board: Any) -> dict[str, Any]:
    """The verdicts the analysis has not followed yet: lines of the review log after the last one that a run
    of everything behind decisions has covered (docs/adr/0265). ``pending`` counts the decisions, ``since``
    is the time of the oldest of these verdicts. The board shows such a verdict already. Rules, drift
    verdicts, judgments and topics still stand on the decisions as they were before it."""
    followed = int(board.get_meta(FOLLOWED) or 0)
    late = [n.payload for n in board.notes(SOURCE) if int(n.payload.get("line") or 0) > followed]
    return {"pending": len({p["adr_id"] for p in late}), "since": min((str(p.get("at") or "") for p in late), default=None)}
