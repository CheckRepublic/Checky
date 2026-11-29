"""Kinds of build stage 4: CI and releases, scanner results, test map, API surface, answers."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from checky.kinds import KindSpec, Payload, register


class CiRun(Payload):
    run_id: int
    workflow: str
    conclusion: str  # success | failure | cancelled | ...
    head_sha: str
    created_at: str
    event: str = ""
    url: str = ""


register(
    KindSpec(
        "ci.run", (0,), "event", CiRun, 4, "One CI run on the default branch.",
        half_life_days=30, needs_locator=True, export=False,
    )
)


class DeployEvent(Payload):
    type: str  # release | deployment
    name: str  # tag or environment
    sha: str = ""
    created_at: str
    environment: str | None = None  # deployments only. A test environment is not production
    url: str = ""


register(
    KindSpec(
        "deploy.event", (0,), "event", DeployEvent, 4, "A release or an entry of the deployments API.",
        half_life_days=90, needs_locator=True,
    )
)


class ScanFinding(Payload):
    tool: str
    revision: str | None = None
    rule_id: str
    severity: str = ""
    message: str = ""
    path: str = ""
    line: int | None = None
    package: str | None = None
    advisory: str | None = None


register(
    KindSpec(
        "scan.finding", (0,), "state", ScanFinding, 4, "One result of a third-party scanner (SARIF).",
        export=False,
    )
)


class CodeTestMap(Payload):
    """Attachment: {"file_tests": {production path: [test paths]}, "http_tests": {production path: [test paths]},
    "endpoints": {production path: {"total", "compared", "called"}}, "by_name": {production path: [test paths]}}.

    A direct reference only, of two kinds: a test file imports the production file (file_tests), or a test
    file calls one of its endpoints over HTTP (http_tests). endpoints says how many endpoints a file has,
    how many of them have a path that could be compared with a call, and for how many a call was read.
    http_tests, endpoints and http_called_files exist only for a snapshot with an api.surface note. by_name
    is a test file with the name of the production file: no reference. No coverage measurement.
    See docs/adr/0273.
    """

    tests: int
    referenced_files: int  # a direct reference of either kind
    unreferenced_files: int
    imported_files: int | None = None
    http_called_files: int | None = None


register(KindSpec("code.test_map", (1,), "state", CodeTestMap, 4, "Which test refers to which file."))


class ApiSurface(Payload):
    """Attachment: {"endpoints": [{"method", "path", "file", "line", "handler", "module", "source"}]}.

    source is annotation | spec. line is null when the source position is unknown.
    A Java path expression that could not be resolved has "unresolved_path": true.
    """

    commit: str
    endpoints: int
    by_module: dict[str, int] = Field(default_factory=dict)
    by_source: dict[str, int] = Field(default_factory=dict)


register(
    KindSpec("api.surface", (1,), "state", ApiSurface, 4, "The HTTP endpoints at one snapshot.", export_attachment=True)
)


class Answer(Payload):
    """The answer to a question: a view spec plus relations to every note it shows.

    A question that got no answer has an answer note without blocks, and ``error`` says why. It shows
    nothing: a view says "no answer" with the reason (docs/views.md).
    """

    question: str  # note id of the question
    title: str
    blocks: list[dict[str, Any]]
    persona: str = ""
    intent: str = ""
    model: str = ""
    error: str = ""  # set only when no view could be built


register(
    KindSpec(
        "answer", (4,), "state", Answer, 4, "A view built for one question.",
        text_fields=("title",), text_trees=("blocks",), reference_fields=("question",),
    )
)


class FlowFacts(Payload):
    """How pull requests flow from review to release, measured (flow.facts, docs/adr/0338). One note per repository.

    window_from / window_to: the first and the newest merge time of a change on the board. The current quarter is
    the quarter of window_to: no clock of the machine.

    reviews: None when the board has no change.review note, else {"months": 12, "from", "to", "prs", "thin",
    "points", "merge_time"}. The twelve months end at the newest merge of a pull request of a person (no bot)
    with a review record, and from is twelve calendar months before it. prs counts those pull requests, thin the
    thinly reviewed among them (the rule of review.depth). points has one entry per pull request, sorted by lines
    then comments: {"lines": changed lines, "comments": review comments (the inline comments of people),
    "thin": bool, "minutes": from opening to merge, or None}. A point has no number, no title and no author.
    merge_time: {"median_minutes", "p90_minutes", "buckets": [{"label", "prs"}]} over the points with minutes,
    with the buckets "under 1 hour", "1 to 4 hours", "4 to 24 hours", "1 to 3 days", "3 to 7 days",
    "over 7 days" in this order. A lower limit belongs to its bucket: 60 minutes is "1 to 4 hours".

    release: None when the board has no deploy.event of type "release", else {"releases", "last": {"name",
    "date"}, "unreleased", "rows"}. A release is a name; its date is the earliest created_at of a release event
    with that name. unreleased counts the merged changes whose change.release is empty. rows has one entry per UTC
    calendar quarter with a merged change, oldest first: {"quarter": "2026-Q3", "changes", "median_days",
    "p90_days", "releases", "partial"}. changes counts the merged changes of the quarter that are in a release
    with a known date; median_days and p90_days are the days from the merge to that date (None without such a
    change); releases counts the releases published in the quarter; partial is true for the quarter of
    window_to. A change whose release name has no release event, and a change merged before the first release
    on the board, are left out of the lead time: what released it is not known.

    Counts, times and booleans only: no login, name, e-mail hash or key of a person (docs/adr/0314).
    """

    window_from: str
    window_to: str
    reviews: dict[str, Any] | None = None
    release: dict[str, Any] | None = None


register(
    KindSpec(
        "flow.facts", (3,), "state", FlowFacts, 4,
        "Each reviewed pull request as a point without identity, and the time from merge to release.",
    )
)


class ChangeHotspots(Payload):
    """The ranked hotspot files one merged change touched (change.hotspots, docs/adr/0351). One note per change
    of the last twelve months that touched at least one of them.

    snapshot: the label of the newest key snapshot; its ranked hotspot findings name the hotspot files, and
    ranked counts them. touched counts the files of this change among them. files has one entry per such file,
    by rank: {"name": the file name, "module", "rank" and "score" of its hotspot finding, "path", "finding": the
    id of that finding.ranked note}.
    """

    change_id: str
    pr_number: int | None = None
    title: str = ""
    merged_at: str
    snapshot: str
    ranked: int
    touched: int
    files: list[dict[str, Any]] = Field(default_factory=list)


register(
    KindSpec(
        "change.hotspots", (2,), "state", ChangeHotspots, 4,
        "For one merged change, the ranked hotspot files it touched.",
    )
)
