"""Kinds of build stage 3: decisions, linked changes and drift between two snapshots."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from checky.kinds import KindSpec, Payload, register


class Adr(Payload):
    """An architecture decision. origin tells how far it can be trusted:

    documented: a file in the repo. derived: a draft written from history, a reasoned guess.
    confirmed: a derived one a human accepted. Only documented and confirmed decisions
    may cause a rule violation.
    """

    adr_id: str
    title: str
    origin: str  # documented | derived | confirmed
    adr_status: str = "accepted"  # accepted | superseded | proposed
    date: str | None = None
    context: str = ""
    decision: str = ""
    kind: str = ""  # derived only: structure | technology | convention | cross-cutting
    kind_reason: str = ""  # derived only: one sentence why the decision meets that criterion
    # derived only, measured without a model: {"moved_graph": true | false | null, "build_files": bool}.
    # null: the cited changes were merged outside every step between snapshots, so there is no graph to compare
    signals: dict[str, Any] = Field(default_factory=dict)
    kind_unsure: bool = False  # the kind is "structure" and no change of the module graph was measured
    continues: str | None = None  # derived only: the adr_id of a known decision this one extends or replaces
    reason: str = ""  # derived only: the reason a change states, empty when none does
    alternatives: str = ""  # derived only: options a pull request or issue discusses
    consequences: str = ""
    sources: list[str] = Field(default_factory=list)  # note ids: PRs, changes, changepoints
    reason_sources: list[str] = Field(default_factory=list)  # note ids: the notes that state the reason
    path: str | None = None  # documented only
    removed_after: str | None = None  # documented only: the last snapshot that holds the file, when the head has none
    model: str = ""
    review: dict[str, Any] | None = None  # confirmed only: {"verdict", "reviewer", "at", "comment", "note"}
    reviewer_reason: str = ""  # confirmed only: the reason in the words of the reviewer, next to ``reason``
    reviewer_alternatives: str = ""


register(
    KindSpec(
        "adr", (0, 3), "decision", Adr, 3, "An architecture decision, documented or derived.",
        text_fields=("title", "kind_reason", "context", "decision", "reason", "alternatives", "consequences"),
        citation_fields=("sources", "reason_sources"),
    )
)


class AdrReview(Payload):
    """One line of the review log: what a human said about a derived decision.

    draft: the decision as the reviewer saw it (title, context, decision, reason, alternatives, consequences,
    date, sources, modules). refs: {"prs", "issues", "commits"} its sources stood for.
    """

    adr_id: str
    verdict: str  # confirmed | corrected | rejected | withdrawn
    reviewer: str
    at: str  # when the verdict was given, ISO
    comment: str = ""
    reason: str = ""  # corrected only: the reason in the words of the reviewer
    alternatives: str = ""  # corrected only
    ground: str = ""  # rejected only: "not_architecture" when the reviewer says it is a feature or product decision
    in_force: bool = False  # the last line about this decision, and not withdrawn
    line: int = 0  # line of the log, from 1


register(KindSpec("adr.review", (0,), "event", AdrReview, 3, "A verdict a human gave on a derived decision."))


class AdrOccasion(Payload):
    """One occasion adr.retro asked a model about, and what came back. It is the memory of the thinker:
    a change a marker names is not sent to a model again, and a step with a marker is not asked again,
    whatever the answer was, also when it held no decision.
    """

    occasion: str  # step: the time between two snapshots | batch: changes of one quarter
    key: str  # "step:<pair frame>" or "batch:<hash of the change ids>"
    asked_by: str  # the thinker version and the models: a marker of another version does not count
    changes: list[str] = Field(default_factory=list)  # change ids ("pr:123") the model read
    # change id -> architecture (a decision of the answer cites it) | feature (the model lists it as a
    # feature or product decision) | none
    classified: dict[str, str] = Field(default_factory=dict)
    decisions: int = 0  # entries of the answer that passed the checks
    adr_ids: list[str] = Field(default_factory=list)  # the decisions of the answer
    drafts: list[str] = Field(default_factory=list)  # note ids of the drafts written from the answer
    refused: int = 0  # entries of the answer that failed a check after one more request
    period: str | None = None  # batch only: "2025-Q2"
    window_from: str | None = None  # step only
    window_to: str | None = None
    model: str = ""
    input_key: str = ""


register(KindSpec("adr.occasion", (3,), "state", AdrOccasion, 3,
                  "An occasion a model was asked about for decisions, with the number it gave.", export=False))


class AdrCoverage(Payload):
    """How far the record of derived decisions is, counted in changes.

    periods: one entry per quarter with the same counters as the note, in order.
    steps: the closed steps between snapshots, {"from", "to", "label_from", "label_to", "asked"}.
    """

    changes: int  # all changes of the history
    sorted: int  # changes triage.change has sorted
    passed_on: int = 0  # sorted as architecture or unclear, so a larger model reads them
    read: int = 0  # changes a larger model read
    waiting: int = 0  # passed on and not read yet: the record is not complete
    architecture: int = 0  # changes a derived decision cites
    feature: int = 0  # feature or product decisions: by the first sort, or by the larger model
    none: int = 0
    decisions: int = 0  # derived decisions on the board, drafts and confirmed ones
    occasions: int = 0  # requests answered so far
    not_architecture: int = 0  # drafts a human rejected as no architecture topic
    periods: list[dict[str, Any]] = Field(default_factory=list)
    steps: list[dict[str, Any]] = Field(default_factory=list)
    since: str | None = None  # merge date of the first change


register(KindSpec("adr.coverage", (3,), "state", AdrCoverage, 3,
                  "How many changes were checked for architecture decisions, and what they were."))


class ApiSpec(Payload):
    """Attachment: {"endpoints": [{"method", "path", "operation_id", "line"}]}.

    line is the operation key's one-based line number, or null when unknown.
    """

    path: str
    format: str  # openapi | other
    endpoints: int = 0
    commit: str = ""


register(KindSpec("api.spec", (0,), "state", ApiSpec, 3, "An API description file in the repo.", needs_locator=True))


class Change(Payload):
    """One change as the team saw it: a pull request with its commits, or a lone commit."""

    change_id: str  # "pr:123" or "commit:<sha12>"
    title: str
    pr_number: int | None = None
    issue_numbers: list[int] = Field(default_factory=list)
    external_refs: list[str] = Field(default_factory=list)  # for example "KAFKA-1234"
    commits: list[str] = Field(default_factory=list)
    authors: list[str] = Field(default_factory=list)
    merged_at: str = ""
    labels: list[str] = Field(default_factory=list)
    intent: str = ""  # title and start of the PR text: what the change was meant to do
    files: int = 0
    modules: list[str] = Field(default_factory=list)
    ci: dict[str, Any] = Field(default_factory=dict)  # {"runs", "failed"}
    release: str | None = None  # first release that contains it


register(
    KindSpec(
        "change", (1,), "event", Change, 3, "A change with PR, issues, commits, CI and release.",
        half_life_days=365, export=False,
    )
)


class ChangeReview(Payload):
    """How a change that came from a pull request was reviewed (review.depth, docs/adr/0281).

    A lone commit and a pull request without a row in ``reviews.jsonl`` get no note: no review record is
    not the same as no review. Counts are of people, see github.review.
    changed_lines: additions and deletions GitHub reports (lines_source "github"), else the sum of the commit
    numstat (lines_source "git"). comments_per_100_lines: review comments per 100 changed lines, None for 0 lines.
    minutes_to_merge: from opening to merging, None when the opening time is not known.
    thin: the rule of review.depth with the thresholds review_thin_* of config/ranking.yaml. Always false for a
    pull request opened by a bot (bot true): views and the report leave those out.
    module_added / file_added: lines added to production files per module and per path, from the commit numstat
    (at most 300 files per commit).
    """

    change_id: str
    pr_number: int
    title: str = ""  # of the change, so a view can name the pull request without the change note
    merged_at: str
    opened_at: str | None = None
    author: str = ""
    merged_by: str | None = None
    bot: bool = False
    self_merge: bool = False
    approvals: int = 0
    changes_requested: int = 0
    reviewers: int = 0
    review_comments: int = 0
    review_threads: int = 0
    conversation_comments: int = 0
    changed_lines: int = 0
    lines_source: str = "github"  # github | git
    comments_per_100_lines: float | None = None
    minutes_to_merge: int | None = None
    thin: bool = False
    reviews_complete: bool = True
    modules: list[str] = Field(default_factory=list)
    module_added: dict[str, int] = Field(default_factory=dict)
    file_added: dict[str, int] = Field(default_factory=dict)


register(
    KindSpec(
        "change.review", (1,), "event", ChangeReview, 3, "How one change from a pull request was reviewed.",
        half_life_days=365, export=False,
    )
)


class ChangeTriage(Payload):
    """What the decision model says a change decides, from its title and the start of its pull request text."""

    change: str  # id of the change note
    change_id: str  # "pr:123" or "commit:<sha12>"
    sort: str  # architecture | feature | none | unclear
    confidence: float | None = None
    model: str = ""
    input_key: str = ""


register(
    KindSpec(
        "change.triage", (2,), "state", ChangeTriage, 3, "The sort of decision a change makes, if any.",
        export=False, reference_fields=("change",),
    )
)


class DriftItem(Payload):
    """One difference between two snapshots (the pair frame). A measurement, not a judgment.

    type and its ``measures``:
      new_usage: a module edge that did not exist before. {"src", "dst", "weight_after"}, subject both
        modules, graph_selectors ["src->dst"], locations = up to 5 import lines at the later snapshot
      edge_removed: a module edge that is gone. {"src", "dst", "weight_before"}
      edge_weight: an edge whose weight changed clearly. {"src", "dst", "weight_before", "weight_after"}
      edge_targets: an edge that stayed, with other imports behind it. {"src", "dst", "weight_before",
        "weight_after", "added_count", "removed_count", "added": [{"src_file", "dst_file", "line"}],
        "removed": [{"src_file", "dst_file"}]} (lists hold up to 5), locations = the added import lines
      cycle_added / cycle_removed: a module cycle appeared or disappeared. {"modules": [...]}.
        A membership gain has "joined": [...], a membership loss has "left": [...].
      cycle_merged / cycle_split: multiple cycles merged into one, or one split into several.
        {"modules", "modules_before", "modules_after"}, where each before/after list contains one
        list of modules per cycle. A merge has "joined": [...], a split has "left": [...].
      metric_delta: {"metric", "before", "after", "delta", "relative"}, subject module or repo.
        Module counts also carry "share_before" and "share_after" (the module against the repo).
        The item on repo.modules carries "added_modules" and "removed_modules".
        A metric that became defined or undefined has null for the undefined side, delta and relative.
      hotspot_emerging: a file whose hotspot value rose strongly. {"path", "before", "after"}, and with
        the churn table also "commits_before" and "commits_after" (commits in the twelve months before)
      api_added / api_removed / api_changed: {"method", "path", "handler", "file", "line"}.
        The line is null when the source position is unknown. api_changed is the same method and path with
        another handler or file and also has {"handler_before", "file_before"}. Two paths that differ only
        in the names of their variables are the same path, and the item shows the later one.
      api_path_changed: an endpoint that kept its method and handler and has another path. The same fields
        for the later snapshot, and {"path_before", "file_before"} for the earlier one.
      api_path_unresolved: {"count_before", "count_after"}: numbers of unresolved endpoint entries.
        This describes comparison coverage, with neutral direction and zero magnitude.
    direction: worse | better | neutral, read from the measurement alone (a new cycle is "worse",
    a removed one "better", a new usage is "neutral" until a rule or decision says otherwise).
    magnitude: relative size 0..1 within the pair, used to find changepoints.
    """

    type: str
    title: str
    from_commit: str
    to_commit: str
    direction: str = "neutral"  # worse | better | neutral
    magnitude: float = 0.0  # relative size, used to find changepoints
    measures: dict[str, Any] = Field(default_factory=dict)
    modules: list[str] = Field(default_factory=list)
    graph_selectors: list[str] = Field(default_factory=list)
    locations: list[dict[str, Any]] = Field(default_factory=list)
    changes: list[str] = Field(default_factory=list)  # change ids that introduced it, if known


register(KindSpec("drift.item", (2,), "state", DriftItem, 3, "One difference between two snapshots."))


class DriftChangepoint(Payload):
    window_from: str
    window_to: str
    from_commit: str
    to_commit: str
    score: float
    modules: list[str] = Field(default_factory=list)
    items: list[str] = Field(default_factory=list)  # drift.item note ids
    title: str = ""


register(KindSpec("drift.changepoint", (2,), "state", DriftChangepoint, 3, "A time window with a large restructuring."))


class DriftVerdict(Payload):
    drift_item: str
    verdict: str  # intended | incidental | against_goal | goal_unknown
    confidence: float | None = None
    basis: list[str] = Field(default_factory=list)  # note ids of changes and decisions used
    against_derived_adr: bool = False  # deviation from a decision that is only a draft
    model: str = ""


register(
    KindSpec(
        "drift.verdict", (3,), "state", DriftVerdict, 3, "How one drift item relates to the goal.",
        citation_fields=("basis",), reference_fields=("drift_item",),
    )
)


class RuleCheck(Payload):
    """The result of checking one rule at one snapshot, with the true numbers.

    detector.rules writes one finding per module pair that breaks the rule, and at most
    max_candidates_per_detector of them per rule and snapshot. This note states what the cap may have
    cut: ``module_pairs`` pairs break the rule with ``violations`` imports, and ``findings_written``
    of the pairs are findings. A view reads the count of violations from here.
    """

    rule_id: str
    violations: int  # violating imports
    module_pairs: int  # one finding each, unless the cap cut it
    findings_written: int


register(KindSpec("rule.check", (2,), "state", RuleCheck, 3, "The true number of violations of one rule at one snapshot."))


class DriftCauseEntry(Payload):
    change: str  # "pr:14808" or "commit:<sha12>", the change_id of the change note
    lines: int  # how many of the item's lines this change touched last
    pr: int | None = None
    title: str = ""
    merged_at: str = ""  # ISO, or "" when the change note has none


class DriftCause(Payload):
    """The changes behind the new imports of a key pair, measured with git blame (drift.cause, docs/adr/0339).
    No model wrote any of it, and drift.item stays as it is.

    One note per key pair, in the frame of that pair. method: one plain sentence on how it was measured.
    asked: the drift items of the pair of the types new_usage and edge_targets that have at least one location
    (import lines at the later snapshot, path and line); found: of them the ones with at least one change.
    items: {"<id of the drift.item note>": at most 5 entries, the change with the most lines first, then the
    newest merge, then the change id; each {"change": "pr:14808" or "commit:<sha12>", "pr": 14808 or null,
    "title": the title of the change, "merged_at": ISO or "", "lines": how many of the item's lines this change
    last touched}}. Only items with at least one change are keys.
    A line counts for a change when git blame at to_commit, limited to the commits after from_commit
    (from_commit..to_commit), names a commit that a change note lists in its commits, or the merge commit of
    the pull request of a change. A line older than from_commit, a line whose commit no change names, a file
    that is missing at to_commit and a line past its end have no cause.
    No name, login or e-mail of a person: only the change id, its pull request number, title and merge time.
    """

    from_commit: str
    to_commit: str
    method: str
    asked: int
    found: int
    items: dict[str, list[DriftCauseEntry]] = Field(default_factory=dict)


register(KindSpec("drift.cause", (2,), "state", DriftCause, 3,
                  "The changes that last touched the new import lines of a drift item, by git blame."))
