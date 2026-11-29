"""``checky fetch <repo>``: copy pull requests, issues, CI runs, releases, deployments, the reviews of merged
pull requests and the discussion on them of a public GitHub repo into the cache folder as JSON lines. The
feeders ``feed.github``, ``feed.ci``, ``feed.pull_review`` and ``feed.discussion`` read them.

Only the public repo name goes to the API. Files are written whole (temp file, then rename), so a failed or
interrupted run leaves the old file in place. One failing endpoint does not stop the others, a rate limit does.

The reviews come from the GraphQL API, which needs a login: without ``gh`` and without ``GITHUB_TOKEN`` the
endpoint is not available and its file stays as it is (docs/adr/0280).

A pull request merged in the last 60 days of the list also gets ``approved``: did a review approve it at or
before the merge? That is one request per pull request, asked once: the next fetch takes the answer from the
old file.

The discussions (comments, review texts, inline comments and their reactions) are read for the merged pull
requests of ``reviews.jsonl``, also with GraphQL. A row of the old file is kept unless its pull request merged in
the last REVIEW_DAYS days, when new comments and reactions still come in (docs/adr/0315).
"""

from __future__ import annotations

import json
import logging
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

WHAT = ("pulls", "issues", "runs", "releases", "deployments", "reviews", "discussions")
PER_PAGE = 100
# Measured on Kafka and Artemis: a page of 50 pull requests costs 1 point and takes about 5 s. A page of 100 took
# 10 to 13 s, close to the time GitHub allows a query, and failed once.
REVIEW_PAGE = 50
REVIEW_MIN_PAGE = 12  # a query that times out is asked again with half the page, down to this size
REVIEW_NODES = 50  # the latest reviews per pull request; more than 50 occurred once in 400 pull requests
OPINION_NODES = 20  # reviewers with an approval or a change request, one entry each
BODY_LIMIT = 4000
BODY_MAX = 65536  # the longest text GitHub stores for a pull request
MAX_RUNS = 1000
MAX_DEPLOYMENTS = 300
MAX_TAG_PAGES = 30
REVIEW_DAYS = 60  # approvals are read for the pull requests merged in this many days before the newest merge
# Measured on Artemis and Kafka (docs/adr/0315): 10, 20 and 25 pull requests by number cost 5, 11 and 13 points and
# took 1.2 to 3.1 s. 25 gave an answer of 1 MB on Artemis; 20 keeps it below 0.8 MB.
DISCUSSION_PAGE = 20
DISCUSSION_MIN_PAGE = 5
DISCUSSION_NODES = 50  # conversation comments, reviews and review threads per pull request; more makes a row incomplete
THREAD_NODES = 20  # comments per review thread
# A comment often starts with a long quote or code, which the feeder removes before it cuts the words to 2,000
# characters (feed_discussion.TEXT_LIMIT): the raw body keeps room for that.
COMMENT_LIMIT = 8000
_SHA = re.compile(r"^[0-9a-f]{40}$")


class RateLimited(Exception):
    """The API says no more requests for now. The command stops instead of waiting."""

    rows: list[dict] | None = None  # set when the list is complete and only a detail of some rows is missing


class ApiError(Exception):
    rows: list[dict] | None = None  # set when a walk failed after some pages: what was read is still written

    def __init__(self, status: int, message: str):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


class LoginNeeded(ApiError):
    """An endpoint that only answers with a login, asked without one. That is "not available", unlike a 401
    for a token GitHub rejects, which is a failure the caller has to see."""


@dataclass
class Response:
    status: int
    headers: dict[str, str]  # keys in lower case
    data: Any


class Transport(Protocol):
    name: str

    def get(self, path: str, params: dict[str, Any] | None = None) -> Response: ...

    def graphql(self, query: str, variables: dict[str, Any]) -> Response: ...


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

    def graphql(self, query: str, variables: dict[str, Any]) -> Response:
        body = json.dumps({"query": query, "variables": variables})
        try:
            proc = subprocess.run(["gh", "api", "-i", "graphql", "--input", "-"], input=body, capture_output=True,
                                  text=True, timeout=180)
        except subprocess.TimeoutExpired as err:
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
        self.logged_in = bool(token)
        self.client = client or httpx.Client(base_url="https://api.github.com", headers=headers, timeout=60)

    def get(self, path: str, params: dict[str, Any] | None = None) -> Response:
        try:
            reply = self.client.get("/" + path.lstrip("/"), params=params)
        except httpx.HTTPError as err:  # no connection, timeout: the same as a failed request
            raise ApiError(0, f"{type(err).__name__}: {err}"[:300]) from err
        return Response(reply.status_code, {k.lower(): v for k, v in reply.headers.items()}, _json_or_text(reply.text))

    def graphql(self, query: str, variables: dict[str, Any]) -> Response:
        if not self.logged_in:  # GitHub refuses every anonymous GraphQL query, so none is sent
            raise LoginNeeded(401, "the GraphQL API needs a login: `gh auth login` or GITHUB_TOKEN")
        try:
            reply = self.client.post("/graphql", json={"query": query, "variables": variables})
        except httpx.HTTPError as err:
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


def _check_limit(reply: Response) -> None:
    remaining = reply.headers.get("x-ratelimit-remaining")
    limited = reply.status == 429 or (
        reply.status == 403
        and (remaining == "0" or "retry-after" in reply.headers or "rate limit" in _message(reply.data).lower())
    )
    if limited:
        raise RateLimited(f"rate limit reached ({_message(reply.data)}); reset at {_reset(reply.headers)}")


def get_ok(transport: Transport, path: str, params: dict[str, Any] | None = None) -> Response:
    """One request. Raises RateLimited or ApiError unless the answer is 200."""
    reply = transport.get(path, params)
    remaining = reply.headers.get("x-ratelimit-remaining")
    _check_limit(reply)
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


# GraphQL answers 200 also for a failed query and names the reason in "errors"
_GRAPHQL_STATUS = {"NOT_FOUND": 404, "FORBIDDEN": 403}


def _missing_alias(error: Any) -> bool:
    """A NOT_FOUND for one aliased pull request (``repository.p3``): that one is gone, the rest of the answer holds."""
    path = error.get("path") if isinstance(error, dict) else None
    return (error.get("type") == "NOT_FOUND" and isinstance(path, list) and len(path) == 2
            and path[0] == "repository" and isinstance(path[1], str) and re.fullmatch(r"p\d+", path[1]) is not None)


def graphql_ok(transport: Transport, query: str, variables: dict[str, Any],
               aliases: bool = False) -> tuple[dict[str, Any], bool]:
    """One GraphQL query. Returns its "data" and whether the budget is spent after it. Raises like ``get_ok``.
    ``aliases``: the query asks pull requests by alias, and a NOT_FOUND of one alias is no error (its data is null)."""
    reply = transport.graphql(query, variables)
    _check_limit(reply)
    errors = reply.data.get("errors") if isinstance(reply.data, dict) else None
    if errors and aliases:
        errors = [e for e in errors if not _missing_alias(e)] or None
    if errors and any(isinstance(e, dict) and e.get("type") == "RATE_LIMITED" for e in errors):
        raise RateLimited(f"rate limit reached ({_message(errors[0])}); reset at {_reset(reply.headers)}")
    if reply.status != 200:
        raise ApiError(reply.status, _message(reply.data))
    if errors or not isinstance(reply.data, dict) or not isinstance(reply.data.get("data"), dict):
        first = errors[0] if errors and isinstance(errors[0], dict) else {}
        raise ApiError(_GRAPHQL_STATUS.get(first.get("type"), reply.status), _message(first or reply.data))
    data = reply.data["data"]
    rate = data.get("rateLimit") or {}
    remaining = reply.headers.get("x-ratelimit-remaining")
    spent = (isinstance(rate.get("remaining"), int) and rate["remaining"] < max(1, rate.get("cost") or 1)) or (
        remaining is not None and remaining.isdigit() and int(remaining) <= 1)
    return data, spent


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


def _is_bot(actor: dict | None) -> bool:
    return bool(actor) and actor.get("__typename") == "Bot"


def review_row(node: dict) -> dict[str, Any]:
    """How one merged pull request was reviewed. Bots do not count as reviewers: on Artemis a review bot wrote more
    reviews than people did, and an automatic comment is no sign that a person read the change. Their inline
    comments are kept apart. The author's replies in a review thread are no review either."""
    author = node.get("author") or {}
    login = author.get("login") or ""
    merger = node.get("mergedBy")
    opinions = (node.get("latestOpinionatedReviews") or {}).get("nodes") or []
    people = [o for o in opinions if o.get("author") and not _is_bot(o["author"]) and o["author"].get("login") != login]
    approvers = sorted({o["author"]["login"] for o in people if o.get("state") == "APPROVED"})
    requesting = sorted({o["author"]["login"] for o in people if o.get("state") == "CHANGES_REQUESTED"})
    reviews = node.get("reviews") or {}
    shown = reviews.get("nodes") or []
    by_people = [r for r in shown if r.get("author") and not _is_bot(r["author"]) and r["author"].get("login") != login]
    return {
        "number": node["number"], "author": login, "author_type": "Bot" if _is_bot(author) else "User",
        "merged_by": merger.get("login") if merger else None,
        "merged_by_type": ("Bot" if _is_bot(merger) else "User") if merger else None,
        "created_at": node.get("createdAt") or "", "merged_at": node.get("mergedAt"),
        "additions": node.get("additions") or 0, "deletions": node.get("deletions") or 0,
        "changed_files": node.get("changedFiles") or 0,
        "approvals": len(approvers), "approvers": approvers, "changes_requested": len(requesting),
        "reviewers": sorted({r["author"]["login"] for r in by_people} | set(approvers) | set(requesting)),
        "review_comments": sum((r.get("comments") or {}).get("totalCount") or 0 for r in by_people),
        "bot_review_comments": sum((r.get("comments") or {}).get("totalCount") or 0 for r in shown
                                   if _is_bot(r.get("author"))),
        "review_threads": (node.get("reviewThreads") or {}).get("totalCount") or 0,
        "comments": (node.get("comments") or {}).get("totalCount") or 0,
        "reviews": reviews.get("totalCount") or 0,
        "reviews_complete": (reviews.get("totalCount") or 0) <= len(shown),
    }


def _reactions(node: dict) -> dict[str, int]:
    return {g["content"]: g["reactors"]["totalCount"] for g in node.get("reactionGroups") or []
            if g.get("content") and ((g.get("reactors") or {}).get("totalCount") or 0) > 0}


def _comment(node: dict, type_: str) -> dict[str, Any]:
    author = node.get("author")
    return {
        "id": node.get("id") or "", "type": type_, "author": (author or {}).get("login") or "",
        "author_type": "Bot" if _is_bot(author) else "User", "created_at": node.get("createdAt") or "",
        "body": (node.get("body") or "")[:COMMENT_LIMIT], "review_state": node.get("state") if type_ == "review" else None,
        "reactions": _reactions(node),
    }


def _cut(connection: dict | None) -> bool:
    """True when the connection holds more than came back. No inner paging: the row says it is incomplete."""
    connection = connection or {}
    return (connection.get("totalCount") or 0) > len(connection.get("nodes") or [])


def discussion_row(node: dict) -> dict[str, Any]:
    """The discussion of one merged pull request: the conversation, the texts of the reviews and the inline comments,
    each with its reactions. A review without text (an approval alone) is no comment. Bots are kept and marked, the
    feeder counts them apart."""
    author = node.get("author")
    threads = node.get("reviewThreads") or {}
    comments = [_comment(c, "conversation") for c in (node.get("comments") or {}).get("nodes") or []]
    comments += [_comment(r, "review") for r in (node.get("reviews") or {}).get("nodes") or []
                 if (r.get("body") or "").strip()]
    for thread in threads.get("nodes") or []:
        comments += [_comment(c, "inline") for c in (thread.get("comments") or {}).get("nodes") or []]
    complete = not any(_cut(node.get(key)) for key in ("comments", "reviews", "reviewThreads")) and not any(
        _cut(thread.get("comments")) for thread in threads.get("nodes") or [])
    return {
        "number": node["number"], "created_at": node.get("createdAt") or "", "merged_at": node.get("mergedAt"),
        "author": (author or {}).get("login") or "", "author_type": "Bot" if _is_bot(author) else "User",
        "reactions": _reactions(node), "complete": complete,
        "comments": sorted(comments, key=lambda c: (c["created_at"], c["id"])),
    }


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


REVIEWS_QUERY = """
query($owner: String!, $name: String!, $first: Int!, $cursor: String, $opinions: Int!, $reviews: Int!) {
  rateLimit { cost remaining resetAt }
  repository(owner: $owner, name: $name) {
    pullRequests(first: $first, after: $cursor, states: MERGED, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number createdAt mergedAt additions deletions changedFiles
        author { __typename login }
        mergedBy { __typename login }
        comments { totalCount }
        reviewThreads { totalCount }
        latestOpinionatedReviews(first: $opinions) { nodes { state author { __typename login } } }
        reviews(last: $reviews) { totalCount nodes { state author { __typename login } comments { totalCount } } }
      }
    }
  }
}
"""


def fetch_reviews(t: Transport, repo: str, since: str, **_: Any) -> list[dict]:
    """Merged pull requests created on or after ``since``, newest first like ``fetch_pulls``, one row each."""
    owner, name = repo.split("/", 1)
    rows: dict[int, dict] = {}  # a pull request merged during the walk shifts the pages, so one can come twice
    cursor, first = None, REVIEW_PAGE
    while True:
        try:
            data, spent = graphql_ok(t, REVIEWS_QUERY, {"owner": owner, "name": name, "first": first, "cursor": cursor,
                                                        "opinions": OPINION_NODES, "reviews": REVIEW_NODES})
        except ApiError as err:
            if err.status in (502, 504) and first > REVIEW_MIN_PAGE:  # GitHub stopped a slow query: ask for less
                first //= 2
                continue
            raise
        if not isinstance(data.get("repository"), dict):
            raise ApiError(404, f"no repository {repo}")
        found = data["repository"]["pullRequests"]
        for node in found["nodes"]:
            if (node.get("createdAt") or "")[:10] < since:
                return [rows[n] for n in sorted(rows)]
            rows.setdefault(node["number"], review_row(node))
        if not found["pageInfo"]["hasNextPage"]:
            return [rows[n] for n in sorted(rows)]
        if spent:
            reset = (data.get("rateLimit") or {}).get("resetAt") or "unknown"
            raise RateLimited(f"rate limit of the GraphQL API reached; reset at {reset}")
        cursor = found["pageInfo"]["endCursor"]


_REACTED = "reactionGroups { content reactors { totalCount } }"
_TEXT = f"id createdAt body author {{ __typename login }} {_REACTED}"
DISCUSSION_FRAGMENT = f"""
fragment Discussion on PullRequest {{
  number createdAt mergedAt author {{ __typename login }} {_REACTED}
  comments(first: {DISCUSSION_NODES}) {{ totalCount nodes {{ {_TEXT} }} }}
  reviews(first: {DISCUSSION_NODES}) {{ totalCount nodes {{ state {_TEXT} }} }}
  reviewThreads(first: {DISCUSSION_NODES}) {{
    totalCount nodes {{ comments(first: {THREAD_NODES}) {{ totalCount nodes {{ {_TEXT} }} }} }}
  }}
}}
"""


def discussions_query(count: int) -> str:
    """One query for ``count`` pull requests by number, each under its own alias ``p0``, ``p1``, ..."""
    numbers = ", ".join(f"$n{i}: Int!" for i in range(count))
    aliases = "\n    ".join(f"p{i}: pullRequest(number: $n{i}) {{ ...Discussion }}" for i in range(count))
    return (f"query($owner: String!, $name: String!, {numbers}) {{\n  rateLimit {{ cost remaining resetAt }}\n"
            f"  repository(owner: $owner, name: $name) {{\n    {aliases}\n  }}\n}}\n{DISCUSSION_FRAGMENT}")


def fetch_discussions(t: Transport, repo: str, folder: Path, **_: Any) -> list[dict]:
    """One row per merged pull request of ``reviews.jsonl``. An old row is kept unless its pull request merged in
    the REVIEW_DAYS days before the newest merge; those and the missing ones are asked, the newest merge first."""
    reviews = folder / "reviews.jsonl"
    if not reviews.exists():
        raise ApiError(404, "no reviews.jsonl yet: fetch the reviews first")
    merged = {r["number"]: r for r in read_jsonl(reviews) if isinstance(r.get("number"), int) and r.get("merged_at")}
    old = {r["number"]: r for r in read_jsonl(folder / "discussions.jsonl")
           if isinstance(r.get("number"), int) and r["number"] in merged}
    rows: dict[int, dict] = {}
    if merged:
        newest = datetime.fromisoformat(max(r["merged_at"] for r in merged.values()))
        start = (newest - timedelta(days=REVIEW_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows = {n: row for n, row in old.items() if merged[n]["merged_at"] < start}
    # a placeholder stays like a row: a pull request GitHub no longer has is not asked again on every fetch
    ask = sorted((n for n in merged if n not in rows), key=lambda n: (merged[n]["merged_at"], n), reverse=True)
    owner, name = repo.split("/", 1)
    first = DISCUSSION_PAGE

    asked = False

    def keep(err: RateLimited | ApiError) -> RateLimited | ApiError:
        # A walk on Kafka is about 425 calls: whatever ends it, what was asked is kept, and an old row not asked
        # again yet is better than none. Before the first answer there is nothing new, and the file stays.
        err.rows = [{**old, **rows}[n] for n in sorted({**old, **rows})] if asked or isinstance(err, RateLimited) \
            else None
        return err

    while ask:
        batch = ask[:first]
        try:
            data, spent = graphql_ok(t, discussions_query(len(batch)),
                                     {"owner": owner, "name": name, **{f"n{i}": n for i, n in enumerate(batch)}},
                                     aliases=True)
        except ApiError as err:
            if err.status in (502, 504) and first > DISCUSSION_MIN_PAGE:  # GitHub stopped a slow query: ask for less
                first = max(DISCUSSION_MIN_PAGE, first // 2)
                continue
            raise keep(err) from err
        except RateLimited as err:
            raise keep(RateLimited(str(err))) from err
        found = data.get("repository")
        if not isinstance(found, dict):
            raise keep(ApiError(404, f"no repository {repo}"))
        asked = True
        for i, number in enumerate(batch):
            node = found.get(f"p{i}")
            if isinstance(node, dict) and node.get("number") == number:
                rows[number] = discussion_row(node)
            elif node is None:
                rows[number] = {"number": number, "merged_at": merged[number]["merged_at"], "missing": True}
        ask = ask[len(batch):]
        if spent and ask:
            reset = (data.get("rateLimit") or {}).get("resetAt") or "unknown"
            raise keep(RateLimited(f"rate limit of the GraphQL API reached; reset at {reset}"))
    return [rows[n] for n in sorted(rows)]


ENDPOINTS: dict[str, Callable[..., list[dict]]] = {
    "pulls": fetch_pulls, "issues": fetch_issues, "runs": fetch_runs,
    "releases": fetch_releases, "deployments": fetch_deployments, "reviews": fetch_reviews,
    "discussions": fetch_discussions,
}


def write_jsonl(path: Path, rows: list[dict]) -> None:
    """Whole file or nothing: write a temp file next to the target, then rename it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    os.replace(tmp, path)


log = logging.getLogger("checky.fetch")


def _logged(say: Callable[[str], None]) -> Callable[[str], None]:
    """Every line the fetch says goes to the log too: a fetch of a long history takes minutes and can stop."""
    def both(text: str) -> None:
        log.info("fetch: %s", text)
        say(text)
    return both


def run_fetch(cfg: RepoConfig, what: list[str], since: str, transport: Transport,
              say: Callable[[str], None] = print) -> int:
    """Fetch the named endpoints into the cache folder. Returns 0, or 1 when something failed or the rate limit hit."""
    say = _logged(say)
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
                say(f"{name}: {len(err.rows)} rows, then stopped, {err}. What was not read yet is asked by the next "
                    "fetch. Remaining endpoints were not tried.")
            return 1
        except ApiError as err:
            if err.rows is not None:  # a walk cut after some answers: a failure, but what came is written
                write_jsonl(folder / f"{name}.jsonl", err.rows)
                say(f"{name}: {len(err.rows)} rows, then failed ({err}). What was not read yet is asked by the next "
                    "fetch.")
                failed = True
                continue
            unavailable = isinstance(err, LoginNeeded) or err.status in (403, 404, 410)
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
        """Download pull requests, issues, CI runs, releases, deployments, reviews and discussions from GitHub."""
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
