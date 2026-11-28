"""feed.scan: results of third-party scanners, read from SARIF 2.1.0 files.

The files are listed in ``sarif`` of the repo configuration. When the list is empty, the file
``<CHECKY_DATA>/sarif/<repo>.sarif`` is used if it exists. No file, no notes: ``import.scan`` then
reports the repo as not analysed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from checky.board.model import ALWAYS, subject
from checky.config import _expand, data_dir, project_root
from checky.runner.manifest import RunContext, Thinker
from checky.sources import hash_files, short

MAX_FINDINGS = 2000
LEVELS = {"error": "high", "warning": "medium", "note": "low", "none": "info"}
RANK = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
_PACKAGE = re.compile(r"^Package '([^']+)' is vulnerable to")


class FeedScan(Thinker):
    id = "feed.scan"
    version = "1.0.0"
    type = "feeder"
    level = 0
    stage = 4
    frame = "repo"
    produces = ("scan.finding",)

    def fingerprint(self, ctx: RunContext) -> list[str]:
        head = ctx.snapshot_frames()[-1].commit if ctx.snapshot_frames() else ""
        return [hash_files(sarif_files(ctx)), head or ""]

    def run(self, ctx: RunContext) -> None:
        files = sarif_files(ctx)
        if not files:
            ctx.log("no SARIF file configured or found, nothing to feed (the repo counts as not analysed)")
            return
        snaps = ctx.snapshot_frames()
        head = snaps[-1] if snaps else None
        found: dict[tuple, dict[str, Any]] = {}
        for file in files:
            try:
                doc = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, ValueError) as err:
                ctx.reject("scan.finding", f"{file.name} is not readable JSON: {err}")
                continue
            for finding in read_sarif(doc, ctx.repo.repo_path()):
                found.setdefault((finding["tool"], finding["rule_id"], finding["path"], finding["line"], finding["package"]), finding)
        ordered = sorted(found.values(), key=lambda f: (RANK.get(f["severity"], 5), f["path"], f["rule_id"], f["line"] or 0,
                                                       f["package"] or "", f["tool"]))
        kept, dropped = ordered[:MAX_FINDINGS], len(ordered) - MAX_FINDINGS
        for f in kept:
            where = f["path"] or ctx.repo.name
            payload = {k: v for k, v in f.items() if k != "end"}
            loc: dict[str, Any] = {"path": f["path"], "commit": head.commit if head else ""}
            if f["line"]:
                loc.update(start=f["line"], end=f["end"] or f["line"])
            loc = {k: v for k, v in loc.items() if v not in ("", None)}
            about = f" in {f['package']}" if f["package"] else ""
            ctx.emit(ctx.note("scan.finding", f"{f['tool']} reports {f['rule_id']} ({f['severity'] or 'no severity'}){about} in {where}.",
                              [subject("file", f["path"]) if f["path"] else subject("repo", ctx.repo.name)], payload,
                              valid_from=head.date if head and head.date else ALWAYS, locator=loc or {"path": where}))
        ctx.log(f"{len(kept)} findings from {len(files)} file(s), {max(dropped, 0)} dropped by the cap of {MAX_FINDINGS}")


def sarif_files(ctx: RunContext) -> list[Path]:
    if ctx.repo.sarif:
        paths = [Path(_expand(p)).expanduser() for p in ctx.repo.sarif]
        paths = [p if p.is_absolute() else project_root() / p for p in paths]
    else:
        paths = [data_dir() / "sarif" / f"{ctx.repo.name}.sarif"]
    return sorted(p for p in paths if p.is_file())


def read_sarif(doc: dict[str, Any], repo_path: Path) -> list[dict[str, Any]]:
    out = []
    for run in doc.get("runs") or []:
        driver = (run.get("tool") or {}).get("driver") or {}
        tool = driver.get("name") or "unknown"
        rules = driver.get("rules") or []
        for result in run.get("results") or []:
            rule = result.get("rule") or {}
            index = result.get("ruleIndex")
            rule_def = rules[index] if isinstance(index, int) and 0 <= index < len(rules) else {}
            rule_id = result.get("ruleId") or rule.get("id") or rule_def.get("id") or "unknown"
            props = {**(rule_def.get("properties") or {}), **(result.get("properties") or {})}
            message = ((result.get("message") or {}).get("text") or "").strip()
            location = next(iter(result.get("locations") or []), {}).get("physicalLocation") or {}
            region = location.get("region") or {}
            score = _number(props.get("security-severity"))
            level = result.get("level") or (rule_def.get("defaultConfiguration") or {}).get("level") or "warning"
            package = _PACKAGE.match(message)
            out.append({
                "tool": tool, "rule_id": str(rule_id), "severity": severity(score, props, level), "message": short(message, 500),
                "path": relative_path((location.get("artifactLocation") or {}).get("uri") or "", repo_path),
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


def relative_path(uri: str, repo_path: Path) -> str:
    """The path inside the repo. A scanner that ran on a checkout writes the absolute file:// path."""
    path = uri.removeprefix("file://")
    root = str(repo_path.resolve()).rstrip("/") + "/"
    return path.removeprefix(root).removeprefix("./")
