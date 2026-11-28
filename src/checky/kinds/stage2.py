"""Kinds of build stage 2: history, metrics, findings, evidence, ranking, judgment, briefing."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from checky.kinds import KindSpec, Payload, register


class HistoryChurn(Payload):
    """Attachment: {"files": {path: {"commits", "commits_12m", "added", "deleted", "authors", "last_change"}}}.

    commits counts the window, commits_12m the twelve months before the snapshot.
    """

    window_from: str
    window_to: str
    commits: int
    files: int


register(KindSpec("history.churn", (1,), "state", HistoryChurn, 2, "How often each file changed."))


class HistoryCochange(Payload):
    """Attachment: {"pairs": [[path_a, path_b, shared_commits, share]]}, sorted, path_a < path_b.

    share = shared commits / commits of the less often changed file.
    Commits with more than 50 files do not count.
    """

    window_from: str
    window_to: str
    pairs: int
    min_shared: int


register(KindSpec("history.cochange", (1,), "state", HistoryCochange, 2, "Files that change together."))


class HistoryOwnership(Payload):
    """Attachment: {"files": {path: {"authors": int, "top_author": name, "top_share": float}}}."""

    window_from: str
    window_to: str
    files: int


register(KindSpec("history.ownership", (1,), "state", HistoryOwnership, 2, "Who changes which file."))


class MetricValue(Payload):
    """One measured value.

    scope "module": subject [module], ``value`` is the number. Names:
      module.fan_in (modules that depend on it), module.fan_out, module.instability (Ce / (Ca + Ce),
      details {"ca", "ce"}), module.loc, module.files, module.in_cycle (0 or 1)      -> metric.structure
      module.complexity (sum over files), module.churn_12m (commits touching it)     -> metric.change
    scope "repo": subject [repo]. Names: repo.modules, repo.module_edges, repo.cross_module_refs,
      repo.cycle_count (module cycles), repo.file_cycle_count, repo.resolution_rate, repo.files, repo.loc
                                                                                     -> metric.structure
    scope "file_table": subject [repo], one note per metric with attachment {"rows": {path: number}},
      production files only, ``value`` is the number of rows. Names:
      file.fan_in, file.reach (files that depend on it, directly or indirectly)      -> metric.structure
      file.complexity, file.loc, file.churn_12m, file.hotspot (0..1: percentile of churn_12m times
      percentile of complexity)                                                      -> metric.change
    """

    metric: str
    scope: str  # module | repo | file_table
    value: float | None = None
    unit: str = ""
    details: dict[str, Any] = Field(default_factory=dict)


register(KindSpec("metric.value", (2,), "state", MetricValue, 2, "One metric of a module, the repo or all files."))


class Location(Payload):
    path: str
    start: int
    end: int
    role: str = ""  # what this place shows, for example "import that closes the cycle"


class FindingCandidate(Payload):
    """A conspicuous place with its measurements. Deterministic, no model involved.

    detector: cycle.module | cycle.file | hub | unstable_dependency | oversized_component | hotspot |
              hidden_coupling | knowledge_island | duplicates | rule_violation | new_usage |
              untested_hotspot | scanner
    locations are the code places behind the finding. evidence.spans turns them into code.span notes.
    graph_selectors point into the dependency graph note, for example "moduleA->moduleB".
    status "not_analysed" marks a finding that only says a source is missing (scanner without a run).
    """

    detector: str
    category: str  # architecture | change_risk | testing | security
    title: str
    measures: dict[str, Any] = Field(default_factory=dict)
    locations: list[Location] = Field(default_factory=list)
    graph_selectors: list[str] = Field(default_factory=list)
    modules: list[str] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list)
    analysis_status: str = "analysed"  # analysed | not_analysed
    details: dict[str, Any] = Field(default_factory=dict)


register(KindSpec("finding.candidate", (2,), "state", FindingCandidate, 2, "A candidate finding of one detector."))


class CodeSpan(Payload):
    path: str
    start: int
    end: int
    text: str  # the lines themselves, so the dashboard shows code without the clone
    language: str = ""
    commit: str
    url: str = ""  # permalink on GitHub
    role: str = ""


register(
    KindSpec("code.span", (0,), "state", CodeSpan, 2, "The lines of code behind a finding.", needs_locator=True)
)


class FindingRanked(Payload):
    """The place of a finding in the order of its snapshot. Fixed before any model runs."""

    finding: str  # note id of the finding.candidate
    finding_key: str
    detector: str
    title: str
    rank: int  # 1 = fix first
    score: float
    factors: dict[str, float]  # severity, reach, activity, confidence
    missing: list[str] = Field(default_factory=list)  # factors that fell back to the default


register(
    KindSpec(
        "finding.ranked", (2,), "state", FindingRanked, 2, "A finding with score and rank.",
        reference_fields=("finding",),
    )
)


class FindingTriage(Payload):
    finding: str
    plausible: float  # probability from the decision model, 0..1
    severity_score: float | None = None
    severity_confidence: float | None = None
    model: str = ""


register(
    KindSpec(
        "finding.triage", (2,), "state", FindingTriage, 2, "Decision-model pre-sorting of one finding.",
        reference_fields=("finding",),
    )
)


class EvidenceRef(Payload):
    note: str
    quote: str | None = None  # must appear word for word in the note it cites


class Judgment(Payload):
    finding: str
    verdict: str  # confirmed | disputed | needs_context
    claim: str  # one checkable sentence (interpretation)
    impact: str  # what happens on change
    action: str  # next step (proposal)
    confidence: str  # high | medium | low
    evidence: list[EvidenceRef] = Field(default_factory=list)
    model: str = ""


register(
    KindSpec(
        "judgment", (3,), "state", Judgment, 2, "A model's judgment of one ranked finding.",
        text_fields=("claim", "impact", "action"), citation_fields=("evidence",), reference_fields=("finding",),
    )
)


class FixFirst(Payload):
    rank: int
    finding: str
    ranked: str
    judgment: str | None = None
    title: str


class Briefing(Payload):
    """The precomputed answer to the implicit question of one persona for one snapshot.

    view is a view spec (see checky.views): {"title", "blocks": [...]}.
    """

    persona: str
    snapshot: str  # label
    headline: str
    mood: str  # calm | attentive | alarmed | happy
    fix_first: list[FixFirst] = Field(default_factory=list)
    module_lights: list[dict[str, Any]] = Field(default_factory=list)  # {"module", "light": green|amber|red, "findings"}
    trend: dict[str, Any] = Field(default_factory=dict)
    view: dict[str, Any] = Field(default_factory=dict)


register(KindSpec("briefing", (4,), "state", Briefing, 2, "The start view of one persona."))
