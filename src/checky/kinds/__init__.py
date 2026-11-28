"""Registry of note kinds. One schema per kind, with a version.

A kind fixes the time model, the levels a note of this kind may sit on, and the shape
of the payload. Payload models allow extra fields, so a thinker can add detail without
a schema change. Fields named in a model are the contract between thinkers and views.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict


class Payload(BaseModel):
    model_config = ConfigDict(extra="allow")


@dataclass(frozen=True)
class KindSpec:
    kind: str
    levels: tuple[int, ...]  # levels a note of this kind may have (E0..E4)
    time_model: str  # event | state | decision
    payload: type[Payload]
    stage: int
    description: str
    version: int = 1
    half_life_days: float | None = None  # events only: relevance halves after this many days
    weight: float = 1.0  # relevance weight of the kind when reading
    needs_locator: bool = False  # E0 notes that must point outside the board
    export: bool = True  # False: exported only when another exported note points to it
    export_attachment: bool = False
    text_fields: tuple[str, ...] = ()  # payload fields with model-written text, checked by the gate
    # payload fields that hold a tree of blocks: every "text" and "title" inside is model-written text too
    text_trees: tuple[str, ...] = ()
    citation_fields: tuple[str, ...] = ()  # payload fields that cite notes: ids, or objects with "note"
    reference_fields: tuple[str, ...] = ()  # payload fields that hold the id of the note this one is about


REGISTRY: dict[str, KindSpec] = {}


def register(spec: KindSpec) -> KindSpec:
    if spec.kind in REGISTRY:
        raise ValueError(f"kind {spec.kind} registered twice")
    REGISTRY[spec.kind] = spec
    return spec


def get(kind: str) -> KindSpec | None:
    _load()
    return REGISTRY.get(kind)


def all_kinds() -> dict[str, KindSpec]:
    _load()
    return dict(sorted(REGISTRY.items()))


_loaded = False


def _load() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    from checky.kinds import stage1, stage2, stage3, stage4, stage5  # noqa: F401
