"""The cap a detector wrote its findings under, per snapshot and detector (docs/adr/0224, 0246)."""

from __future__ import annotations

from typing import Any


def finding_caps(board: Any, frames: list[str] | None = None) -> dict[str, dict[str, int | None]]:
    """Frame key -> detector (payload "detector") -> the cap of the selected runs that wrote its current findings
    there. None when one of these runs has no recorded cap, as on a board of an older version: a view then takes
    that detector for not complete. A detector without a finding at a frame has no entry."""
    recorded = (board.get_meta("limits") or {}).get("runs") or {}
    runs: dict[tuple[str, str], int | None] = {}
    out: dict[str, dict[str, int | None]] = {}
    for note in board.notes("finding.candidate", frames=frames):
        writer = (note.thinker, note.frame)
        if writer not in runs:
            run = board.current_run(*writer)
            cap = recorded.get(run["id"]) if run else None
            runs[writer] = cap if isinstance(cap, int) and not isinstance(cap, bool) else None
        cap = runs[writer]
        detectors = out.setdefault(note.frame, {})
        detector = note.payload["detector"]
        if detector not in detectors:
            detectors[detector] = cap
        elif detectors[detector] is not None:
            detectors[detector] = None if cap is None else min(detectors[detector], cap)
    return {frame: dict(sorted(caps.items())) for frame, caps in sorted(out.items())}
