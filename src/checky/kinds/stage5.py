"""Kinds of build stage 5: AI markers, the comparison of marked and unmarked changes, topics."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from checky.kinds import KindSpec, Payload, register


class AiSignal(Payload):
    """A visible sign that an AI tool took part in a change. A lower bound: most use is unmarked."""

    change_ref: str  # "commit:<sha12>" or "pr:123"
    tool: str  # claude | copilot | cursor | codex | jules | devin | aider | gemini | other
    source: str  # commit_trailer | pr_body | bot_author | commit_message
    marker: str  # the matched text
    date: str = ""


register(
    KindSpec(
        "change.ai_signal", (1,), "event", AiSignal, 5, "A visible AI marker on a commit or PR.",
        half_life_days=365, export=False,
    )
)


class CohortReport(Payload):
    """Before and after the cutoff date, and marked against unmarked changes after it.

    Every group states its size. Small groups are a signal, never proof.
    periods: {"before": {...}, "after": {...}} with changes, structure metrics and detector coverage.
    cohorts: marked, unmarked, and (when there are marked changes) unmarked_same_period.
    Each group records its observed date range and the number with 14 days of rework follow-up.
    """

    cutoff: str
    window_from: str
    window_to: str
    periods: dict[str, dict[str, Any]] = Field(default_factory=dict)
    cohorts: dict[str, dict[str, Any]] = Field(default_factory=dict)
    caveats: list[str] = Field(default_factory=list)


register(KindSpec("cohort.report", (2,), "state", CohortReport, 5, "Changes with and without AI marker compared."))


class Topic(Payload):
    title: str
    description: str
    members: list[str] = Field(default_factory=list)  # note ids of judgments and decisions
    dimension: str = ""  # architecture | change_risk | ...
    model: str = ""


register(
    KindSpec(
        "topic", (4,), "state", Topic, 5, "Several insights under one heading.",
        text_fields=("title", "description"), citation_fields=("members",),
    )
)
