"""What the detectors of stage 2 share when they write candidates. No thinker lives here."""

from __future__ import annotations

from dataclasses import dataclass, field
from posixpath import basename
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext

MAX_SUBJECT_FILES = 5
HEAD_LINES = 30  # lines shown from the top of a file when a finding has no narrower place in it


@dataclass
class Draft:
    """A candidate before the cap. ``order`` sorts the strongest first.

    ``about`` says what the finding is about: "module" or "file". The subject starts with the refs
    of that type. rank.score reads reach and activity from the tables of that type.
    """

    detector: str
    key: str  # the part of the finding key behind the detector
    order: tuple[Any, ...]
    summary: str
    payload: dict[str, Any]
    evidence: list[tuple[Note, str]] = field(default_factory=list)  # note and selector
    about: str = "module"
    person: str | None = None


def location(path: str, start: int, end: int, role: str) -> dict[str, Any]:
    return {"path": path, "start": start, "end": end, "role": role}


def names(items: list[str]) -> str:
    """"a", "a and b", "a, b and c"."""
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def short(path: str) -> str:
    return basename(path)


def write(ctx: RunContext, drafts: list[Draft], sources: list[Note]) -> dict[str, int]:
    """Emit the strongest drafts of every detector, up to the cap. Returns the number written per detector."""
    cap = ctx.repo.limit("max_candidates_per_detector", 40)
    by_detector: dict[str, list[Draft]] = {}
    for draft in drafts:
        by_detector.setdefault(draft.detector, []).append(draft)
    written: dict[str, int] = {}
    for detector in sorted(by_detector):
        found = sorted(by_detector[detector], key=lambda d: (d.order, d.key))
        if len(found) > cap:
            ctx.log(f"{detector}: {len(found)} found, the {cap} strongest kept, {len(found) - cap} dropped")
        written[detector] = 0
        for draft in found[:cap]:
            payload = {"commit": ctx.frame.commit, "detector": detector, **draft.payload}
            modules = [subject("module", m) for m in payload.get("modules", [])]
            files = [subject("file", f) for f in payload.get("files", [])[:MAX_SUBJECT_FILES]]
            subjects = files + modules if draft.about == "file" else modules + files
            if draft.person:
                subjects.append(subject("person", draft.person))
            note = ctx.emit(ctx.note("finding.candidate", draft.summary, subjects, payload,
                                     finding_key=f"{detector}:{draft.key}"),
                            sources=list({n.id: n for n in [*sources, *(e[0] for e in draft.evidence)]}.values()))
            if note is None:
                continue
            written[detector] += 1
            for target, selector in draft.evidence:
                ctx.relate(note, target, "evidence", selector=selector)
    return written
