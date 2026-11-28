"""``checky fetch <repo>``: copy pull requests, issues, CI runs, releases and deployments of a public
GitHub repo into the cache folder as JSON lines. The feeders ``feed.github`` and ``feed.ci`` read them.

Only the public repo name goes to the API. Files are written whole (temp file, then rename), so a failed or
interrupted run leaves the old file in place. One failing endpoint does not stop the others, a rate limit does.

A pull request merged in the last 60 days of the list also gets ``approved``: did a review approve it at or
before the merge? That is one request per pull request, asked once: the next fetch takes the answer from the
old file.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx
import typer

from checky.config import RepoConfig, load_repo
from checky.sources import read_jsonl

WHAT = ("pulls", "issues", "runs", "releases", "deployments")
PER_PAGE = 100
BODY_LIMIT = 4000
BODY_MAX = 65536  # the longest text GitHub stores for a pull request
MAX_RUNS = 1000
MAX_DEPLOYMENTS = 300
MAX_TAG_PAGES = 30
REVIEW_DAYS = 60  # approvals are read for the pull requests merged in this many days before the newest merge
_SHA = re.compile(r"^[0-9a-f]{40}$")


class RateLimited(Exception):
    """The API says no more requests for now. The command stops instead of waiting."""

    rows: list[dict] | None = None  # set when the list is complete and only a detail of some rows is missing


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


@dataclass
class Response:
    status: int
    headers: dict[str, str]  # keys in lower case
    data: Any


class Transport(Protocol):
    name: str

    def get(self, path: str, params: dict[str, Any] | None = None) -> Response: ...


def _json_or_text(body: str) -> Any:
    try:
        return json.loads(body) if body.strip() else None
    except json.JSONDecodeError:
        return body.strip()


class GhTransport:
    """The ``gh`` command line tool, with the login of the person who runs it."""

    name = "gh api"

    def get(self, path: str, params: dict[str, Any] | None = None) -> Response:
        target = path + ("?" + urlencode(params) if params else "")
        try:
            proc = subprocess.run(["gh", "api", "-i", target], capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired as err:  # no answer: the same as a failed request
            raise ApiError(0, "gh api timed out after 180 seconds") from err
        return parse_gh_output(proc.stdout, proc.stderr)


def parse_gh_output(stdout: str, stderr: str = "") -> Response:
    """``gh api -i`` prints the status line, the headers, an empty line and the body, also for errors."""
    text = stdout.replace("\r\n", "\n")
    if not text.startswith("HTTP/"):
        raise ApiError(0, (stderr or text or "no answer from gh").strip()[:300])
    head, _, body = text.partition("\n\n")
    lines = head.split("\n")
    status = int(lines[0].split()[1])
    headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
    return Response(status, headers, _json_or_text(body))


class HttpTransport:
    """Plain HTTPS. Uses ``GITHUB_TOKEN`` when it is set, otherwise the anonymous limit applies."""

    name = "https"

    def __init__(self, client: httpx.Client | None = None):
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": "checky-fetch"}
        token = os.environ.get("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.client = client or httpx.Client(base_url="https://api.github.com", headers=headers, timeout=60)

    def get(self, path: str, params: dict[str, Any] | None = None) -> Response:
        try:
            reply = self.client.get("/" + path.lstrip("/"), params=params)
        except httpx.HTTPError as err:  # no connection, timeout: the same as a failed request
            raise ApiError(0, f"{type(err).__name__}: {err}"[:300]) from err
        return Response(reply.status_code, {k.lower(): v for k, v in reply.headers.items()}, _json_or_text(reply.text))


def make_transport() -> Transport:
    """``gh`` when it is installed and logged in, otherwise plain HTTPS."""
    if shutil.which("gh"):
        try:
            probe = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True, timeout=60)
        except (subprocess.TimeoutExpired, OSError):  # no answer, or gh cannot be started: the same as not logged in
            return HttpTransport()
        if probe.returncode == 0:
            return GhTransport()
    return HttpTransport()


# ---- paging ----


def _message(data: Any) -> str:
    return str(data.get("message") if isinstance(data, dict) else data)[:300]


def get_ok(transport: Transport, path: str, params: dict[str, Any] | None = None) -> Response:
    """One request. Raises RateLimited or ApiError unless the answer is 200."""
    reply = transport.get(path, params)
    remaining = reply.headers.get("x-ratelimit-remaining")
    limited = reply.status == 429 or (
        reply.status == 403
        and (remaining == "0" or "retry-after" in reply.headers or "rate limit" in _message(reply.data).lower())
    )
    if limited:
        raise RateLimited(f"rate limit reached ({_message(reply.data)}); reset at {_reset(reply.headers)}")
    if reply.status != 200:
        raise ApiError(reply.status, _message(reply.data))
    if remaining is not None and remaining.isdigit() and int(remaining) <= 1:
        # the answer is good, but the next request would fail: hand the data over and stop at the next call
        reply.headers["x-checky-exhausted"] = _reset(reply.headers)
    return reply


def _reset(headers: dict[str, str]) -> str:
    stamp = headers.get("x-ratelimit-reset", "")
    return time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(int(stamp))) if stamp.isdigit() else "unknown"


def pages(transport: Transport, path: str, params: dict[str, Any], key: str | None = None) -> Iterator[list[dict]]:
    """Yield the items of page 1, 2, ... until a page is short. The caller may stop earlier."""
    page = 1
    while True:
        reply = get_ok(transport, path, {**params, "per_page": PER_PAGE, "page": page})
        items = reply.data.get(key, []) if key and isinstance(reply.data, dict) else reply.data
        if not isinstance(items, list):
            raise ApiError(reply.status, "unexpected answer")
        yield items
        if len(items) < PER_PAGE:
            return
        if "x-checky-exhausted" in reply.headers:
            raise RateLimited(f"rate limit reached; reset at {reply.headers['x-checky-exhausted']}")
        page += 1


def newest_first(transport: Transport, path: str, params: dict[str, Any], since: str, limit: int | None = None,
                 key: str | None = None) -> list[dict]:
    """Items created on or after ``since``, newest first, at most ``limit``. The API sorts by creation date,
    so the walk ends at the first item that is older."""
    out: list[dict] = []
    seen: set[Any] = set()  # a new item shifts the pages, so the same item can come twice
    for items in pages(transport, path, params, key):
        for item in items:
            if (item.get("created_at") or "")[:10] < since:
                return out
            if item.get("id") is not None:
                if item["id"] in seen:
                    continue
                seen.add(item["id"])
            out.append(item)
            if limit and len(out) >= limit:
                return out
    return out


# ---- rows: the fields the feeders read (see GithubItem, CiRun and DeployEvent in checky.kinds) ----


def _item_row(item: dict) -> dict[str, Any]:
    user = item.get("user") or {}
    return {
        "number": item["number"], "title": item.get("title") or "", "body": (item.get("body") or "")[:BODY_LIMIT],
        "author": user.get("login") or "", "author_type": "Bot" if user.get("type") == "Bot" else "User",
        "labels": sorted(label["name"] for label in item.get("labels") or []), "state": item.get("state") or "",
        "created_at": item.get("created_at") or "", "closed_at": item.get("closed_at"),
        "merged_at": item.get("merged_at"), "url": item.get("html_url") or "",
    }


def pull_row(item: dict) -> dict[str, Any]:
    row = _item_row(item)
    # A pull request text is often longer than the limit: a template first, then the words of the author. What
    # follows the limit is kept apart, so readers of "body" stay as they are and a credit at the end is not lost.
    row["body_rest"] = (item.get("body") or "")[BODY_LIMIT:BODY_MAX]
    # the API also fills this field for an open pull request (merged_at is null there), so it only counts when merged
    row["merge_commit_sha"] = item.get("merge_commit_sha") if item.get("merged_at") else None
    row["approved"] = None  # not known from the list, see add_approvals
    return row


def run_row(item: dict) -> dict[str, Any]:
    return {
        "run_id": item["id"], "workflow": item.get("name") or item.get("path") or "",
        "conclusion": item.get("conclusion") or item.get("status") or "", "head_sha": item.get("head_sha") or "",
        "created_at": item.get("created_at") or "", "event": item.get("event") or "", "url": item.get("html_url") or "",
    }


def release_row(item: dict, tags: dict[str, str]) -> dict[str, Any]:
    target = item.get("target_commitish") or ""
    sha = tags.get(item.get("tag_name") or "") or (target if _SHA.match(target) else "")
    return {
        "type": "release", "name": item.get("tag_name") or item.get("name") or "", "sha": sha,
        "created_at": item.get("published_at") or item.get("created_at") or "", "environment": None,
        "url": item.get("html_url") or "", "target": target,
    }


def deployment_row(item: dict) -> dict[str, Any]:
    return {
        "type": "deployment", "name": item.get("environment") or "", "sha": item.get("sha") or "",
        "created_at": item.get("created_at") or "", "environment": item.get("environment"),
        "url": item.get("url") or "",
    }


# ---- endpoints ----


def fetch_pulls(t: Transport, repo: str, since: str, folder: Path, **_: Any) -> list[dict]:
    old = read_jsonl(folder / "pulls.jsonl")
    items = newest_first(t, f"repos/{repo}/pulls", {"state": "all", "sort": "created", "direction": "desc"}, since)
    rows = sorted((pull_row(i) for i in items), key=lambda r: r["number"])
    try:
        add_approvals(t, repo, rows, old)
    except RateLimited as err:
        err.rows = rows  # the list is complete: it is written, and the approvals not read yet stay null
        raise
    return rows


def add_approvals(t: Transport, repo: str, rows: list[dict], old: list[dict]) -> None:
    """Set ``approved`` on the merged rows. An answer in the old file is kept without a request. The pull
    requests merged in the REVIEW_DAYS days before the newest merge are asked, the newest merge first. All
    other rows stay null."""
    known = {r.get("number"): r["approved"] for r in old if r.get("merged_at") and r.get("approved") is not None}
    merged = [r for r in rows if r["merged_at"]]
    for row in merged:
        row["approved"] = known.get(row["number"])
    if not merged:
        return
    newest = datetime.fromisoformat(max(r["merged_at"] for r in merged))
    start = (newest - timedelta(days=REVIEW_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ask = [r for r in merged if r["approved"] is None and r["merged_at"] >= start]
    for row in sorted(ask, key=lambda r: (r["merged_at"], r["number"]), reverse=True):
        reviews = [r for items in pages(t, f"repos/{repo}/pulls/{row['number']}/reviews", {}) for r in items]
        # an approval that came after the merge did not let the change in, so it does not count
        row["approved"] = any(r["state"] == "APPROVED" and r["submitted_at"] <= row["merged_at"] for r in reviews)


def fetch_issues(t: Transport, repo: str, since: str, meta: dict, **_: Any) -> list[dict]:
    if meta.get("has_issues") is False:
        return []  # the issues endpoint then lists only pull requests, which come from fetch_pulls
    items = newest_first(t, f"repos/{repo}/issues", {"state": "all", "sort": "created", "direction": "desc"}, since)
    return sorted((_item_row(i) for i in items if "pull_request" not in i), key=lambda r: r["number"])


def fetch_runs(t: Transport, repo: str, since: str, meta: dict, **_: Any) -> list[dict]:
    items = newest_first(t, f"repos/{repo}/actions/runs", {"branch": meta["default_branch"]}, since,
                         limit=MAX_RUNS, key="workflow_runs")
    return sorted((run_row(i) for i in items), key=lambda r: (r["created_at"], r["run_id"]))


def _tag_shas(t: Transport, repo: str) -> dict[str, str]:
    tags: dict[str, str] = {}
    for n, items in enumerate(pages(t, f"repos/{repo}/tags", {})):
        tags.update({i["name"]: i["commit"]["sha"] for i in items})
        if n + 1 >= MAX_TAG_PAGES:
            break
    return tags


def fetch_releases(t: Transport, repo: str, since: str, **_: Any) -> list[dict]:
    items = [i for i in newest_first(t, f"repos/{repo}/releases", {}, since) if not i.get("draft")]
    tags = _tag_shas(t, repo) if items else {}
    return sorted((release_row(i, tags) for i in items), key=lambda r: (r["created_at"], r["name"]))


def fetch_deployments(t: Transport, repo: str, since: str, **_: Any) -> list[dict]:
    items = newest_first(t, f"repos/{repo}/deployments", {}, since, limit=MAX_DEPLOYMENTS)
    return sorted((deployment_row(i) for i in items), key=lambda r: (r["created_at"], r["name"], r["sha"]))


ENDPOINTS: dict[str, Callable[..., list[dict]]] = {
    "pulls": fetch_pulls, "issues": fetch_issues, "runs": fetch_runs,
    "releases": fetch_releases, "deployments": fetch_deployments,
}


def write_jsonl(path: Path, rows: list[dict]) -> None:
    """Whole file or nothing: write a temp file next to the target, then rename it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    os.replace(tmp, path)


def run_fetch(cfg: RepoConfig, what: list[str], since: str, transport: Transport,
              say: Callable[[str], None] = print) -> int:
    """Fetch the named endpoints into the cache folder. Returns 0, or 1 when something failed or the rate limit hit."""
    if not cfg.github:
        say(f"{cfg.name}: the configuration has no 'github' name, nothing to fetch")
        return 1
    folder = cfg.cache_path()
    failed = False
    try:
        info = get_ok(transport, f"repos/{cfg.github}").data
        meta = {"default_branch": info.get("default_branch") or "HEAD", "has_issues": info.get("has_issues")}
    except RateLimited as err:
        say(f"stopped: {err}")
        return 1
    except ApiError as err:
        say(f"{cfg.github}: cannot read the repository ({err})")
        return 1
    say(f"{cfg.github} via {transport.name}, since {since}, into {folder}")
    for name in what:
        started = time.monotonic()
        try:
            rows = ENDPOINTS[name](transport, cfg.github, since=since, meta=meta, folder=folder)
        except RateLimited as err:
            if err.rows is None:
                say(f"{name}: stopped, {err}. The file was not changed. Remaining endpoints were not tried.")
            else:
                write_jsonl(folder / f"{name}.jsonl", err.rows)
                say(f"{name}: {len(err.rows)} rows, then stopped, {err}. The approvals not read yet stay empty. "
                    "Remaining endpoints were not tried.")
            return 1
        except ApiError as err:
            unavailable = err.status in (403, 404, 410)
            say(f"{name}: {'not available' if unavailable else 'failed'} ({err}), file not changed")
            failed = failed or not unavailable
            continue
        write_jsonl(folder / f"{name}.jsonl", rows)
        say(f"{name}: {len(rows)} rows, {time.monotonic() - started:.1f}s")
    return 1 if failed else 0


def register(app: typer.Typer) -> None:
    @app.command("fetch")
    def fetch(
        repo: str = typer.Argument(..., help="Name of a file in config/repos, or a path to a YAML file."),
        what: str = typer.Option(",".join(WHAT), "--what", help=f"Comma-separated: {', '.join(WHAT)}."),
        since: str | None = typer.Option(None, "--since", help="YYYY-MM-DD. Default: history_since of the repo."),
    ) -> None:
        """Download pull requests, issues, CI runs, releases and deployments from GitHub into the cache."""
        cfg = load_repo(repo)
        wanted = [w.strip() for w in what.split(",") if w.strip()]
        unknown = [w for w in wanted if w not in ENDPOINTS]
        if unknown:
            raise typer.BadParameter(f"unknown: {', '.join(unknown)}. Choose from {', '.join(WHAT)}.")
        if since and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", since):
            raise typer.BadParameter("use the form YYYY-MM-DD", param_hint="--since")
        code = run_fetch(cfg, wanted, since or cfg.history_since, make_transport(), typer.echo)
        if code:
            raise typer.Exit(code)
