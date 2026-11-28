"""feed.docs: documented architecture decisions and API description files in the repo.

Decisions are read at the head snapshot, and a decision file that only an earlier snapshot holds is read
there and marked as superseded (docs/adr/0235). API descriptions are read at every snapshot. Both come out of this one
thinker (one catalogue row), in the repo frame. A consumer picks the API description of its snapshot
through ``payload.commit``.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from checky.board.model import ALWAYS, Frame, subject
from checky.gitrepo import TreeEntry, iso_utc
from checky.runner.manifest import RunContext, Thinker
from checky.sources import repo_url, short

ADR_FOLDERS = {"adr", "adrs", "decisions", "architecture-decisions"}
NOT_A_DECISION = {"readme", "index", "_index"}  # index and template files inside a decision folder
SPEC_SUFFIXES = (".yaml", ".yml", ".json")
SPEC_MAX_BYTES = 5_000_000
SPEC_PEEK = 4096
METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
SECTION_LIMIT = 2000
_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:[Tt ]\d{2}:\d{2}(?::\d{2}(?:[.,]\d+)?)?(?:[Zz]|[+-]\d{2}:?\d{2})?)?")
_STATUS_LINE = re.compile(r"^\W*status\W*:\s*(.+)$", re.IGNORECASE)
# the word may stand in Markdown emphasis: "_Rejected_", "**Accepted**"
_STATUS_WORD = re.compile(r"[\W_]*(accepted|approved|proposed|draft|pending|discussion|rejected|superseded|deprecated|obsolete)(?![a-z])")
_TASK_MARKER = re.compile(r"^\s*(?:(?:[-+*]|\d+[.)])\s+)?\[[ xX]\]\s+")
_DATE_LINE = re.compile(r"^\W*date\W*:\s*(.+)$", re.IGNORECASE)
_PEEK = re.compile(r'^\s*["\']?(openapi|swagger)["\']?\s*:', re.MULTILINE)


class FeedDocs(Thinker):
    id = "feed.docs"
    version = "1.4.0"
    type = "feeder"
    level = 0
    stage = 3
    frame = "repo"
    sources = ("git clone",)
    produces = ("adr", "api.spec")

    def fingerprint(self, ctx: RunContext) -> list[str]:
        return sorted({f.commit for f in ctx.snapshot_frames() if f.commit})

    def run(self, ctx: RunContext) -> None:
        snaps = ctx.snapshot_frames()
        if not snaps:
            ctx.log("no snapshot configured, nothing to read")
            return
        self._decisions(ctx, snaps)
        specs: dict[str, dict[str, Any] | None] = {}  # blob -> parsed spec, so a file is parsed once
        seen: set[str] = set()
        for frame in snaps:
            if frame.commit not in seen:
                seen.add(frame.commit)
                self._api_specs(ctx, frame, specs)
        adrs = sum(n.kind == "adr" for n in ctx.notes)
        ctx.log(f"{adrs} decisions, {len(ctx.notes) - adrs} API descriptions")

    # ---- decisions ----

    def _decisions(self, ctx: RunContext, snaps: list[Frame]) -> None:
        """The decision files at the head, then those an earlier snapshot still had: a decision the team
        removed is part of the record too. It is written as superseded, from the last snapshot that holds it."""
        seen: set[str] = set()  # paths and file names already written: a moved file is no removed decision
        ids: set[str] = set()
        later = None
        for frame in reversed(snaps):
            found = sorted(e.path for e in ctx.git.ls_tree(frame.commit) if is_decision_path(e.path))
            gone = renamed_away(ctx.git.path, frame.commit, later.commit) if later else set()
            paths = [p for p in found if p not in seen and Path(p).name not in seen and p not in gone]
            seen.update(found)
            seen.update(Path(p).name for p in found)
            stems = [Path(p).stem for p in paths]
            for path in paths:
                text = ctx.read_file(path, frame.commit)
                parsed = parse_decision(text, Path(path).stem)
                date = parsed["date"] or first_commit_date(ctx.git.path, frame.commit, path)
                if not date:
                    ctx.reject("adr", f"{path}: no date in the file and none in the history")
                    continue
                stem = Path(path).stem
                adr_id = stem if stems.count(stem) == 1 and stem not in ids else path.rsplit(".", 1)[0]
                ids.add(adr_id)
                # a removed decision that was in force no longer holds. One that was only proposed never did.
                status = "superseded" if later and parsed["status"] == "accepted" else parsed["status"]
                payload = {"adr_id": adr_id, "title": parsed["title"], "origin": "documented",
                           "adr_status": status, "date": date, "context": parsed["context"],
                           "decision": parsed["decision"], "consequences": parsed["consequences"], "path": path}
                summary = f"Documented decision \"{short(parsed['title'], 90)}\" ({status}, {date}) in {path}"
                if later:
                    payload["removed_after"] = frame.label
                    summary += f", removed from the repo between {frame.label} and {later.label}"
                ctx.emit(ctx.note("adr", summary + ".", [subject("adr", adr_id), subject("file", path)], payload,
                                  valid_from=f"{date}T00:00:00Z" if len(date) == 10 else date,
                                  status=_note_status(status),
                                  locator=_locator(ctx, frame.commit, path, len(text.splitlines()))))
            later = frame

    # ---- API descriptions ----

    def _api_specs(self, ctx: RunContext, frame: Frame, cache: dict[str, dict[str, Any] | None]) -> None:
        for entry in ctx.git.ls_tree(frame.commit):
            if not is_spec_candidate(entry):
                continue
            if entry.blob not in cache:
                cache[entry.blob] = parse_spec(ctx.git.read_blob(entry.blob), entry.path)
            spec = cache[entry.blob]
            if spec is None:
                continue
            endpoints = spec["endpoints"]
            payload = {"path": entry.path, "format": "openapi", "endpoints": len(endpoints), "commit": frame.commit,
                       "version": spec["version"]}
            summary = f"API description {entry.path} lists {len(endpoints)} endpoints at {frame.label} ({frame.commit[:7]})."
            ctx.emit(ctx.note("api.spec", summary, [subject("file", entry.path)], payload,
                              valid_from=frame.date or ALWAYS, attachment={"endpoints": endpoints},
                              locator=_locator(ctx, frame.commit, entry.path, spec["lines"])))


def is_decision_path(path: str) -> bool:
    parts = path.lower().split("/")
    name = parts[-1]
    if not name.endswith((".md", ".markdown")) or not ADR_FOLDERS.intersection(parts[:-1]):
        return False
    stem = name.rsplit(".", 1)[0]
    return stem not in NOT_A_DECISION and "template" not in stem


def is_spec_candidate(entry: TreeEntry) -> bool:
    low = entry.path.lower()
    return (low.endswith(SPEC_SUFFIXES) and entry.size <= SPEC_MAX_BYTES and "node_modules/" not in low
            and not low.endswith("package-lock.json"))


def _locator(ctx: RunContext, commit: str, path: str, lines: int) -> dict[str, Any]:
    loc: dict[str, Any] = {"commit": commit, "path": path, "start": 1, "end": max(lines, 1)}
    if ctx.repo.github:
        loc["url"] = f"{repo_url(ctx.repo.github)}/blob/{commit}/{path}"
    return loc


def _note_status(adr_status: str) -> str:
    return {"accepted": "active", "proposed": "proposed", "superseded": "superseded", "rejected": "rejected"}[adr_status]


def renamed_away(clone: Path, older: str, newer: str) -> set[str]:
    """Paths of ``older`` that ``newer`` holds under another name, as Git detects renames. Read only."""
    out = subprocess.run(["git", "-C", str(clone), "diff", "--name-status", "-M", "--diff-filter=R", "-z", older, newer],
                         capture_output=True, text=True, timeout=300).stdout.split("\0")
    # with -z a rename is three fields: the status ("R100"), the old path, the new path
    return {out[i + 1] for i in range(0, len(out) - 2, 3) if out[i].startswith("R")}


def first_commit_date(clone: Path, commit: str, path: str) -> str | None:
    """Time of the first commit that added the file, following renames. Read only."""
    out = subprocess.run(["git", "-C", str(clone), "log", "--diff-filter=A", "--follow", "--format=%ct", commit, "--", path],
                         capture_output=True, text=True, timeout=300).stdout.split()
    return iso_utc(out[-1]) if out else None


# ---- reading a decision record ----


def parse_decision(text: str, stem: str) -> dict[str, str | None]:
    meta, body = _front_matter(text)
    sections: list[tuple[str, int, list[str]]] = []  # lower-case heading, level, lines
    preamble: list[str] = []
    title = ""
    fenced = False
    for line in body.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        match = None if fenced else _HEADING.match(line)
        if match:
            level, heading = len(match.group(1)), match.group(2).strip()
            if not title and level == 1:
                title = heading
                continue
            known = _section_name(heading) is not None
            if known or not sections or level <= sections[-1][1]:
                sections.append((heading.lower(), level, []))
                continue
        (sections[-1][2] if sections else preamble).append(line)
    named: dict[str, str] = {}
    for heading, _, lines in sections:
        name = _section_name(heading)
        if name and name not in named:
            named[name] = "\n".join(lines).strip()
    status_text = str(meta.get("status") or "") or _status_line(named.get("status", "")) or _find(_STATUS_LINE, preamble)
    date_text = str(meta.get("date") or "") or _find(_DATE_LINE, preamble) or _first_line(named.get("date", ""))
    context, decision, consequences = (named.get(k, "") for k in ("context", "decision", "consequences"))
    if not (context or decision):  # a free-form note: the first paragraphs stand in
        paragraphs = _paragraphs([*preamble, *(line for _, _, lines in sections for line in lines)])
        context, decision = (paragraphs + ["", ""])[:2]
    return {
        "title": _clean_title(title or str(meta.get("title") or "") or stem.replace("-", " ").replace("_", " ")),
        "status": normalise_status(status_text), "date": _decision_date(date_text),
        "context": context[:SECTION_LIMIT], "decision": decision[:SECTION_LIMIT],
        "consequences": consequences[:SECTION_LIMIT],
    }


def _decision_date(text: str) -> str | None:
    match = _DATE.search(text)
    if not match:
        return None
    value = match.group()
    if len(value) == 10:
        return value
    try:
        parsed = datetime.fromisoformat(value.upper())
    except ValueError:
        return None
    return parsed.replace(tzinfo=parsed.tzinfo or UTC).astimezone(UTC).isoformat().replace("+00:00", "Z")


def _front_matter(text: str) -> tuple[dict[str, Any], str]:
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end > 0:
            try:
                meta = yaml.safe_load(text[4:end])
            except yaml.YAMLError:
                meta = None
            if isinstance(meta, dict):
                return {str(k).lower(): v for k, v in meta.items()}, text[end + 4:]
    return {}, text


def _section_name(heading: str) -> str | None:
    low = heading.lower().strip(" :*")
    if low == "status":
        return "status"
    if low == "date":
        return "date"
    if low.startswith("context"):
        return "context"
    if low in ("decision", "the decision") or low.startswith("decision outcome"):
        return "decision"
    if low.startswith("consequences"):
        return "consequences"
    return None


def _status_line(text: str) -> str:
    """The line of a status section that states the status. A section that lists the choices as tasks
    ("- [ ] Accepted", "- [x] Rejected") states the checked one. Else it is the first line."""
    checked = [line.strip() for line in text.splitlines() if re.match(r"\s*(?:(?:[-+*]|\d+[.)])\s+)?\[[xX]\]\s+", line)]
    # only a checked status word counts: "- [x] Review completed" under "Rejected" is no status
    choices = [line for line in checked if _STATUS_WORD.match(_TASK_MARKER.sub("", line.lower()))]
    return choices[0] if choices else _first_line(text)


def _first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def _find(pattern: re.Pattern[str], lines: list[str]) -> str:
    for line in lines[:40]:
        match = pattern.match(line.strip())
        if match:
            return match.group(1)
    return ""


def _paragraphs(lines: list[str]) -> list[str]:
    out, current = [], []
    for line in [*lines, ""]:
        if line.strip() and not _STATUS_LINE.match(line.strip()) and not _DATE_LINE.match(line.strip()):
            current.append(line.strip())
        elif current:
            out.append(" ".join(current))
            current = []
    return out


def _clean_title(title: str) -> str:
    title = re.sub(r"^(adr[\s-]*)?\d+\s*[.:)-]\s*", "", title.strip(), flags=re.IGNORECASE)
    title = re.sub(r"^adr[\s-]*\d+\s*", "", title, flags=re.IGNORECASE)
    return title.strip(" *_`") or "Untitled decision"


def normalise_status(text: str) -> str:
    text = _TASK_MARKER.sub("", re.sub(r"<[^>]*>", "", text.lower()))
    leading = re.search(r"[a-z]+", text)
    first = leading.group() if leading else ""
    if first in {"superseded", "deprecated", "obsolete"}:
        return "superseded"
    if first == "rejected":
        return "rejected"
    if first in {"proposed", "draft", "pending", "discussion"}:
        return "proposed"
    return "accepted"


# ---- reading an API description ----


def _mapping_entries(node: yaml.Node | None):
    if isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            if isinstance(key, yaml.ScalarNode):
                yield key, value


def _operation_lines(raw: bytes) -> dict[tuple[str, str], int]:
    """Source lines of operation keys in YAML mappings, including JSON flow mappings."""
    try:
        root = yaml.compose(raw, Loader=_YAML_LOADER)
    except yaml.YAMLError:
        return {}
    lines: dict[tuple[str, str], int] = {}
    paths = next((value for key, value in reversed(list(_mapping_entries(root))) if key.value == "paths"), None)
    for route, item in _mapping_entries(paths):
        for method, op in _mapping_entries(item):
            if method.value in METHODS and isinstance(op, yaml.MappingNode):
                key = (route.value, method.value)
                if method.start_mark.index > route.start_mark.index:
                    lines[key] = method.start_mark.line + 1
                else:
                    lines.pop(key, None)
    return lines


def parse_spec(raw: bytes, path: str) -> dict[str, Any] | None:
    """Endpoints of an OpenAPI or Swagger file, or None when the file is something else."""
    name = path.lower().rsplit("/", 1)[-1]
    head = raw[:SPEC_PEEK].decode("utf-8", errors="replace")
    if not ("openapi" in name or "swagger" in name or _PEEK.search(head)):
        return None
    try:
        doc = json.loads(raw) if path.lower().endswith(".json") else yaml.load(raw, Loader=_YAML_LOADER)
    except (ValueError, yaml.YAMLError):
        return None
    if not isinstance(doc, dict) or not ("openapi" in doc or "swagger" in doc):
        return None
    paths = doc.get("paths")
    lines = _operation_lines(raw) if isinstance(paths, dict) and paths else {}
    endpoints = []
    for route, item in (paths.items() if isinstance(paths, dict) else ()):
        if not isinstance(item, dict):
            continue
        for method in METHODS:
            op = item.get(method)
            if isinstance(op, dict):
                endpoints.append({"method": method.upper(), "path": str(route), "operation_id": str(op.get("operationId") or ""),
                                  "line": lines.get((str(route), method))})
    endpoints.sort(key=lambda e: (e["path"], e["method"]))
    return {"version": str(doc.get("openapi") or doc.get("swagger")), "endpoints": endpoints,
            "lines": len(raw.splitlines())}
