"""Kinds of build stage 5: AI markers, the comparison of marked and unmarked changes, topics, the briefing of the day."""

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


class NewsFacts(Payload):
    """What happened between a comparison snapshot and the newest snapshot, measured. No model wrote any of it.

    One note per comparison that ends at the newest snapshot, in the frame of that pair.
    window: {"from_label", "to_label": the labels of the two snapshots in the repo file, internal names that
    no sentence uses; "from_day", "to_day": the days of the two commits as a reader names them, with the
    weekday ("Thursday 26 Nov 2026"); "from_commit", "to_commit", "from_date", "to_date": dates of the two
    commits; "events_from", "events_to": the time span of issues, pull requests and merged changes (events
    carry their own time; the span runs from the date of the earlier commit to the date of the later commit,
    and an event after the later commit counts with the next commit); "days": length of the event span;
    "changes": merged changes in the span, without the change that is the earlier commit}.
    figures: the fixed key figures, in display order. Each is {"id": rule_breaks | merged_changes |
    bug_reports | ai_marker_prs | unapproved_merges, "label", "value": number or null when not measured,
    "of": the base of a share or null, "unit": it agrees with "of" when that is set, else with "value" ("1
    issue", "3 issues", "1 of 17 changes"), "usual": {"value", "of", "basis"} or null (null with fewer than
    14 days of history), "state": better | same | watch | none, "series": [{"date", "value"}] one point per
    day for the 14 days up to the day of the later commit, or [], "hint": one short measured sentence}.
    candidates: one entry per thing that happened, sorted by tier, then by a fixed order of types. Each is
    {"type": rule-break | structure | large-change | ai-marker | bug-reports | review | decision | findings |
    endpoints | hotspot-change, "tier": 1 target broken, 2 one change needs a look, 3 unusual rate, 4 standing,
    "unusual": false when the count is inside the usual range, "direction": worse | better | neutral,
    "roles": [cto, engineer], "title": a measured sentence, "value", "of", "unit", "usual" as in figures
    (structure has no value: its title counts dependencies and modules), "facts": measured sentences, each
    with its numbers and units written out, "modules": [...], "entries": at most 8 of {"ref": "pr:14808" |
    "issue:14834" | "file:<path>" | "module:<name>" | "rule:<id>" |
    "endpoint:<METHOD path>" | "adr:<id>", "note": note id or null, "title", "date", "labels": [...],
    "modules": [...], "files": number or null, "url", "detail": one measured sentence or ""}, "more": entries
    left out}. No body text of an issue or a pull request is stored here: the reader of the briefing
    fetches it from the notes named in "note".
    lines: {"repo.module_edges" | "repo.file_cycle_count" | "modules_in_cycle" | "repo.files": [{"date",
    "label", "value"}]}: one point per daily snapshot of the last 14 days, oldest first.
    coverage: {"compared": [short measured phrases], "not_covered": [what Checky does not look at]}.
    known: standing facts that are not news, as measured sentences.
    More payload fields, measured data for two charts. They are not sent to the model of the briefing:
    landed: one entry per module at the newer snapshot, sorted by module: {"module", "loc": lines of code,
    "changes": merged changes of the event span that touched the module, "news": the candidate types
    rule-break and structure that name this module, without the candidates that got better. Of the structure
    only a module that is new in a cycle or that uses another module newly is named}.
    files: the 300 files with the highest hotspot value at the newer snapshot and every file of a ranked
    hotspot finding there, sorted by path: {"path", "module": name or null, "commits": commits in the twelve
    months before, "complexity", "hotspot": rank of its ranked hotspot finding or null, "touched": true when
    a merged change of the event span changed the file}.
    """

    compare: str  # label of the comparison snapshot: prev | d30 | t0 | ...
    window: dict[str, Any] = Field(default_factory=dict)
    figures: list[dict[str, Any]] = Field(default_factory=list)
    candidates: list[dict[str, Any]] = Field(default_factory=list)
    lines: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    coverage: dict[str, list[str]] = Field(default_factory=dict)
    known: list[str] = Field(default_factory=list)


register(
    KindSpec(
        "news.facts", (3,), "state", NewsFacts, 5,
        "The measured facts between a comparison snapshot and the newest one: key figures and candidates.",
    )
)


class BriefingTile(Payload):
    type: str  # the candidate type that leads the tile
    candidates: list[str] = Field(default_factory=list)  # candidate types the tile covers
    title: str
    rows: list[dict[str, Any]] = Field(default_factory=list)  # {"text", "note": id or null, "tag": better|same|watch}
    why: str = ""  # one sentence: why this is here for the role


class BriefingToday(Payload):
    """The briefing of one role for one comparison: a model read the facts, weighed them and wrote it.

    The model chooses and orders the tiles and writes headline, detail, titles, rows and reasons. The
    program checks every number, date, pull request, issue, file and module against the facts, refuses a
    stated cause the notes do not name and a text that names a snapshot label, puts a new rule break first
    and sets the mood by rule.
    usual: candidate types in no tile whose candidates are all inside the usual range ("unusual": false), for
    the strip "within the usual range".
    More payload fields: mood_reason, model, input_key, and left_out: candidate types in no tile that are
    not inside the usual range (there are three tiles at most). They are no part of that strip.
    """

    role: str  # cto | engineer
    compare: str  # label of the comparison snapshot, as in the facts
    facts: str  # id of the news.facts note this was written from
    mood: str  # calm | attentive | alarmed | happy
    headline: str
    detail: str = ""
    tiles: list[BriefingTile] = Field(default_factory=list)
    usual: list[str] = Field(default_factory=list)


register(
    KindSpec(
        "briefing.today", (4,), "state", BriefingToday, 5,
        "The briefing of one role for one comparison, written by a model from the measured facts.",
        text_fields=("headline", "detail"), text_trees=("tiles",), reference_fields=("facts",),
    )
)
