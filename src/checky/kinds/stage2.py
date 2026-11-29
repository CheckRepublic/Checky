"""Kinds of build stage 2: history, metrics, findings, evidence, ranking, judgment, briefing."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from checky.kinds import KindSpec, Payload, register


class HistoryChurn(Payload):
    """Attachment: {"files": {path: {"commits", "commits_12m", "added", "deleted", "authors", "last_change"}}}.

    commits counts the window, commits_12m the twelve months before the snapshot.
    Only files that exist in the snapshot have a row. A rename is followed: the row also counts the
    commits to the earlier paths of the file and lists the earlier paths that have a counted commit in
    earlier_paths (absent without one).
    commits_12m_earlier, next to it, is the part of commits_12m at these paths.
    The attachment also holds {"modules": {module: {"commits", "commits_12m"}}}: commits that touched
    production code of a module, at the current or an earlier path of its files.
    More payload fields: commit, files_12m, cut_commits (commits whose file list was cut at 300 files),
    files_with_earlier_paths.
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
    Only production source files. At most the 5000 strongest pairs are stored.
    More payload fields: commit, pairs_found (before the cap), capped, max_files (the limit in use).
    """

    window_from: str
    window_to: str
    pairs: int
    min_shared: int


register(KindSpec("history.cochange", (1,), "state", HistoryCochange, 2, "Files that change together."))


class HistoryOwnership(Payload):
    """Attachment: {"files": {path: {"authors": int, "top_author": name, "top_share": float}}}.

    Author keys with the same most-used name are grouped. Each row also has top_author_key
    (an e-mail hash), top_commits and commits.
    A rename is followed, as in the churn row: the commits to the earlier paths of a file count.
    first_change is the first counted change of the file in the window, at any of its paths.
    More payload fields: commit, authors (in the window), files_with_one_author,
    follows_renames (true since renames are followed).
    """

    window_from: str
    window_to: str
    files: int


register(KindSpec("history.ownership", (1,), "state", HistoryOwnership, 2, "Who changes which file."))


class MetricValue(Payload):
    """One measured value.

    scope "module": subject [module], ``value`` is the number. Names:
      module.fan_in (modules that depend on it), module.fan_out, module.instability (Ce / (Ca + Ce),
      details {"ca", "ce"}), module.loc, module.files, module.in_cycle (0 or 1)      -> metric.structure
      module.complexity (functions plus decision points, summed over its files),
      module.churn_12m (commits touching it)                                         -> metric.change
    scope "repo": subject [repo]. Names: repo.modules, repo.module_edges, repo.cross_module_refs,
      repo.cycle_count (module cycles), repo.file_cycle_count, repo.resolution_rate, repo.files, repo.loc
                                                                                     -> metric.structure
    scope "file_table": subject [repo], one note per metric with attachment {"rows": {path: number}},
      production files only, ``value`` is the number of rows. Names:
      file.fan_in, file.reach (files that depend on it, directly or indirectly)      -> metric.structure
      file.complexity (functions plus decision points), file.loc (non-blank lines), file.churn_12m,
      file.hotspot (0..1: percentile of churn_12m times percentile of file.complexity) -> metric.change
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
              untested_hotspot | scanner | thin_review | disabled_tests
    locations are the code places behind the finding. evidence.spans turns them into code.span notes.
    graph_selectors point into the dependency graph note, for example "moduleA->moduleB".
    status "not_analysed" marks a finding that only says a source is missing (scanner without a run).

    rank.score uses the tables of the first subject's type, or the module tables for rule violations.
    A file cycle can add a full members list when files only holds the display paths.
    measures.file_edges and measures.heuristic_file_edges, when
    given, are the file edges involved and how many of them came from a heuristic: rank.score reads its
    confidence from them. The detectors of stage 2 also write the payload field commit.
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
    """A span holds at most 60 lines (limit span_max_lines). A longer place is cut: ``end`` is then the last line shown, and the
    payload also has cut = true and full_end, the end the finding named."""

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
    """The place of a finding in the order of its snapshot. Fixed before any model runs.

    More payload fields: commit,
    basis {"reach": table, "activity": table} (the metric tables the two factors were read from),
    new_since (label of the earlier snapshot, when the key was absent and the detector had coverage).
    """

    finding: str  # note id of the finding.candidate
    finding_key: str
    detector: str
    title: str
    category: str = ""
    analysis_status: str = "analysed"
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
    """The values are checked: a note with a probability above 1 or a severity above 5 is refused."""

    finding: str
    plausible: float = Field(ge=0, le=1)  # probability from the decision model
    severity_score: float | None = Field(default=None, ge=1, le=5)  # level 1 (cosmetic) to 5 (critical)
    severity_confidence: float | None = Field(default=None, ge=0, le=1)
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
    evidence: list[EvidenceRef] = Field(min_length=1)  # a judgment without evidence is refused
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
    module_lights items also have in_top and alarm_findings.
    trend: {metric: {"series": [{"label", "date", "value", "key"}], "against": label of the previous key
    snapshot, "before", "after", "relative_to": metric or null, "change": relative, "verdict": better |
    worse | steady}}. The verdict part is missing at the first key snapshot.
    More payload fields: commit, mood_reason, findings, by_detector, new_findings, drift_verdicts,
    max_per_detector (the limit in use, 0 = none) and passed_over {detector: number}: the findings the
    selection of fix_first went past because their detector already had max_per_detector entries.
    detectors {thinker: finished}: only in a briefing of a snapshot without findings, which detectors ran there.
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


class ModuleFacts(Payload):
    """Measured facts per module at one key snapshot, for the colours of the module map (docs/adr/0341).

    Deterministic, no model. One note per key snapshot that has a dependency graph, in the frame of that snapshot.
    commit: the snapshot. window_from, window_to: the twelve months (365 days) before the date of the snapshot. A
    merged change counts when window_from < merged_at <= window_to; the change that holds the snapshot commit
    counts inside.
    modules: one entry per module of the dependency graph, sorted by "module":
      {"module", "files": production files at the snapshot, "loc": lines of code or null,
       "tested_files": production files with a direct test reference (import or HTTP call, from the attachment
       of code.test_map), null without a test map, "tested_share": 0..1 or null,
       "one_author_files": production files with exactly one author in the window of history.ownership, null
       without it, "one_author_share": 0..1 or null,
       "changes": merged changes of the window that touched the module (change.modules),
       "bug_fixes": of them the bug fixes, null when bugs are not measured,
       "bug_fixes_per_kloc": bug_fixes per 1,000 lines of code, null when loc or bug_fixes is null or loc is 0,
       "review_prs": merged pull requests of people (no bots) with a change.review note, merged in the window,
       that changed the module, "thin_prs": of them the thinly reviewed ones (change.review.thin),
       "thin_share": thin_prs / review_prs, null with fewer than 5 review_prs}.
    bug_rule: the rule as one plain sentence. A merged change is a bug fix when one of its labels is "bugfix" or
    "bug" (case-insensitive), or when it names (issue_numbers) a github.issue note with the label "bug".
    bugs_measured: false when no change carries such a label and the board has no issue note.
    cochange: {"min_shared": 5, "max_modules": 8, "changes": merged changes of the window that touched 2 to
    max_modules modules, "skipped_wide": those that touched more, "pairs": at most 200, strongest first by shared,
    then by names: {"a", "b" (a < b), "shared": changes that touched both, "share": shared / changes of the less
    changed one of the two (0..1), "depends": the dependency graph has an edge between them in either
    direction}, only pairs with shared >= min_shared}.
    coverage: {"test_map": bool, "ownership": bool, "review_records": change.review notes in the window,
    "issues": bool}.
    A module of a change is a name in change.modules that is a module of the graph. Counts, shares and booleans
    only: no name, login or key of a person (docs/adr/0314).
    """

    commit: str
    window_from: str
    window_to: str
    modules: list[dict[str, Any]] = Field(default_factory=list)
    bug_rule: str
    bugs_measured: bool
    cochange: dict[str, Any] = Field(default_factory=dict)
    coverage: dict[str, Any] = Field(default_factory=dict)


register(KindSpec("module.facts", (2,), "state", ModuleFacts, 2, "Measured facts per module for the module map."))
