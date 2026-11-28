"""Configuration: one YAML file per repo, plus shared defaults for personas and ranking.

An org file (``config/orgs/<org>.yaml``) groups repos: repo files by name, repos written inline, and repos
found on GitHub by ``checky org discover``. Each member is still a repo with its own board and export.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

ROOT = Path(__file__).resolve().parents[2]  # the repository root when run from a checkout


def project_root() -> Path:
    return Path(os.environ.get("CHECKY_ROOT", ROOT))


def load_env(path: Path | None = None) -> None:
    """Read KEY=VALUE lines from .env into the environment. Existing variables win. Values are never printed."""
    path = path or Path(os.environ.get("CHECKY_ENV_FILE", project_root() / ".env"))
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def data_dir() -> Path:
    """Where boards, clones and caches live. Outside the repository, because they are large."""
    return Path(os.environ.get("CHECKY_DATA", project_root() / ".checky")).expanduser()


class SnapshotConfig(BaseModel):
    label: str
    ref: str | None = None  # a ref to resolve at run time
    before: str | None = None  # the last commit before this date (YYYY-MM-DD)
    commit: str | None = None  # a pinned commit
    key: bool = True  # False: a light snapshot, only metrics and drift are computed for it
    # True: a ``before`` date with no commit before it drops the snapshot, and the pairs that name it, instead
    # of stopping the run. The t0 an org gives its members has it: a repo younger than the cutoff has head only.
    optional: bool = False


class SourceRoot(BaseModel):
    path: str  # glob relative to the repo root, for example "*/src/main/java"
    language: str
    role: str = "production"  # production | test


class ModulePattern(BaseModel):
    """First matching pattern wins. ``{module}`` captures one path segment, ``**`` any rest."""

    pattern: str
    name: str = "{module}"
    group: str = ""


NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
# The first segment of a dashboard URL is a repo name, so these would shadow its own routes (/api, /login,
# /logout, /org) or the app itself.
RESERVED_NAMES = frozenset({"api", "checky", "login", "logout", "org"})


def _not_reserved(name: str) -> str:
    if name.lower() in RESERVED_NAMES:
        raise ValueError(f"the name {name!r} is reserved ({', '.join(sorted(RESERVED_NAMES))})")
    return name


class RepoConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str = Field(pattern=NAME_PATTERN)  # also a folder name under results/
    display_name: str = ""
    path: str  # may use ${CHECKY_REPOS}
    github: str | None = None  # "owner/name"
    default_ref: str = "HEAD"
    history_since: str = "2023-01-01"
    cutoff: str = "2025-03-01"  # the date of the before/after comparison
    snapshots: list[SnapshotConfig] = Field(default_factory=list)
    quarterly_since: str | None = None  # add a light snapshot at every quarter start since this date
    compare: list[list[str]] = Field(default_factory=lambda: [["t0", "head"]])  # pairs of snapshot labels
    languages: list[str] = Field(default_factory=lambda: ["java"])
    source_roots: list[SourceRoot] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)
    generated: list[str] = Field(default_factory=list)
    test_patterns: list[str] = Field(default_factory=list)
    modules: list[ModulePattern] = Field(default_factory=list)
    typescript: dict[str, Any] = Field(default_factory=dict)  # {"tsconfig": path, "aliases": {...}}
    rules: list[dict[str, Any]] = Field(default_factory=list)
    personas: list[dict[str, Any]] = Field(default_factory=list)
    questions: list[dict[str, Any]] = Field(default_factory=list)  # saved questions
    github_cache: str | None = None  # folder with pulls.jsonl, issues.jsonl, runs.jsonl, releases.jsonl
    sarif: list[str] = Field(default_factory=list)  # SARIF files of third-party scanners
    limits: dict[str, Any] = Field(default_factory=dict)

    _name = field_validator("name")(_not_reserved)

    def repo_path(self) -> Path:
        return Path(_expand(self.path)).expanduser()

    def cache_path(self) -> Path:
        if self.github_cache:
            return Path(_expand(self.github_cache)).expanduser()
        return data_dir() / "github-cache" / self.name

    def limit(self, key: str, default: Any) -> Any:
        return self.limits.get(key, DEFAULT_LIMITS.get(key, default))

    def module_of(self, path: str) -> tuple[str | None, str]:
        """Module name and group for a file path, or (None, "")."""
        for compiled, pattern in _compiled(self):
            match = compiled.match(path)
            if match:
                groups = match.groupdict()
                name = pattern.name
                for key, value in groups.items():
                    name = name.replace("{" + key + "}", value)
                return name, pattern.group
        return None, ""

    def role_of(self, path: str) -> str:
        """production | test | generated | other, from the configured patterns."""
        if _any_match(path, self.exclude):
            return "other"
        if _any_match(path, self.generated):
            return "generated"
        if _any_match(path, self.test_patterns):
            return "test"
        for root in self.source_roots:
            if _under(path, root.path):
                return root.role
        return "other"

    def language_of(self, path: str) -> str | None:
        suffix = path.rsplit(".", 1)[-1].lower() if "." in path else ""
        language = {"java": "java", "ts": "typescript", "tsx": "typescript"}.get(suffix)
        return language if language in self.languages else None


DEFAULT_LIMITS: dict[str, Any] = {
    "judge_top_n": 10,  # findings per snapshot a model judges
    "triage_top_n": 40,  # findings per snapshot the decision model pre-sorts
    "briefing_top_n": 10,
    "max_candidates_per_detector": 40,
    "cochange_max_files": 50,
    "adr_max_changepoints": 4,
}


def _expand(value: str) -> str:
    def repl(match: re.Match[str]) -> str:
        key = match.group(1)
        if key == "CHECKY_REPOS":
            return os.environ.get(key, str(data_dir() / "repos"))
        if key == "CHECKY_ROOT":
            return str(project_root())
        if key == "CHECKY_DATA":
            return str(data_dir())
        return os.environ.get(key, "")

    return re.sub(r"\$\{(\w+)\}", repl, value)


def _pattern_to_regex(pattern: str) -> re.Pattern[str]:
    out = []
    for part in re.split(r"(\{\w+\}|\*\*/|\*\*|\*)", pattern):
        if not part:
            continue
        if part.startswith("{") and part.endswith("}"):
            out.append(f"(?P<{part[1:-1]}>[^/]+)")
        elif part == "**/":
            out.append("(?:.*/)?")
        elif part == "**":
            out.append(".*")
        elif part == "*":
            out.append("[^/]*")
        else:
            out.append(re.escape(part))
    return re.compile("^" + "".join(out) + "$")


_compiled_cache: dict[tuple[tuple[str, str, str], ...], list[tuple[re.Pattern[str], ModulePattern]]] = {}


def _compiled(cfg: RepoConfig) -> list[tuple[re.Pattern[str], ModulePattern]]:
    # Keyed by the patterns themselves. A key by object identity is wrong: the id of a freed
    # configuration can be given to a new one, which then reads the patterns of the old one.
    key = tuple((p.pattern, p.name, p.group) for p in cfg.modules)
    if key not in _compiled_cache:
        _compiled_cache[key] = [(_pattern_to_regex(p.pattern), p) for p in cfg.modules]
    return _compiled_cache[key]


@lru_cache(maxsize=4096)
def _glob_regex(pattern: str) -> re.Pattern[str]:
    return _pattern_to_regex(pattern) if ("**" in pattern or "{" in pattern) else re.compile(fnmatch.translate(pattern))


def _any_match(path: str, patterns: list[str]) -> bool:
    return any(_glob_regex(p).match(path) for p in patterns)


def _under(path: str, root_glob: str) -> bool:
    return bool(_glob_regex(root_glob.rstrip("/") + "/**").match(path))


def config_dir() -> Path:
    return Path(os.environ.get("CHECKY_CONFIG", project_root() / "config"))


def load_yaml(path: Path) -> Any:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _repo_file(name_or_path: str) -> Path:
    path = Path(name_or_path)
    return config_dir() / "repos" / f"{name_or_path}.yaml" if not path.suffix else path


def _finish(cfg: RepoConfig) -> RepoConfig:
    if not cfg.display_name:
        cfg.display_name = cfg.name
    if not cfg.personas:
        cfg.personas = load_yaml(config_dir() / "personas.yaml").get("personas", [])
    return cfg


def _load_repo_file(path: Path) -> RepoConfig:
    return _finish(RepoConfig.model_validate(load_yaml(path)))


def load_repo(name_or_path: str) -> RepoConfig:
    """A repo file by name or path. A name without a file is looked up among the members of the org files,
    so every command also works for a repo that is written inline in an org or was discovered. An org file
    that cannot be read is skipped: a typo in one org must not turn every unknown name into its traceback."""
    path = _repo_file(name_or_path)
    if path.exists() or Path(name_or_path).suffix:
        return _load_repo_file(path)
    unreadable = []
    for org_file in sorted((config_dir() / "orgs").glob("*.yaml")):
        try:
            members = resolve_org(load_org(str(org_file)))
        # what reading an org can raise: the file or a listed repo file (OSError, YAMLError, ValidationError,
        # also for a file that is no mapping), the members (OrgError), a cut-off discovery cache (JSONDecodeError)
        except (OSError, yaml.YAMLError, ValidationError, OrgError, json.JSONDecodeError) as err:
            unreadable.append(f"{org_file.name} ({type(err).__name__})")
            continue
        for member in members:
            if member.cfg.name == name_or_path:
                return member.cfg
    skipped = f"; could not read {', '.join(unreadable)}" if unreadable else ""
    raise FileNotFoundError(f"no repo {name_or_path!r}: neither {path} nor a member of an org in "
                            f"{config_dir() / 'orgs'}{skipped}")


# ---- orgs ----


class DiscoverConfig(BaseModel):
    """Filters over the cached list of the repos of the GitHub org, applied when the org file is loaded."""

    include: list[str] = Field(default_factory=lambda: ["*"])  # fnmatch on the repo name
    exclude: list[str] = Field(default_factory=list)
    archived: bool = False  # True: archived repos are members too
    forks: bool = False
    limit: int | None = None  # at most this many discovered members, the first by name


class LinksConfig(BaseModel):
    ignore: list[str] = Field(default_factory=list)


class OrgConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str = Field(pattern=NAME_PATTERN)
    display_name: str = ""
    github: str | None = None  # the login of the GitHub org or user, needed only for discovery
    defaults: dict[str, Any] = Field(default_factory=dict)  # a partial repo file for inline and discovered repos
    repos: list[str | dict[str, Any]] = Field(default_factory=list)
    discover: DiscoverConfig | None = None
    links: LinksConfig = Field(default_factory=LinksConfig)

    _name = field_validator("name")(_not_reserved)

    @field_validator("defaults")
    @classmethod
    def _own_fields_stay_per_repo(cls, value: dict[str, Any]) -> dict[str, Any]:
        shared = sorted({"name", "github", "path"} & set(value))
        if shared:
            raise ValueError(f"defaults cannot set {', '.join(shared)}: each repo has its own")
        return value


@dataclass
class OrgMember:
    cfg: RepoConfig
    source: Literal["file", "inline", "discovered"]

    @property
    def name(self) -> str:
        return self.cfg.name


class OrgError(ValueError):
    pass


def load_org(name_or_path: str) -> OrgConfig:
    path = Path(name_or_path)
    if not path.suffix:
        path = config_dir() / "orgs" / f"{name_or_path}.yaml"
    org = OrgConfig.model_validate(load_yaml(path))
    if not org.display_name:
        org.display_name = org.name
    return org


def org_cache_path(org: str) -> Path:
    """The list of the repos of the GitHub org, written only by ``checky org discover``."""
    return data_dir() / "org-cache" / org / "repos.jsonl"


def read_org_cache(org: str) -> list[dict[str, Any]] | None:
    path = org_cache_path(org)
    if not path.exists():
        return None
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _member_config(org: OrgConfig, entry: dict[str, Any], base: dict[str, Any] | None = None) -> RepoConfig:
    merged = {"path": f"${{CHECKY_REPOS}}/{entry.get('name', '')}", **(base or {}), **org.defaults, **entry}
    if "snapshots" not in merged:
        # RepoConfig itself has no snapshots, and a repo without them analyses nothing. A repo file always
        # names them. Here the org gives every member the usual two.
        cutoff = merged.get("cutoff", RepoConfig.model_fields["cutoff"].default)
        merged["snapshots"] = [{"label": "t0", "before": cutoff, "optional": True}, {"label": "head"}]
    return _finish(RepoConfig.model_validate(merged))


def _discovered(org: OrgConfig, rows: list[dict[str, Any]], taken: set[str], unnamed: dict[str, str],
                say: Callable[[str], None]) -> list[dict[str, Any]]:
    """The cached rows the filters let through, by name, without the repos the file already lists: ``taken``
    holds their GitHub names, ``unnamed`` the names (with their source) of the listed repos without one."""
    rule = org.discover or DiscoverConfig()
    out = []
    for row in sorted(rows, key=lambda r: r["name"]):
        name = row["name"]
        if not any(fnmatch.fnmatchcase(name, p) for p in rule.include):
            continue
        if any(fnmatch.fnmatchcase(name, p) for p in rule.exclude):
            continue
        if (row.get("archived") and not rule.archived) or (row.get("fork") and not rule.forks):
            continue
        if (row.get("full_name") or "").lower() in taken:
            continue
        if name in unnamed:
            # A repo file such as kafka.yaml often has a path and no GitHub name, so the listed repo may be
            # this one. The file names it, so it keeps the name. Skipped before the limit like the repos
            # above, so it takes no place of another discovered repo.
            say(f"{org.name}: skipped the discovered repo {row.get('full_name') or name}, the listed repo {name} "
                f"({unnamed[name]}) has its name")
            continue
        if not re.match(NAME_PATTERN, name) or name.lower() in RESERVED_NAMES:
            say(f"{org.name}: skipped the discovered repo {row.get('full_name') or name}, its name cannot be a repo name")
            continue
        out.append(row)
    return out[:rule.limit] if rule.limit is not None else out


def resolve_org(org: OrgConfig, say: Callable[[str], None] | None = None) -> list[OrgMember]:
    """The repos of an org: listed ones in the order of the file, then the discovered ones by name.

    A listed repo wins over a discovered one with the same GitHub name, and over a discovered one with its
    name when it has no GitHub name to compare. Two members with the same name are an error otherwise: two
    listed ones, or a listed one whose GitHub name says it is another repo than the discovered one. They would
    share one board and one export.
    """
    say = say or (lambda _m: None)
    members: list[OrgMember] = []
    for entry in org.repos:
        if isinstance(entry, str):
            members.append(OrgMember(_load_repo_file(_repo_file(entry)), "file"))
        else:
            if not entry.get("name"):
                raise OrgError(f"{org.name}: a repo entry without a name: {entry}")
            # HEAD of a clone made by `git clone` never moves on `git fetch`, so under watch the repo would stay
            # at the commit it was cloned at. origin/HEAD follows the default branch of the remote. A repo with
            # a GitHub name is cloned from it (ensure_clone), so its clone has origin/HEAD.
            base = {"default_ref": "origin/HEAD"} if entry.get("github") else None
            members.append(OrgMember(_member_config(org, entry, base), "inline"))
    by_name: dict[str, OrgMember] = {}
    for member in members:
        if member.name in by_name:
            raise OrgError(f"{org.name}: the repo {member.name} is listed twice")
        by_name[member.name] = member
    if org.discover is not None:
        rows = read_org_cache(org.name)
        if rows is None:
            say(f"{org.name}: no list of discovered repos in {org_cache_path(org.name)}, run checky org discover")
        taken = {m.cfg.github.lower() for m in members if m.cfg.github}
        unnamed = {m.name: m.source for m in members if not m.cfg.github}
        for row in _discovered(org, rows or [], taken, unnamed, say):
            other = by_name.get(row["name"])
            if other is not None:
                # Both name a GitHub repo and not the same one: skipping either would drop a repo unnoticed.
                raise OrgError(f"{org.name}: the repo name {row['name']} is both {other.cfg.github} "
                               f"({other.source}) and the discovered {row['full_name']}; rename the listed one or "
                               f"add {row['name']} to discover.exclude")
            branch = row.get("default_branch")
            base = {"default_ref": f"origin/{branch}"} if branch else {}
            member = OrgMember(_member_config(org, {"name": row["name"], "github": row["full_name"]}, base),
                               "discovered")
            by_name[member.name] = member
            members.append(member)
    return members


def load_ranking(repo: RepoConfig | None = None) -> dict[str, Any]:
    """Ranking weights: config/ranking.yaml, overridden by ``ranking:`` in the repo file."""
    ranking = load_yaml(config_dir() / "ranking.yaml")
    override = getattr(repo, "ranking", None) if repo else None
    if isinstance(override, dict):
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(ranking.get(key), dict):
                ranking[key] = {**ranking[key], **value}
            else:
                ranking[key] = value
    return ranking


def board_path(repo: str) -> Path:
    return Path(os.environ.get("CHECKY_BOARDS", data_dir() / "boards")).expanduser() / f"{repo}.sqlite"
