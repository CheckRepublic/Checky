"""Kinds of build stage 1: observations from Git, GitHub and the configuration, the parsed
code and the dependency graph."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from checky.kinds import KindSpec, Payload, register


class ChangedFile(Payload):
    path: str
    added: int = 0
    deleted: int = 0


class GitCommit(Payload):
    sha: str
    author_name: str
    author_key: str  # stable hash of the author e-mail, the e-mail itself is not stored
    author_date: str  # ISO, UTC
    subject: str
    body: str = ""  # cut to 2000 characters
    body_rest: str = ""  # the text after those 2000 characters, up to 20000 more
    pr_number: int | None = None  # from the last "(#123)" of the subject that has no double quote after it
    trailers: list[str] = Field(default_factory=list)  # for example "Co-authored-by: ..."
    files: list[ChangedFile] = Field(default_factory=list)  # at most 300 entries
    n_files: int = 0  # real number of changed files
    is_merge: bool = False


register(
    KindSpec(
        "git.commit", (0,), "event", GitCommit, 1, "One commit on the default branch.",
        half_life_days=180, needs_locator=True, export=False,
    )
)


class RepoSnapshot(Payload):
    """Attachment: {"files": [{"path", "blob", "size", "language", "role", "module"}]}.

    role is production | test | generated | other. module is null when no pattern matches.
    """

    label: str
    commit: str
    date: str
    files: int
    by_language: dict[str, dict[str, int]] = Field(default_factory=dict)  # language -> {files, bytes}
    by_role: dict[str, int] = Field(default_factory=dict)


register(
    KindSpec(
        "repo.snapshot", (0,), "state", RepoSnapshot, 1, "The file tree of the repo at one commit.",
        needs_locator=True,
    )
)


class GithubItem(Payload):
    number: int
    title: str
    body: str = ""  # cut to 4000 characters
    body_rest: str = ""  # pull requests only: the text after those 4000 characters
    author: str = ""
    author_type: str = "User"  # User | Bot
    labels: list[str] = Field(default_factory=list)
    state: str = ""
    created_at: str = ""
    closed_at: str | None = None
    merged_at: str | None = None
    merge_commit_sha: str | None = None  # pull requests only, and only when the pull request was merged
    # merged pull requests only: a review approved it at or before the merge. None: the reviews were not read
    approved: bool | None = None
    url: str = ""


register(
    KindSpec(
        "github.pull_request", (0,), "event", GithubItem, 1, "One pull request from the GitHub API.",
        half_life_days=365, needs_locator=True, export=False,
    )
)
register(
    KindSpec(
        "github.issue", (0,), "event", GithubItem, 1, "One issue from the GitHub API.",
        half_life_days=365, needs_locator=True, export=False,
    )
)


class PullReview(Payload):
    """How one merged pull request was reviewed, from the GraphQL API (``reviews.jsonl``, docs/adr/0280).

    People only: a bot is no reviewer, its inline comments are in bot_review_comments. The author's own replies
    in review threads are not counted. approvals and changes_requested count the latest approving or requesting
    review of each person. review_comments counts the inline comments of the latest 50 reviews:
    reviews_complete is false when there were more. comments counts the conversation, bots included.
    """

    number: int
    author: str = ""
    author_type: str = "User"  # User | Bot
    merged_by: str | None = None
    merged_by_type: str | None = None  # User | Bot, None when unknown
    created_at: str = ""
    merged_at: str | None = None
    additions: int = 0  # the whole pull request, tests and generated files included
    deletions: int = 0
    changed_files: int = 0
    approvals: int = 0
    approvers: list[str] = Field(default_factory=list)
    changes_requested: int = 0
    reviewers: list[str] = Field(default_factory=list)  # logins with a review, an approval or a change request
    review_comments: int = 0
    bot_review_comments: int = 0
    review_threads: int = 0
    comments: int = 0
    reviews: int = 0
    reviews_complete: bool = True
    url: str = ""


register(
    KindSpec(
        "github.review", (0,), "event", PullReview, 1, "How one merged pull request was reviewed.",
        half_life_days=365, needs_locator=True, export=False,
    )
)


class ModuleMap(Payload):
    """How files map to modules. Hand-written per repo, see config/repos/*.yaml."""

    patterns: list[dict[str, Any]]
    source_roots: list[dict[str, Any]] = Field(default_factory=list)


register(KindSpec("module.map", (0,), "decision", ModuleMap, 1, "Mapping from files to modules."))


class Rule(Payload):
    """An architecture rule. type is one of:

    allowed_access: other modules may use a module only through the listed sub-packages
      params: {"modules_under": path prefix, "allowed_subpackages": [...], "ignored": {module: [classes]}}
    forbidden_dependency: module ``from`` must not depend on module ``to``
      params: {"from": module, "to": module}
    """

    rule_id: str
    title: str
    type: str
    description: str = ""
    origin: str = "documented"  # documented | architecture_test
    source_path: str | None = None  # file in the repo that states the rule
    approximation: str = ""  # how the check differs from the original rule
    params: dict[str, Any] = Field(default_factory=dict)


register(KindSpec("rule", (0,), "decision", Rule, 1, "An architecture rule the repo states itself."))


class Persona(Payload):
    persona_id: str  # cto | engineer (docs/roles.md)
    title: str
    implicit_question: str
    levels: list[int] = Field(default_factory=list)
    top_n: int = 5
    start_view: list[str] = Field(default_factory=list)


register(KindSpec("persona", (0,), "decision", Persona, 1, "A reader role with its implicit question."))


class Question(Payload):
    text: str | None = None  # None: the implicit question of the persona
    persona: str = "cto"
    scope: str = ""  # for example "repo:artemis" or "module:exam"
    as_of: str | None = None
    intent: str = "question"
    saved: bool = False  # saved questions are answered again on every run


register(
    KindSpec("question", (0,), "event", Question, 4, "A question a reader asked or saved.", half_life_days=90)
)


class CodeSymbols(Payload):
    """Attachment: {"files": {path: FileSymbols}} with FileSymbols =

    {"language", "package", "loc", "complexity",
     "imports": [{"name", "line", "static", "wildcard"}],
     "types": [{"name", "kind", "start", "end"}],
     "functions": [{"name", "start", "end", "complexity"}],
     "refs": [{"name", "line"}]}   # type names used in the file, for same-package access
    """

    commit: str
    files: int
    parsed: int
    failed: int = 0
    by_language: dict[str, dict[str, int]] = Field(default_factory=dict)


register(KindSpec("code.symbols", (1,), "state", CodeSymbols, 1, "Imports, types and functions of every source file."))


class ModuleNode(Payload):
    name: str
    group: str = ""
    files: int = 0
    loc: int = 0


class ModuleEdge(Payload):
    src: str
    dst: str
    weight: int  # number of file-level references
    samples: list[dict[str, Any]] = Field(default_factory=list)  # up to 5 {"src_file","dst_file","line"}


class DependencyGraph(Payload):
    """Attachment (compact): {"files": [path], "file_module": [module index or -1],
    "modules": [name], "edges": [[src_file_index, dst_file_index, line, flag]]}
    flag 0 = resolved through an import, 1 = heuristic (same package, wildcard, index file).
    Only production code. Test files are in a second list "test_edges" with the same shape.
    """

    commit: str
    modules: list[ModuleNode]
    module_edges: list[ModuleEdge]
    resolution: dict[str, Any] = Field(default_factory=dict)  # resolved, external, unresolved, heuristic, rate


register(
    KindSpec(
        "code.dependency_graph", (1,), "state", DependencyGraph, 1,
        "Dependencies between files, summed up to modules.", export_attachment=True,
    )
)
