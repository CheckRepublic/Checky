"""Configuration: one YAML file per repo, plus shared defaults for personas and ranking."""

from __future__ import annotations

import fnmatch
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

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
    # the last commit before 00:00 UTC of (the UTC day of the head commit minus this many days). 0: the day before
    days_before_head: int | None = None
    key: bool = True  # False: a light snapshot, only metrics and drift are computed for it


class SourceRoot(BaseModel):
    path: str  # glob relative to the repo root, for example "*/src/main/java"
    language: str
    role: str = "production"  # production | test


class ModulePattern(BaseModel):
    """First matching pattern wins. ``{module}`` captures one path segment, ``**`` any rest."""

    pattern: str
    name: str = "{module}"
    group: str = ""


class RepoConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")  # also a folder name under results/
    display_name: str = ""
    path: str  # may use ${CHECKY_REPOS}
    github: str | None = None  # "owner/name"
    default_ref: str = "HEAD"
    history_since: str = "2023-01-01"
    cutoff: str = "2025-03-01"  # the date of the before/after comparison
    snapshots: list[SnapshotConfig] = Field(default_factory=list)
    quarterly_since: str | None = None  # add a light snapshot at every quarter start since this date
    daily_light: int = 0  # add that many light snapshots, one per day before the day of days_before_head 0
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
    reviews: str | None = None  # the review log, default <data dir>/reviews/<name>.jsonl
    github_cache: str | None = None  # folder with pulls.jsonl, issues.jsonl, runs.jsonl, releases.jsonl
    sarif: list[str] = Field(default_factory=list)  # SARIF files of third-party scanners
    limits: dict[str, Any] = Field(default_factory=dict)
    # a demo: default_ref names a local branch that `checky demo-step` moves along this ref, one commit a time
    demo_upstream: str | None = None

    def repo_path(self) -> Path:
        return Path(_expand(self.path)).expanduser()

    def cache_path(self) -> Path:
        if self.github_cache:
            return Path(_expand(self.github_cache)).expanduser()
        return data_dir() / "github-cache" / self.name

    def reviews_path(self) -> Path:
        """The log of the verdicts humans gave on derived decisions (``checky.reviews``)."""
        if self.reviews:
            return Path(_expand(self.reviews)).expanduser()
        return data_dir() / "reviews" / f"{self.name}.jsonl"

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
        language = {"java": "java", "ts": "typescript", "tsx": "typescript", "go": "go", "php": "php"}.get(suffix)
        return language if language in self.languages else None


DEFAULT_LIMITS: dict[str, Any] = {
    "judge_top_n": 10,  # findings per snapshot a model judges
    "triage_top_n": 40,  # findings per snapshot the decision model pre-sorts
    "briefing_top_n": 10,
    "max_candidates_per_detector": 40,
    "cochange_max_files": 50,
    # tokens one run of adr.retro may use. Enough for the first run over the history of Artemis since 2023
    # (about 4 million tokens, 6 USD), so a rebuild ends in one round. The USD budget still stops it (docs/adr/0266)
    "adr_budget_tokens": 5_000_000,
    "adr_ask": True,  # False: adr.retro keeps what is answered and asks no new occasion (`checky review`)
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


def load_repo(name_or_path: str) -> RepoConfig:
    path = Path(name_or_path)
    if not path.suffix:
        path = config_dir() / "repos" / f"{name_or_path}.yaml"
    data = load_yaml(path)
    cfg = RepoConfig.model_validate(data)
    if not cfg.display_name:
        cfg.display_name = cfg.name
    if not cfg.personas:
        cfg.personas = load_yaml(config_dir() / "personas.yaml").get("personas", [])
    return cfg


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
