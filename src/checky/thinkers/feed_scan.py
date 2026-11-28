"""feed.scan: results of third-party scanners, read from SARIF 2.1.0 files.

The files are listed in ``sarif`` of the repo configuration. When the list is empty, the file
``<CHECKY_DATA>/sarif/<repo>.sarif`` is used if it exists. No file, no notes: ``import.scan`` then
reports the repo as not analysed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath
from subprocess import CalledProcessError
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

from checky.board.model import ALWAYS, canonical, subject
from checky.config import _expand, data_dir, project_root
from checky.runner.manifest import RunContext, Thinker
from checky.sources import hash_files, short

MAX_FINDINGS = 2000
LEVELS = {"error": "high", "warning": "medium", "note": "low", "none": "info"}
RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
_PACKAGE = re.compile(r"^Package '([^']+)' is vulnerable to")


class FeedScan(Thinker):
    id = "feed.scan"
    version = "1.2.1"
    type = "feeder"
    level = 0
    stage = 4
    frame = "repo"
    sources = ("scanner reports",)
    produces = ("scan.finding",)

    def fingerprint(self, ctx: RunContext) -> list[str]:
        files = sarif_files(ctx)
        head = ctx.snapshot_frames()[-1].commit if ctx.snapshot_frames() else ""
        return [hash_files([*files, *(sidecar(file) for file in files)]), head or ""]

    def run(self, ctx: RunContext) -> None:
        files = sarif_files(ctx)
        if not files:
            ctx.log("no SARIF file configured or found, nothing to feed (the repo counts as not analysed)")
            return
        snaps = ctx.snapshot_frames()
        head = snaps[-1].commit if snaps else None
        found: dict[tuple, dict[str, Any]] = {}
        commits: dict[str, str | None] = {}
        for file in files:
            try:
                doc = json.loads(file.read_text(encoding="utf-8"))
                fallback = sidecar(file).read_text(encoding="utf-8").strip() if sidecar(file).is_file() else None
            except (OSError, ValueError) as err:
                ctx.reject("scan.finding", f"{file.name}: {err}")
                continue
            for finding in read_sarif(doc, ctx.repo.repo_path(), fallback):
                revision = finding["revision"]
                if revision and revision not in commits:
                    commits[revision] = _revision_commit(ctx, revision)
                key = (commits.get(revision) or revision, finding["tool"], finding["rule_id"],
                       finding["path"], finding["line"], finding["package"])
                previous = found.get(key)
                if previous is None or _duplicate_order(finding) < _duplicate_order(previous):
                    found[key] = finding
        ordered = sorted(found.values(), key=lambda f: (
            not head or commits.get(f["revision"]) != head, RANK[f["severity"]], f["path"], f["rule_id"],
            f["line"] or 0, f["package"] or "", f["tool"], f["revision"] or "", canonical(f),
        ))
        kept, dropped = ordered[:MAX_FINDINGS], max(0, len(ordered) - MAX_FINDINGS)
        revisions: dict[str, tuple[str, dict[str, str]]] = {}
        line_counts: dict[str, int] = {}
        for f in kept:
            revision = f["revision"]
            resolved = commits.get(revision)
            if resolved and resolved not in revisions:
                revisions[resolved] = (ctx.git.commit_date(resolved),
                                       {entry.path: entry.blob for entry in ctx.git.ls_tree(resolved)})
            commit = resolved or revision
            date, tree = revisions.get(resolved, (ALWAYS, {}))
            loc = _verified_locator(ctx, f, commit, tree, line_counts)
            path = loc["path"] if loc else ""
            payload = {**f, "revision": commit, "path": path, "line": loc.get("start") if loc else None}
            del payload["end"]
            about = f" in {f['package']}" if f["package"] else ""
            suffix = ""
            if not commit:
                suffix = " (revision of the scan unknown)"
            elif commit != head:
                suffix = f" (scan of {commit}, not of head)"
            ctx.emit(ctx.note(
                "scan.finding", f"{f['tool']} reports {f['rule_id']} ({f['severity']}){about} in {path or ctx.repo.name}{suffix}.",
                [subject("file", path) if path else subject("repo", ctx.repo.name)],
                payload, valid_from=date, locator=loc,
            ))
        ctx.log(f"{len(kept)} findings from {len(files)} file(s), {dropped} dropped by the cap of {MAX_FINDINGS}")


def sidecar(file: Path) -> Path:
    return file.with_suffix(file.suffix + ".commit")


def _duplicate_order(finding: dict[str, Any]) -> tuple[int, str]:
    return (RANK[finding["severity"]], canonical(finding))


def _revision_commit(ctx: RunContext, revision: str) -> str | None:
    if re.fullmatch(r"[0-9a-fA-F]{4,64}", revision):
        try:
            return ctx.git.rev_parse(revision)
        except CalledProcessError:
            pass
    return None


def _verified_locator(ctx: RunContext, finding: dict[str, Any], commit: str | None,
                      tree: dict[str, str], line_counts: dict[str, int]) -> dict[str, Any] | None:
    path, start, end = (finding[k] for k in ("path", "line", "end"))
    blob = tree.get(path)
    if blob is None:
        return None
    if start is None and end is None:
        return {"commit": commit, "path": path}
    if end is None:
        end = start
    if type(start) is not int or type(end) is not int or start < 1 or end < start:
        return None
    if blob not in line_counts:
        line_counts[blob] = len(ctx.git.read_blob(blob).splitlines())
    if end > line_counts[blob]:
        return None
    return {"commit": commit, "path": path, "start": start, "end": end}


def sarif_files(ctx: RunContext) -> list[Path]:
    if ctx.repo.sarif:
        paths = [Path(_expand(p)).expanduser() for p in ctx.repo.sarif]
        paths = [p if p.is_absolute() else project_root() / p for p in paths]
    else:
        paths = [data_dir() / "sarif" / f"{ctx.repo.name}.sarif"]
    return sorted(p for p in paths if p.is_file())


def read_sarif(doc: dict[str, Any], repo_path: Path, fallback: str | None = None) -> list[dict[str, Any]]:
    out = []
    for run in doc.get("runs") or []:
        driver = (run.get("tool") or {}).get("driver") or {}
        tool = driver.get("name") or "unknown"
        rules = driver.get("rules") or []
        by_id = {rule["id"]: rule for rule in rules if "id" in rule}
        bases = run.get("originalUriBaseIds") or {}
        revisions = [entry for entry in run.get("versionControlProvenance") or [] if entry.get("revisionId")]
        for result in run.get("results") or []:
            kind = result.get("kind")
            if kind in {"pass", "notApplicable"} or (kind == "informational" and not result.get("level")):
                continue
            rule = result.get("rule") or {}
            index = result.get("ruleIndex", rule.get("index"))
            rule_def = rules[index] if isinstance(index, int) and 0 <= index < len(rules) else {}
            rule_id = result.get("ruleId") or rule.get("id") or rule_def.get("id") or "unknown"
            rule_def = by_id.get(rule_id, rule_def)
            props = {**(rule_def.get("properties") or {}), **(result.get("properties") or {})}
            message = ((result.get("message") or {}).get("text") or "").strip()
            location = next(iter(result.get("locations") or []), {}).get("physicalLocation") or {}
            region = location.get("region") or {}
            uri = _artifact_uri(location.get("artifactLocation") or {}, bases)
            path, revision = _scan_source(uri, repo_path, revisions, bases, fallback)
            score = _number(props.get("security-severity"))
            level = result.get("level") or (rule_def.get("defaultConfiguration") or {}).get("level") or "warning"
            package = _PACKAGE.match(message)
            out.append({
                "tool": tool, "rule_id": str(rule_id), "severity": severity(score, props, level), "message": short(message, 500),
                "path": path, "revision": revision,
                "line": region.get("startLine"), "end": region.get("endLine"),
                "package": props.get("package") or (package.group(1) if package else None),
                "advisory": props.get("advisory") or (str(rule_id) if package else None),
                "cvss": score, "level": level,
            })
    return out


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def severity(score: float | None, props: dict[str, Any], level: str) -> str:
    """CVSS score when the tool gives one, else a severity word in its properties, else the SARIF level."""
    if score is not None:
        return "critical" if score >= 9 else "high" if score >= 7 else "medium" if score >= 4 else "low" if score > 0 else "info"
    word = str(props.get("severity") or "").lower()
    return word if word in RANK else LEVELS.get(level, "medium")



def _artifact_uri(location: dict[str, Any], bases: dict[str, Any]) -> str:
    uri = location.get("uri") or ""
    base = location.get("uriBaseId")
    seen = set()
    while base in bases and base not in seen:
        seen.add(base)
        entry = bases[base]
        uri = urljoin(entry.get("uri") or "", uri)
        base = entry.get("uriBaseId")
    return uri


def _scan_source(uri: str, repo_path: Path, revisions: list[dict[str, Any]], bases: dict[str, Any],
                 fallback: str | None) -> tuple[str, str | None]:
    """Prefer the report's mapped scan root. Fall back to the configured clone for absolute paths."""
    mapped = []
    for entry in revisions:
        root = _file_path(_artifact_uri(entry.get("mappedTo") or {}, bases))
        path = relative_path(uri, root) if root.is_absolute() and _file_path(uri).is_absolute() else ""
        if path:
            mapped.append((len(root.parts), path, entry["revisionId"]))
    if mapped:
        depth, path, revision = max(mapped)
        if any(size == depth and other != revision for size, _, other in mapped):
            return path, None
        return path, revision
    distinct = {entry["revisionId"] for entry in revisions}
    revision = fallback or None
    if distinct:
        revision = next(iter(distinct)) if len(distinct) == 1 else None
    # A declared source root also gives the original location of a report copied from another checkout.
    source_root = _file_path(_artifact_uri({"uriBaseId": "%SRCROOT%"}, bases))
    path = relative_path(uri, source_root) if source_root.is_absolute() else ""
    return path or relative_path(uri, PurePosixPath(repo_path.resolve())), revision


def _file_path(uri: str) -> PurePosixPath:
    parts = urlsplit(uri)
    if parts.scheme not in ("", "file") or parts.netloc not in ("", "localhost"):
        return PurePosixPath()
    return PurePosixPath(unquote(parts.path))


def relative_path(uri: str, root: PurePosixPath) -> str:
    path = _file_path(uri)
    if path.is_absolute():
        if not path.is_relative_to(root):
            return ""
        path = path.relative_to(root)
    return path.as_posix() if path.parts and ".." not in path.parts else ""
