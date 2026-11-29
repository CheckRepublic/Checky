"""Kinds of build stage 5: AI markers, the comparison of marked and unmarked changes, topics, the balance against
the time before the cutoff, the briefing of the day."""

from __future__ import annotations

from typing import Any

from pydantic import ConfigDict, Field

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
    figures: the fixed key figures, in display order. The first one is rule_breaks while a rule break is new,
    else modules_in_cycle (the modules in a dependency cycle, of all modules, with the count at the earlier
    snapshot as its hint and one point per snapshot of the last days as its series). Each is {"id":
    rule_breaks | modules_in_cycle | merged_changes |
    bug_reports | ai_marker_prs | unapproved_merges, "label", "value": number or null when not measured,
    "of": the base of a share or null, "unit": it agrees with "of" when that is set, else with "value" ("1
    issue", "3 issues", "1 of 17 changes"), "usual": {"value", "of", "basis"} or null (null with fewer than
    14 days of history), "state": better | same | watch | none, "series": [{"date", "value"}] one point per
    day for the 14 days up to the day of the later commit, or [], "hint": one short measured sentence}.
    candidates: one entry per thing that happened, sorted by tier, then by a fixed order of types. Each is
    {"type": rule-break | structure | large-change | ai-marker | bug-reports | review | team | decision |
    findings | endpoints | hotspot-change, "tier": 1 target broken, 2 one change needs a look, 3 unusual rate, 4 standing,
    "unusual": false when the count is inside the usual range, "direction": worse | better | neutral,
    "roles": [cto, engineer], "title": a measured sentence, "value", "of", "unit", "usual" as in figures
    (structure has no value: its title counts dependencies and modules), "facts": measured sentences, each
    with its numbers and units written out, "modules": [...], "entries": at most 8 of {"ref": "pr:14808" |
    "issue:14834" | "file:<path>" | "module:<name>" | "rule:<id>" |
    "endpoint:<METHOD path>" | "adr:<id>", "note": note id or null, "title", "date", "labels": [...],
    "modules": [...], "files": number or null, "url", "detail": one measured sentence or ""}, "more": entries
    left out}. No body text of an issue or a pull request is stored here: the reader of the briefing
    fetches it from the notes named in "note".
    The roles of a type are fixed (docs/adr/0333): rule-break, structure, bug-reports and decision are for both,
    ai-marker, review and team for the cto, large-change, findings, endpoints and hotspot-change for the engineer.
    The candidate "team" is for the cto alone and has one entry per flagged theme of team.harmony: "ref":
    "team:<theme id>", "note": null, "title": label and reading, "detail": the sentence of the theme, and two
    more fields, "flag": look | good and "question": the question of a theme that needs a look, or "".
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
    months before, "complexity": its functions plus decision points, "hotspot": rank of its ranked hotspot
    finding or null, "touched": true when a merged change of the event span changed the file}.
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


class InsightsFacts(Payload):
    """The data of the charts on the page "Insights" that a view cannot count from the export, measured. No model
    wrote any of it (insights.facts, docs/adr/0326).

    One note per comparison that ends at the newest snapshot, in the frame of that pair, beside its news.facts.
    window: {"from_day", "to_day", "events_from", "events_to", "changes"} as in news.facts.
    widest: null without the dependency graph of the newest snapshot, else {"modules": the modules of the newest
    snapshot as [{"name", "group"}], group by group in the order of the first module of each group, then by
    name; "sign_kinds": the kinds of warning signs that are measured for this window, of large | unapproved |
    hotspot | ai-marker; "rows": at most 6 merged changes of the window, the one that reaches the most modules
    first, each {"ref": "pr:14808" or "commit:<sha12>", "title", "url", "files": file paths it changed,
    "changed": the modules it changed, "uses": the other modules with a production file that imports a file it
    changed, "reach": the number of both, "signs": the warning signs it carries}; "rest": the merged changes of
    the window without a row, {"merges", "reaching": of them the ones that reach a module, "reach_min",
    "reach_max": their smallest and largest reach or null, "no_module": the ones that reach no module}}.
    by_module: {"per_module": 30, "rows": for every module the newest "per_module" merged changes of the window
    that name it, each change once, newest first, each {"ref", "title", "url": of its pull request or "", "day":
    "2026-11-27", the UTC day it was merged, "modules": the modules it names, sorted}}. The first "per_module"
    rows that name a module are its newest changes; the number of all of them is "changes" in "landed" of
    news.facts.
    areas: the whole history up to the newest snapshot, the same in the note of every comparison. null without
    the dependency graph, and with fewer than three people in the months of the chart. Else {"months":
    ["2025-01", ...] up to the month of the newest snapshot; "recent_from": the first of the last four months,
    which "recent" means everywhere; "min_month_merges": 3; "busy_merges": 20; "rows": at most 14 areas, the
    one with the most merges first, each {"area": a module, with the server and the client part of a module
    folded into one, "merges": merges of people that changed it in the months, "owner": "one person" | "team"
    | null from the CODEOWNERS file of the newest snapshot, "cells": one per month, {"merges", "share": the
    share of the person with the most merges of the month, or null with fewer than "min_month_merges"
    merges, "same": that person is the top author of the area in the recent months}}; "same_top": {"areas",
    "of"}: of the areas with "busy_merges" or more merges in the recent months, the largest number with one and
    the same top author, or null without such an area; "owner_is_top": {"areas", "of"}: the rows whose only
    owner in CODEOWNERS is the top author of that area, or null without a CODEOWNERS file}.
    No name, login, key or hash of a person is stored: only shares, counts and booleans (docs/adr/0314).
    """

    compare: str  # label of the comparison snapshot, as in news.facts
    window: dict[str, Any] = Field(default_factory=dict)
    widest: dict[str, Any] | None = None
    by_module: dict[str, Any] = Field(default_factory=dict)
    areas: dict[str, Any] | None = None


register(
    KindSpec(
        "insights.facts", (3,), "state", InsightsFacts, 5,
        "The measured data of the charts on the page Insights that a view cannot count from the export.",
    )
)


class _Aliased(Payload):
    """"from" is a Python keyword: the field is named from_ and the payload carries it as "from"."""

    model_config = ConfigDict(extra="allow", serialize_by_alias=True, validate_by_name=True, validate_by_alias=True)


class BalanceEnd(Payload):
    label: str
    commit: str
    date: str  # YYYY-MM-DD


class BalanceSide(Payload):
    count: int | float | None = None  # the raw figure: violations, findings, lines, modules in a cycle, the median
    value: int | float | None = None  # the figure that is compared, rounded to 6 decimals
    at_least: bool = False  # the count hit the finding cap, so it is a lower bound


class BalanceVerdict(Payload):
    note: str  # id of the drift.verdict note
    drift_item: str
    title: str
    verdict: str  # intended | incidental | against_goal | goal_unknown


class BalanceRow(_Aliased):
    id: str  # rule_violations | untested_hotspots | duplicated_lines | modules_in_cycle | files_per_change
    label: str
    basis: str  # per_kloc | share | raw
    good: str = "lower"
    from_: BalanceSide = Field(alias="from")
    to: BalanceSide
    status: str  # better | same | worse | not_comparable | not_measured
    reason: str = ""  # one plain sentence when the status is not_comparable or not_measured
    detector: str | None = None
    verdicts: list[BalanceVerdict] = Field(default_factory=list)


class VerdictBalance(_Aliased):
    """Is the project better than before? A ledger of a few measures between the snapshot before the cutoff and
    the newest snapshot. Every count, status and the headline are deterministic; the headline is a count of rows.
    Only the attached verdicts come from a model: classify.drift wrote them with the decision model.

    One note, in the frame of the key pair that spans the cutoff and ends at the newest snapshot.
    rows: in a fixed order, each with a fixed good direction (lower). basis "per_kloc" is the count per 1,000
    lines of code of the same snapshot, so growth does not count as decay; "share" is a share 0..1 of the
    modules; "raw" is the figure itself (the median files per change, of the changes merged before the cutoff
    against those merged from the cutoff on; not_measured when either period has fewer than
    ``verdict.min_changes`` changes). A side that could not be measured has count and value null.
    status: same when the relative change of the value lies within ``same_band``, or both are zero; worse from
    zero to non-zero; else better or worse by the direction. A count at the finding cap is a lower bound
    (``at_least``): the status stands only when that side is the worse one, else the row is not_comparable.
    verdicts: only on a worse row, at most 5 drift.verdict notes of the pair whose drift item belongs to the
    measure, largest item first. A verdict "intended" means the decision model read in a change or its pull
    request that the difference was wanted; it is no recorded decision of the team. worse_with_decision: the
    number of worse rows with at least one verdict "intended".
    verdict: better | worse | mixed | unchanged | not_measured, a fixed function of counts.
    """

    from_: BalanceEnd = Field(alias="from")
    to: BalanceEnd
    cutoff: str
    loc: dict[str, int | float | None] = Field(default_factory=dict)  # {"from", "to"}: repo.loc at the two snapshots
    same_band: float
    verdict: str
    counts: dict[str, int] = Field(default_factory=dict)  # better, same, worse, not_comparable, not_measured
    worse_with_decision: int = 0
    rows: list[BalanceRow] = Field(default_factory=list)


register(
    KindSpec(
        "verdict.balance", (3,), "state", VerdictBalance, 5,
        "Better or worse than before the cutoff: a few measures per size of the code, counted.",
    )
)


class CommentTone(Payload):
    """What the decision model reads in one sampled comment (tone.comment). The model saw the cleaned text and the
    sort of comment, nothing else: no login, no pull request.

    tone: warm | neutral (plain criticism of code included) | tense (dismissive, sarcastic, aimed at the person) |
    unclear. thanks: the probability that the comment thanks or praises a person or their work.
    number and merged_at are copied from the comment, so team.harmony can place it in a quarter.
    """

    comment: str  # id of the github.comment note
    number: int
    merged_at: str
    tone: str
    confidence: float | None = None
    thanks: float | None = None
    model: str = ""
    input_key: str = ""


register(
    KindSpec(
        "comment.tone", (2,), "state", CommentTone, 5, "The tone the decision model reads in one sampled comment.",
        export=False, reference_fields=("comment",),
    )
)


class HarmonyLatest(Payload):
    quarter: str | None = None  # "2026-Q3": the latest full quarter, None when the window holds none
    value: float | None = None
    n: int = 0  # the base of the value: pull requests, people, pairs, signs or judged comments


class HarmonySignal(Payload):
    id: str
    label: str
    group: str  # collaboration | tone
    unit: str  # share (0..1) | minutes | per pull request | people | per 100 lines
    latest: HarmonyLatest
    baseline: float | None = None  # median of the values of the four full quarters right before the latest one
    movement: str  # up | down | level | not_enough_data
    reason: str = ""  # one plain sentence when the latest value or the movement is missing


class HarmonyCoverage(Payload):
    pull_requests: int = 0  # pull requests of people with a review record in the window
    with_discussion: int = 0  # of them with a github.discussion note
    comments: int = 0  # comments of people on them
    comments_judged: int = 0  # of them with a comment.tone note
    bot_comments: int = 0


class HarmonyQuarter(_Aliased):
    quarter: str
    from_: str = Field(alias="from")
    to: str
    partial: bool
    enough_people: bool
    merged_pull_requests: int = 0  # 0 when enough_people is false: such a quarter states no count
    values: dict[str, float | None] = Field(default_factory=dict)  # signal id -> value
    n: dict[str, int] = Field(default_factory=dict)  # signal id -> base of the value, empty without enough people


class HarmonyTheme(Payload):
    """Several signals of team.harmony read together by a fixed rule (docs/adr/0314). The only part that judges."""

    id: str  # spread | depth | flow | tone, in that order
    label: str
    reading: str  # one or two words: "Broadening", "Getting shallower", "Not enough data", ...
    flag: str = "none"  # look | good | none
    sentence: str = ""  # one plain sentence naming what moved, with the figures
    question: str = ""  # only when flag is look: a question about the practice, never about a person
    signals: list[str] = Field(default_factory=list)  # ids of the signals the theme is read from


class TeamHarmony(_Aliased):
    """How the team works together, from the review and comment activity GitHub recorded (team.harmony,
    docs/adr/0314). A ledger of signals, no score: none of them alone has an agreed good direction.

    Team level only: no login, no name and no row per person. Every count and value is deterministic; the share
    of warm, tense and thankful comments counts the answers the decision model gave per comment (tone.comment).
    signals: in a fixed order. latest is the latest full calendar quarter, baseline the median of up to four full
    quarters before it, movement against it within ``harmony.level_band`` (relative). A value below a threshold of
    ``harmony`` in config/ranking.yaml is None with a one-sentence reason, and its movement is not_enough_data.
    quarters: every quarter of the window, oldest first; one with fewer than ``min_people`` active people states
    no value. rule: the rule in plain words, with the thresholds used; thresholds: the same numbers as data.
    tone_model: the model of the tone answers, None when none was asked.
    themes: spread, depth, flow and tone, each read from the movements of its signals by the rules of
    team_harmony.py; headline: one sentence counting the themes flagged look and good. Both are deterministic, and
    an older note has neither.
    """

    window_from: str
    window_to: str
    rule: str = ""
    caveats: list[str] = Field(default_factory=list)
    tone_model: str | None = None
    thresholds: dict[str, Any] = Field(default_factory=dict)
    coverage: HarmonyCoverage
    signals: list[HarmonySignal] = Field(default_factory=list)
    quarters: list[HarmonyQuarter] = Field(default_factory=list)
    headline: str = ""
    themes: list[HarmonyTheme] = Field(default_factory=list)


register(
    KindSpec(
        "team.harmony", (2,), "state", TeamHarmony, 5,
        "How the team reviews and talks in pull requests, per quarter, at team level.",
    )
)


class BriefingTile(Payload):
    type: str  # the candidate type that leads the tile
    candidates: list[str] = Field(default_factory=list)  # candidate types the tile covers
    title: str
    statement: str = ""  # one sentence: the whole topic at the level of the role. "" in a tile the program built
    rows: list[dict[str, Any]] = Field(default_factory=list)  # {"text", "note": id or null, "tag": better|same|watch}
    why: str = ""  # one sentence: why this is here for the role


class BriefingToday(Payload):
    """The briefing of one role for one comparison: a model read the facts, weighed them and wrote it.

    The model chooses and orders the tiles and writes headline, detail, titles, statements, rows and reasons,
    from the profile of the role (config/personas.yaml, docs/adr/0333). The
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


class WorkFacts(Payload):
    """The work of the whole history per month, measured: what kind of work was merged, the merged changes with a
    visible AI marker per tool, and the bug backlog. No model wrote any of it (work.facts, docs/adr/0337).

    One note for the repository, in the repo frame, over every merged change on the board.
    window_from, window_to: the ISO times of the first and of the newest merged change.
    months: ["2023-01", ...] every UTC month from the first to the newest merged change, without gaps. The month
    of a change is the month of its merged_at.
    mix: {"by": "title_prefix" | "label" | null; "kinds": at most 7 names, the most frequent first, "other"
    always last; "rows": one per month {"month", "changes": merged changes of the month, "bug_fixes": of them
    the bug fixes, or null when bugs are not measured, "counts": {kind: number} for every kind, zeros included,
    summing to "changes"}; "bug_rule": one plain sentence; "bugs_measured": bool; "rule": one plain sentence
    that says how a kind was read}. A kind is read so: when at least half of the merged changes have a title that
    starts with a prefix of words and a colon ("Development: ...", "`Programming exercises`: ..."), by is
    "title_prefix" and a kind is such a prefix; else when at least half carry a label, by is "label" and the kind
    of a change is the one of its labels that most changes carry; else by is null and kinds is ["other"]. The six
    most frequent kinds are named, everything else is "other". A merged change is a bug fix when one of its
    labels is "bugfix" or "bug" (any case), or when it names (issue_numbers) a github.issue note with the label
    "bug". bugs_measured is false when no change carries such a label and the board has no issue note.
    ai: null when the board has no change.ai_signal note, else {"tools": tool names, the most frequent first;
    "first": the day of the first marked change; "rows": one per month {"month", "changes": merged changes of
    the month with a visible AI marker, each change once, under the tool of its first marker, "of": merged
    changes of the month, "by_tool": {tool: number}}}. A marker joins its change by change_ref ("pr:123" or
    "commit:<sha12>" of one of its commits); a marker without a merged change is not counted.
    bugs: null when the board has no github.issue note, else {"label": "bug", "total": issues with that label,
    "open_now": of them open, "rows": one per month {"month", "opened", "closed", "open_end": open at the end of
    the month, "median_days_to_close": median days from opened to closed over the bugs closed in that month, null
    with fewer than 5}}.
    No name, login, key or hash of a person is stored: only counts (docs/adr/0314).
    """

    window_from: str
    window_to: str
    months: list[str] = Field(default_factory=list)
    mix: dict[str, Any] = Field(default_factory=dict)
    ai: dict[str, Any] | None = None
    bugs: dict[str, Any] | None = None


register(
    KindSpec(
        "work.facts", (3,), "state", WorkFacts, 5,
        "The merged work per month by kind, the changes with an AI marker per tool and the bug backlog, counted.",
    )
)
