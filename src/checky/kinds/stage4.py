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
