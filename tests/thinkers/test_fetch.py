"""``checky fetch`` with a fake transport. No test here talks to the network or starts ``gh``."""

from __future__ import annotations

import json

import httpx
import pytest
import yaml
from typer.testing import CliRunner

from checky.cli import app
from checky.commands import fetch
from conftest import run_pipeline
from fixtures.build_fixture import fixture_config_dict

SHA = "a" * 40


class FakeTransport:
    """Answers from a table. A list is paged by the ``page`` and ``per_page`` parameters. GraphQL queries answer
    from the route "graphql": a list of pull request nodes, paged by ``first`` and the cursor, or a Response. A
    query for pull requests by number (``$n0``, ...) answers from the route "discussions": nodes by number, a
    Response or a function of the variables."""

    name = "fake"

    def __init__(self, routes: dict):
        self.routes, self.calls, self.queries, self.discussion_queries = routes, [], [], []

    def graphql(self, query, variables):
        if "n0" in variables:
            return self._discussions(variables)
        self.queries.append(dict(variables))
        answer = self.routes.get("graphql", [])
        if isinstance(answer, fetch.Response):
            return answer
        if callable(answer):
            return answer(variables)
        start = int(variables.get("cursor") or 0)
        nodes = answer[start:start + variables["first"]]
        more = start + variables["first"] < len(answer)
        page = {"pageInfo": {"hasNextPage": more, "endCursor": str(start + variables["first"])}, "nodes": nodes}
        return fetch.Response(200, {}, {"data": {"rateLimit": {"cost": 1, "remaining": 4000, "resetAt": "x"},
                                                 "repository": {"pullRequests": page}}})

    def _discussions(self, variables):
        self.discussion_queries.append(dict(variables))
        answer = self.routes.get("discussions", {})
        if isinstance(answer, fetch.Response):
            return answer
        if callable(answer):
            return answer(variables)
        asked = {key: n for key, n in variables.items() if key.startswith("n") and key[1:].isdigit()}
        found = {f"p{key[1:]}": answer.get(n) for key, n in asked.items()}
        return fetch.Response(200, {}, {"data": {"rateLimit": {"cost": 1, "remaining": 4000, "resetAt": "x"},
                                                 "repository": found}})

    def get(self, path, params=None):
        params = dict(params or {})
        self.calls.append((path, params))
        answer = self.routes[path]
        if isinstance(answer, fetch.Response):
            return answer
        if isinstance(answer, dict):
            return fetch.Response(200, {}, answer)
        key = None
        if isinstance(answer, tuple):
            key, answer = answer
        start = (params.get("page", 1) - 1) * params.get("per_page", 100)
        items = answer[start:start + params.get("per_page", 100)]
        return fetch.Response(200, {}, {key: items} if key else items)


def raw_pull(number, created, merged=False, user="ada", bot=False):
    return {"number": number, "title": f"PR {number}", "body": "x" * 5000 if number == 5 else None,
            "user": {"login": user, "type": "Bot" if bot else "User"}, "labels": [{"name": "b"}, {"name": "a"}],
            "state": "closed" if merged else "open", "created_at": created, "closed_at": created if merged else None,
            "merged_at": created if merged else None, "merge_commit_sha": SHA, "updated_at": "2030-01-01T00:00:00Z",
            "html_url": f"https://github.com/example/shop/pull/{number}", "comments": 4}


BOTS = {"coderabbitai", "renovate"}


def actor(login, bot=False):
    return {"__typename": "Bot" if bot or login in BOTS else "User", "login": login}


def raw_review_pr(number, created, author="ada", merger="ben", opinions=(), reviews=(), more_reviews=0, bot=False,
                  threads=0, comments=0):
    """A node of the GraphQL pull request list. opinions: (login, state). reviews: (login, inline comments)."""
    shown = [{"state": "COMMENTED", "author": actor(login), "comments": {"totalCount": n}}
             for login, n in reviews]
    return {
        "number": number, "createdAt": created, "mergedAt": created.replace("T00", "T05"),
        "additions": 120, "deletions": 30, "changedFiles": 4, "author": actor(author, bot),
        "mergedBy": actor(merger) if merger else None, "comments": {"totalCount": comments},
        "reviewThreads": {"totalCount": threads},
        "latestOpinionatedReviews": {"nodes": [{"state": state, "author": actor(login)}
                                               for login, state in opinions]},
        "reviews": {"totalCount": len(shown) + more_reviews, "nodes": shown},
    }


def graphql_pulls():
    return [
        raw_review_pr(9, "2025-03-05T00:00:00Z", opinions=[("ben", "APPROVED"), ("cem", "CHANGES_REQUESTED")],
                      reviews=[("ben", 2), ("cem", 3), ("ada", 4), ("coderabbitai", 7)], threads=5, comments=3),
        raw_review_pr(8, "2025-03-04T00:00:00Z", merger="ada", reviews=[("ada", 1)], more_reviews=60),
        raw_review_pr(7, "2025-03-03T00:00:00Z", author="dependabot", bot=True, merger=None,
                      opinions=[("ada", "APPROVED"), ("renovate", "APPROVED")]),
        raw_review_pr(6, "2023-12-31T00:00:00Z"),  # older than the walk wants: the walk ends here
        raw_review_pr(5, "2023-11-01T00:00:00Z"),
    ]


def text_node(id_, login, body, at="2025-03-05T06:00:00Z", reactions=(), state=None):
    node = {"id": id_, "createdAt": at, "body": body, "author": actor(login) if login else None,
            "reactionGroups": [{"content": c, "reactors": {"totalCount": n}} for c, n in reactions]}
    return {**node, "state": state} if state else node


def raw_discussion(number, merged="2025-03-05T05:00:00Z", comments=(), reviews=(), threads=(), reactions=(),
                   more_comments=0, more_in_thread=0):
    """A pull request node of the discussions query. threads: lists of comment nodes."""
    return {
        "number": number, "createdAt": merged.replace("T05", "T00"), "mergedAt": merged, "author": actor("ada"),
        "reactionGroups": [{"content": c, "reactors": {"totalCount": n}} for c, n in reactions],
        "comments": {"totalCount": len(comments) + more_comments, "nodes": list(comments)},
        "reviews": {"totalCount": len(reviews), "nodes": list(reviews)},
        "reviewThreads": {"totalCount": len(threads), "nodes": [
            {"comments": {"totalCount": len(t) + (more_in_thread if i == 0 else 0), "nodes": list(t)}}
            for i, t in enumerate(threads)]},
    }


def graphql_discussions():
    return {
        9: raw_discussion(9, comments=[text_node("c1", "ben", "Thanks! :tada:", reactions=[("HEART", 2), ("EYES", 0)])],
                          reviews=[text_node("r1", "cem", "Please split this.", state="CHANGES_REQUESTED"),
                                   text_node("r2", "ben", "", state="APPROVED")],
                          threads=[[text_node("i1", "cem", "x" * 9000), text_node("i2", "coderabbitai", "nit")]],
                          reactions=[("THUMBS_UP", 1), ("ROCKET", 0)]),
        8: raw_discussion(8, "2025-03-04T05:00:00Z", more_comments=60),
        7: raw_discussion(7, "2025-03-03T05:00:00Z"),
    }


def review(state, at):
    return {"state": state, "submitted_at": at, "user": {"login": "rita"}, "body": ""}


def routes():
    return {
        "graphql": graphql_pulls(),
        "discussions": graphql_discussions(),
        "repos/example/shop": {"default_branch": "main", "has_issues": True},
        "repos/example/shop/pulls": [raw_pull(6, "2025-03-01T00:00:00Z"), raw_pull(5, "2025-02-01T00:00:00Z", merged=True),
                                     raw_pull(4, "2025-01-01T00:00:00Z", user="dependabot[bot]", bot=True),
                                     raw_pull(3, "2023-12-31T23:00:00Z"), raw_pull(2, "2023-01-01T00:00:00Z")],
        "repos/example/shop/pulls/5/reviews": [review("COMMENTED", "2025-01-30T00:00:00Z"),
                                               review("CHANGES_REQUESTED", "2025-01-30T10:00:00Z"),
                                               review("APPROVED", "2025-01-31T00:00:00Z")],
        "repos/example/shop/issues": [
            {**raw_pull(7, "2025-03-02T00:00:00Z"), "pull_request": {"url": "u"}},
            {**raw_pull(1, "2025-01-05T00:00:00Z"), "user": None, "merge_commit_sha": None},
            raw_pull(0, "2020-01-01T00:00:00Z")],
        "repos/example/shop/actions/runs": ("workflow_runs", [
            {"id": 2, "name": "build", "status": "in_progress", "conclusion": None, "head_sha": SHA, "event": "push",
             "created_at": "2025-03-03T00:00:00Z", "html_url": "https://github.com/example/shop/actions/runs/2"},
            {"id": 1, "name": "build", "status": "completed", "conclusion": "success", "head_sha": SHA, "event": "push",
             "created_at": "2025-03-02T00:00:00Z", "html_url": "https://github.com/example/shop/actions/runs/1"}]),
        "repos/example/shop/releases": [
            {"tag_name": "v2", "target_commitish": "main", "created_at": "2025-02-01T00:00:00Z",
             "published_at": "2025-02-02T00:00:00Z", "draft": False, "html_url": "https://github.com/example/shop/releases/tag/v2"},
            {"tag_name": "v3", "target_commitish": "main", "created_at": "2025-03-01T00:00:00Z", "draft": True},
            {"tag_name": "v1", "target_commitish": SHA, "created_at": "2025-01-01T00:00:00Z", "published_at": None,
             "draft": False, "html_url": "u"}],
        "repos/example/shop/tags": [{"name": "v2", "commit": {"sha": "b" * 40}}],
        "repos/example/shop/deployments": [
            {"id": 9, "sha": SHA, "environment": "playwright-e2e-tests", "created_at": "2025-03-01T00:00:00Z",
             "url": "https://api.github.com/repos/example/shop/deployments/9"}],
    }


@pytest.fixture()
def cfg(shop_config, tmp_path):
    return shop_config.model_copy(update={"github_cache": str(tmp_path / "cache")})


def read(folder, name):
    return [json.loads(line) for line in (folder / name).read_text().splitlines()]


def test_fetch_writes_the_cache_files(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "PER_PAGE", 2)
    monkeypatch.setattr(fetch, "REVIEW_PAGE", 2)
    transport, lines = FakeTransport(routes()), []
    assert fetch.run_fetch(cfg, list(fetch.WHAT), "2024-01-01", transport, lines.append) == 0
    cache = tmp_path / "cache"

    pulls = read(cache, "pulls.jsonl")
    assert [p["number"] for p in pulls] == [4, 5, 6]  # sorted by number, the older ones are left out
    # a text of 5000 characters: 4000 as the body, the rest apart, nothing lost
    assert pulls[1] == {"number": 5, "title": "PR 5", "body": "x" * 4000, "body_rest": "x" * 1000,
                        "author": "ada", "author_type": "User",
                        "labels": ["a", "b"], "state": "closed", "created_at": "2025-02-01T00:00:00Z",
                        "closed_at": "2025-02-01T00:00:00Z", "merged_at": "2025-02-01T00:00:00Z", "merge_commit_sha": SHA,
                        "approved": True, "url": "https://github.com/example/shop/pull/5"}
    assert pulls[0]["author_type"] == "Bot" and pulls[0]["merge_commit_sha"] is None  # open: no real merge commit
    assert pulls[0]["approved"] is None and pulls[2]["approved"] is None  # open: nothing to approve yet
    # the approval is the third review, so it is on the second page of two
    assert [p["page"] for path, p in transport.calls if path.endswith("/pulls/5/reviews")] == [1, 2]
    assert pulls[2]["body"] == "" and pulls[2]["body_rest"] == ""
    pulls_calls = [p for path, p in transport.calls if path.endswith("/pulls")]
    assert [p["page"] for p in pulls_calls] == [1, 2]  # stopped at the first page with an old item
    assert all(p["state"] == "all" and p["sort"] == "created" and p["direction"] == "desc" for p in pulls_calls)

    issues = read(cache, "issues.jsonl")
    assert [i["number"] for i in issues] == [1] and issues[0]["author"] == "" and "merge_commit_sha" not in issues[0]

    runs = read(cache, "runs.jsonl")
    assert [(r["run_id"], r["conclusion"]) for r in runs] == [(1, "success"), (2, "in_progress")]
    assert runs[0] == {"run_id": 1, "workflow": "build", "conclusion": "success", "head_sha": SHA, "event": "push",
                       "created_at": "2025-03-02T00:00:00Z", "url": "https://github.com/example/shop/actions/runs/1"}
    assert [p["branch"] for path, p in transport.calls if path.endswith("/runs")][0] == "main"

    releases = read(cache, "releases.jsonl")  # drafts are left out, a tag gives the commit, a branch name never does
    assert [(r["name"], r["sha"], r["created_at"][:10], r["type"]) for r in releases] == [
        ("v1", SHA, "2025-01-01", "release"), ("v2", "b" * 40, "2025-02-02", "release")]
    assert releases[1]["target"] == "main"
    deployments = read(cache, "deployments.jsonl")
    assert deployments == [{"type": "deployment", "name": "playwright-e2e-tests", "sha": SHA, "environment": "playwright-e2e-tests",
                            "created_at": "2025-03-01T00:00:00Z", "url": "https://api.github.com/repos/example/shop/deployments/9"}]

    reviews = read(cache, "reviews.jsonl")
    assert [r["number"] for r in reviews] == [7, 8, 9]
    # people only: the author's replies and the review bot do not count, the bot's comments are kept apart
    assert reviews[2] == {"number": 9, "author": "ada", "author_type": "User", "merged_by": "ben", "merged_by_type": "User",
                          "created_at": "2025-03-05T00:00:00Z", "merged_at": "2025-03-05T05:00:00Z",
                          "additions": 120, "deletions": 30, "changed_files": 4, "approvals": 1, "approvers": ["ben"],
                          "changes_requested": 1, "reviewers": ["ben", "cem"], "review_comments": 5,
                          "bot_review_comments": 7, "review_threads": 5, "comments": 3, "reviews": 4,
                          "reviews_complete": True}
    assert reviews[1]["merged_by"] == "ada" and reviews[1]["reviewers"] == [] and not reviews[1]["reviews_complete"]
    assert (reviews[0]["author_type"], reviews[0]["merged_by"], reviews[0]["merged_by_type"]) == ("Bot", None, None)
    assert reviews[0]["approvers"] == ["ada"]  # the approving bot is no reviewer
    assert [q["first"] for q in transport.queries] == [2, 2]  # stopped at the first pull request older than since
    assert {(q["owner"], q["name"]) for q in transport.queries} == {("example", "shop")}

    assert not list(cache.glob("*.tmp"))
    # nothing but the public repo name goes out, and never the date filter of the API (it filters on updates)
    assert all(path.startswith("repos/example/shop") for path, _ in transport.calls)
    assert all(set(p) <= {"state", "sort", "direction", "per_page", "page", "branch"} for _, p in transport.calls)
    assert any("pulls: 3 rows" in line for line in lines)


def test_the_cache_files_are_what_the_feeders_read(cfg, tmp_path):
    fetch.run_fetch(cfg, list(fetch.WHAT), "2024-01-01", FakeTransport(routes()), lambda _m: None)
    board, _ = run_pipeline(cfg, tmp_path / "b.sqlite", only={"feed.github", "feed.pull_review"})
    assert len(board.notes("github.pull_request")) == 3 and len(board.notes("github.issue")) == 1
    assert sorted(n.payload["number"] for n in board.notes("github.review")) == [7, 8, 9]


def test_reviews_page_size_is_the_measured_one():
    # 50 pull requests a page cost 1 point and about 5 s on Kafka; 100 came close to the time limit of GitHub
    assert fetch.REVIEW_PAGE == 50
    assert "states: MERGED" in fetch.REVIEWS_QUERY and "rateLimit { cost remaining resetAt }" in fetch.REVIEWS_QUERY


def test_reviews_without_a_login_are_not_available(cfg, tmp_path, monkeypatch):
    """GraphQL needs a login. Without one the endpoint is "not available": the file stays, the exit code is 0."""
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "reviews.jsonl").write_text('{"number": 1}\n')

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path != "/graphql"  # nothing is sent without a login
        return httpx.Response(200, json={"default_branch": "main", "has_issues": True})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.github.com")
    lines = []
    assert fetch.run_fetch(cfg, ["reviews"], "2024-01-01", fetch.HttpTransport(client), lines.append) == 0
    assert (cache / "reviews.jsonl").read_text() == '{"number": 1}\n'
    assert lines[-1].startswith("reviews: not available (HTTP 401: the GraphQL API needs a login")


def test_https_graphql_posts_the_query(monkeypatch):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": {"rateLimit": {"cost": 1, "remaining": 10}}})

    monkeypatch.setenv("GITHUB_TOKEN", "secret-token")
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.github.com")
    reply = fetch.HttpTransport(client).graphql("query { x }", {"a": 1})
    assert reply.status == 200 and seen[0].method == "POST" and seen[0].url.path == "/graphql"
    assert json.loads(seen[0].content) == {"query": "query { x }", "variables": {"a": 1}}


def test_gh_graphql_sends_the_query_on_stdin(monkeypatch):
    seen = {}

    def fake_run(args, **kwargs):
        seen.update(args=args, input=kwargs["input"])
        return type("P", (), {"stdout": 'HTTP/2.0 200 OK\nX-Ratelimit-Remaining: 4999\n\n{"data": {}}', "stderr": ""})()

    monkeypatch.setattr(fetch.subprocess, "run", fake_run)
    reply = fetch.GhTransport().graphql("query { x }", {"owner": "example"})
    assert seen["args"] == ["gh", "api", "-i", "graphql", "--input", "-"]
    assert json.loads(seen["input"]) == {"query": "query { x }", "variables": {"owner": "example"}}
    assert reply.data == {"data": {}}


def test_graphql_errors_and_limits(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "REVIEW_PAGE", 2)
    cache = tmp_path / "cache"

    def answer(response):
        return {**routes(), "graphql": response}

    lines = []
    missing = fetch.Response(200, {}, {"data": {"repository": None},
                                       "errors": [{"type": "NOT_FOUND", "message": "Could not resolve"}]})
    assert fetch.run_fetch(cfg, ["reviews"], "2024-01-01", FakeTransport(answer(missing)), lines.append) == 0
    assert lines[-1].startswith("reviews: not available (HTTP 404")

    # a token GitHub rejects is a failure, unlike asking without a login at all
    rejected = fetch.Response(401, {}, {"message": "Bad credentials"})
    assert fetch.run_fetch(cfg, ["reviews"], "2024-01-01", FakeTransport(answer(rejected)), lines.append) == 1
    assert lines[-1].startswith("reviews: failed (HTTP 401")

    limited = fetch.Response(200, {}, {"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]})
    assert fetch.run_fetch(cfg, ["reviews", "pulls"], "2024-01-01", FakeTransport(answer(limited)), lines.append) == 1
    assert lines[-1].startswith("reviews: stopped, rate limit reached") and not (cache / "pulls.jsonl").exists()

    broken = fetch.Response(200, {}, {"errors": [{"message": "Something went wrong"}]})
    assert fetch.run_fetch(cfg, ["reviews"], "2024-01-01", FakeTransport(answer(broken)), lines.append) == 1
    assert lines[-1].startswith("reviews: failed") and not (cache / "reviews.jsonl").exists()

    def spent(variables):  # the budget runs out after the first page: nothing is written
        reply = FakeTransport(routes()).graphql("", variables)
        reply.data["data"]["rateLimit"] = {"cost": 1, "remaining": 0, "resetAt": "2026-11-28T19:00:00Z"}
        return reply

    assert fetch.run_fetch(cfg, ["reviews"], "2020-01-01", FakeTransport(answer(spent)), lines.append) == 1
    assert "reset at 2026-11-28T19:00:00Z" in lines[-1] and not (cache / "reviews.jsonl").exists()


def test_a_slow_review_query_is_asked_again_with_a_smaller_page(cfg, tmp_path):
    asked = []

    def slow(variables):
        asked.append(variables["first"])
        if variables["first"] > 12:
            return fetch.Response(502, {}, {"message": "Something went wrong while executing your query"})
        return FakeTransport(routes()).graphql("", variables)

    assert fetch.run_fetch(cfg, ["reviews"], "2024-01-01", FakeTransport({**routes(), "graphql": slow}), print) == 0
    assert asked[:3] == [50, 25, 12] and [r["number"] for r in read(tmp_path / "cache", "reviews.jsonl")] == [7, 8, 9]

    always = {**routes(), "graphql": fetch.Response(502, {}, {"message": "Something went wrong"})}
    lines = []
    assert fetch.run_fetch(cfg, ["reviews"], "2024-01-01", FakeTransport(always), lines.append) == 1
    assert lines[-1].startswith("reviews: failed (HTTP 502")


def merged_pulls():
    """The newest merge is on 1 March at noon, so the 60 days start on 31 December at noon."""
    return {
        **routes(),
        "repos/example/shop/pulls": [
            raw_pull(14, "2025-03-05T00:00:00Z"),  # open
            raw_pull(13, "2025-03-01T12:00:00Z", merged=True), raw_pull(12, "2025-02-20T12:00:00Z", merged=True),
            raw_pull(11, "2024-12-31T12:00:00Z", merged=True),  # the first moment of the 60 days
            raw_pull(10, "2024-12-31T11:59:59Z", merged=True)],  # one second too old
        "repos/example/shop/pulls/13/reviews": [review("APPROVED", "2025-03-01T12:00:00Z")],  # at the merge
        "repos/example/shop/pulls/12/reviews": [review("COMMENTED", "2025-02-19T00:00:00Z"),
                                                review("APPROVED", "2025-02-20T12:00:01Z")],  # after the merge
        "repos/example/shop/pulls/11/reviews": [],
    }


def approvals(cache):
    return {p["number"]: p["approved"] for p in read(cache, "pulls.jsonl")}


def review_calls(transport):
    return [path.split("/")[-2] for path, _ in transport.calls if path.endswith("/reviews")]


def test_an_approval_counts_only_at_or_before_the_merge(cfg, tmp_path):
    transport = FakeTransport(merged_pulls())
    assert fetch.run_fetch(cfg, ["pulls"], "2024-01-01", transport, lambda _m: None) == 0
    # 12 was approved one second after the merge, 11 never; 10 is older than 60 days and 14 is open: not asked
    assert approvals(tmp_path / "cache") == {10: None, 11: False, 12: False, 13: True, 14: None}
    assert review_calls(transport) == ["13", "12", "11"]  # the newest merge first


def test_a_known_approval_is_not_asked_again(cfg, tmp_path):
    fetch.run_fetch(cfg, ["pulls"], "2024-01-01", FakeTransport(merged_pulls()), lambda _m: None)
    again = FakeTransport(merged_pulls())
    assert fetch.run_fetch(cfg, ["pulls"], "2024-01-01", again, lambda _m: None) == 0
    assert review_calls(again) == []  # true and false both come from the old file
    assert approvals(tmp_path / "cache") == {10: None, 11: False, 12: False, 13: True, 14: None}

    # an hour later 14 is merged: one request, for 14 alone. 11 is now older than 60 days and keeps its answer.
    table = merged_pulls()
    table["repos/example/shop/pulls"][0] = raw_pull(14, "2025-03-05T00:00:00Z", merged=True)
    table["repos/example/shop/pulls/14/reviews"] = [review("APPROVED", "2025-03-04T00:00:00Z")]
    later = FakeTransport(table)
    assert fetch.run_fetch(cfg, ["pulls"], "2024-01-01", later, lambda _m: None) == 0
    assert review_calls(later) == ["14"]
    assert approvals(tmp_path / "cache") == {10: None, 11: False, 12: False, 13: True, 14: True}


def test_rate_limit_during_the_reviews_keeps_the_list(cfg, tmp_path):
    table = merged_pulls()
    table["repos/example/shop/pulls/12/reviews"] = fetch.Response(
        403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1795834802"}, {"message": "API rate limit exceeded"})
    transport, lines = FakeTransport(table), []
    assert fetch.run_fetch(cfg, list(fetch.WHAT), "2024-01-01", transport, lines.append) == 1
    cache = tmp_path / "cache"
    # the list is written with the one answer that came; the rest stays empty and is asked by the next fetch
    assert approvals(cache) == {10: None, 11: None, 12: None, 13: True, 14: None}
    assert review_calls(transport) == ["13", "12"]
    assert any(line.startswith("pulls: 5 rows, then stopped, rate limit reached") for line in lines)
    assert not (cache / "issues.jsonl").exists()
    assert all(not path.endswith(("issues", "runs")) for path, _ in transport.calls)  # no more requests

    again = FakeTransport(merged_pulls())
    assert fetch.run_fetch(cfg, ["pulls"], "2024-01-01", again, lambda _m: None) == 0
    assert review_calls(again) == ["12", "11"]
    assert approvals(cache) == {10: None, 11: False, 12: False, 13: True, 14: None}


def test_rate_limit_stops_the_command_and_keeps_old_files(cfg, tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "pulls.jsonl").write_text('{"number": 1}\n')
    table = routes()
    table["repos/example/shop/pulls"] = fetch.Response(403, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1795834802"},
                                                       {"message": "API rate limit exceeded"})
    transport, lines = FakeTransport(table), []
    assert fetch.run_fetch(cfg, list(fetch.WHAT), "2024-01-01", transport, lines.append) == 1
    assert (cache / "pulls.jsonl").read_text() == '{"number": 1}\n'
    assert not (cache / "issues.jsonl").exists()
    assert any("pulls: stopped, rate limit reached" in line for line in lines)
    assert all(not path.endswith(("issues", "runs")) for path, _ in transport.calls)  # no more requests


def test_rate_limit_that_runs_out_during_paging(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "PER_PAGE", 2)

    class Low(FakeTransport):
        def get(self, path, params=None):
            reply = super().get(path, params)
            reply.headers["x-ratelimit-remaining"] = "1"
            return reply

    lines = []
    assert fetch.run_fetch(cfg, ["pulls"], "2020-01-01", Low(routes()), lines.append) == 1
    assert not (tmp_path / "cache" / "pulls.jsonl").exists() and any("stopped" in line for line in lines)


def test_a_failing_endpoint_does_not_stop_the_others(cfg, tmp_path):
    table = routes()
    table["repos/example/shop/issues"] = fetch.Response(410, {}, {"message": "Issues are disabled for this repo"})
    table["repos/example/shop/actions/runs"] = fetch.Response(500, {}, {"message": "boom"})
    lines = []
    code = fetch.run_fetch(cfg, list(fetch.WHAT), "2024-01-01", FakeTransport(table), lines.append)
    cache = tmp_path / "cache"
    assert code == 1  # the 500 counts as a failure, the 410 does not
    assert (cache / "pulls.jsonl").exists() and (cache / "releases.jsonl").exists() and (cache / "deployments.jsonl").exists()
    assert not (cache / "issues.jsonl").exists() and not (cache / "runs.jsonl").exists()
    assert any(line.startswith("issues: not available") for line in lines)
    assert any(line.startswith("runs: failed") for line in lines)
    only_gone = {**table, "repos/example/shop/actions/runs": routes()["repos/example/shop/actions/runs"]}
    assert fetch.run_fetch(cfg, ["issues", "runs"], "2024-01-01", FakeTransport(only_gone), lambda _m: None) == 0


def test_a_network_error_counts_as_a_failed_endpoint(cfg, tmp_path, monkeypatch):
    table, seen = routes(), []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.lstrip("/")
        seen.append(path)
        if path == "repos/example/shop/pulls":
            raise httpx.ConnectError("connection refused", request=request)
        answer = table[path]
        first_page = request.url.params.get("page", "1") == "1"
        if isinstance(answer, tuple):
            return httpx.Response(200, json={answer[0]: answer[1] if first_page else []})
        return httpx.Response(200, json=answer if first_page or isinstance(answer, dict) else [])

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.github.com")
    lines = []
    code = fetch.run_fetch(cfg, list(fetch.WHAT), "2024-01-01", fetch.HttpTransport(client), lines.append)
    cache = tmp_path / "cache"
    assert code == 1  # the same exit code as for any other failed endpoint
    assert [line for line in lines if line.startswith("pulls:")] == [
        "pulls: failed (HTTP 0: ConnectError: connection refused), file not changed"]
    assert not (cache / "pulls.jsonl").exists()
    # the endpoints after the failing one were still asked and written
    assert "repos/example/shop/deployments" in seen
    assert all((cache / f"{name}.jsonl").exists() for name in ("issues", "runs", "releases", "deployments"))

    # the first request fails: one line, no traceback
    def offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route to host", request=request)

    client = httpx.Client(transport=httpx.MockTransport(offline), base_url="https://api.github.com")
    lines = []
    assert fetch.run_fetch(cfg, ["pulls"], "2024-01-01", fetch.HttpTransport(client), lines.append) == 1
    assert lines == ["example/shop: cannot read the repository (HTTP 0: ConnectError: no route to host)"]


def test_a_gh_call_that_times_out_counts_as_a_failed_request(monkeypatch):
    def hang(args, **kwargs):
        raise fetch.subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(fetch.subprocess, "run", hang)
    with pytest.raises(fetch.ApiError, match="timed out") as caught:
        fetch.GhTransport().get("repos/example/shop/pulls")
    assert caught.value.status == 0


def test_issues_are_skipped_when_the_repo_has_none(cfg, tmp_path):
    table = routes()
    table["repos/example/shop"] = {"default_branch": "trunk", "has_issues": False}
    transport = FakeTransport(table)
    assert fetch.run_fetch(cfg, ["issues", "runs"], "2024-01-01", transport, lambda _m: None) == 0
    assert read(tmp_path / "cache", "issues.jsonl") == []
    assert not any(path.endswith("/issues") for path, _ in transport.calls)
    assert [p["branch"] for path, p in transport.calls if path.endswith("/runs")] == ["trunk"]


def test_runs_are_capped(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "MAX_RUNS", 3)
    many = [{"id": i, "name": "w", "conclusion": "success", "head_sha": SHA, "created_at": f"2025-03-{30 - i:02d}T00:00:00Z"}
            for i in range(10)]
    table = {**routes(), "repos/example/shop/actions/runs": ("workflow_runs", many)}
    fetch.run_fetch(cfg, ["runs"], "2024-01-01", FakeTransport(table), lambda _m: None)
    assert [r["run_id"] for r in read(tmp_path / "cache", "runs.jsonl")] == [2, 1, 0]  # the newest three, oldest first


def test_repo_without_github_name(cfg):
    lines = []
    assert fetch.run_fetch(cfg.model_copy(update={"github": None}), ["pulls"], "2024-01-01", FakeTransport({}), lines.append) == 1
    assert "no 'github' name" in lines[0]


def test_command_line(cfg, tmp_path, monkeypatch):
    transport = FakeTransport(routes())
    monkeypatch.setattr(fetch, "make_transport", lambda: transport)
    config = tmp_path / "shop.yaml"
    config.write_text(yaml.safe_dump({**fixture_config_dict(tmp_path, tmp_path / "cache"), "history_since": "2025-02-15"}))
    result = CliRunner().invoke(app, ["fetch", str(config), "--what", "pulls,releases"])
    assert result.exit_code == 0, result.output
    assert [p["number"] for p in read(tmp_path / "cache", "pulls.jsonl")] == [6]  # since comes from history_since
    assert not (tmp_path / "cache" / "runs.jsonl").exists()
    CliRunner().invoke(app, ["fetch", str(config), "--what", "pulls", "--since", "2025-01-15"])
    assert [p["number"] for p in read(tmp_path / "cache", "pulls.jsonl")] == [5, 6]
    assert CliRunner().invoke(app, ["fetch", str(config), "--what", "pulls,nope"]).exit_code == 2
    assert CliRunner().invoke(app, ["fetch", str(config), "--since", "last week"]).exit_code == 2


def test_an_item_that_comes_twice_is_kept_once(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "PER_PAGE", 2)
    first = {**raw_pull(3, "2025-03-03T00:00:00Z"), "id": 33}
    items = [first, {**raw_pull(2, "2025-03-02T00:00:00Z"), "id": 22}, first, {**raw_pull(1, "2025-03-01T00:00:00Z"), "id": 11}]
    table = {**routes(), "repos/example/shop/pulls": items}
    fetch.run_fetch(cfg, ["pulls"], "2024-01-01", FakeTransport(table), lambda _m: None)
    assert [p["number"] for p in read(tmp_path / "cache", "pulls.jsonl")] == [1, 2, 3]


def test_gh_output_is_parsed():
    ok = "HTTP/2.0 200 OK\nContent-Type: application/json\nX-Ratelimit-Remaining: 4936\n\n[{\"a\": 1}]\n"
    reply = fetch.parse_gh_output(ok)
    assert (reply.status, reply.headers["x-ratelimit-remaining"], reply.data) == (200, "4936", [{"a": 1}])
    gone = fetch.parse_gh_output("HTTP/2.0 410 Gone\r\nX-A: b\r\n\r\n{\"message\": \"Issues are disabled\"}")
    assert (gone.status, gone.data) == (410, {"message": "Issues are disabled"})
    with pytest.raises(fetch.ApiError, match="not logged in"):
        fetch.parse_gh_output("", "gh: not logged in")


def test_https_transport(monkeypatch):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=[{"n": 1}], headers={"X-RateLimit-Remaining": "59"})

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.github.com")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    reply = fetch.HttpTransport(client).get("repos/example/shop/pulls", {"state": "all", "page": 2})
    assert (reply.status, reply.data, reply.headers["x-ratelimit-remaining"]) == (200, [{"n": 1}], "59")
    assert str(seen[0].url) == "https://api.github.com/repos/example/shop/pulls?state=all&page=2"

    monkeypatch.setenv("GITHUB_TOKEN", "secret-token")
    transport = fetch.HttpTransport()
    assert transport.client.headers["Authorization"] == "Bearer secret-token"


def test_transport_choice(monkeypatch):
    monkeypatch.setattr(fetch.shutil, "which", lambda _name: None)
    assert isinstance(fetch.make_transport(), fetch.HttpTransport)
    monkeypatch.setattr(fetch.shutil, "which", lambda _name: "/usr/bin/gh")
    monkeypatch.setattr(fetch.subprocess, "run", lambda *a, **k: type("P", (), {"returncode": 1})())
    assert isinstance(fetch.make_transport(), fetch.HttpTransport)  # gh is installed but not logged in
    monkeypatch.setattr(fetch.subprocess, "run", lambda *a, **k: type("P", (), {"returncode": 0})())
    assert isinstance(fetch.make_transport(), fetch.GhTransport)


def test_a_login_check_that_times_out_falls_back_to_https(monkeypatch):
    def hang(args, **kwargs):
        raise fetch.subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(fetch.shutil, "which", lambda _name: "/usr/bin/gh")
    monkeypatch.setattr(fetch.subprocess, "run", hang)
    assert isinstance(fetch.make_transport(), fetch.HttpTransport)


# ---- discussions ----


def review_file(cache, merged: dict[int, str]):
    """reviews.jsonl as the reviews endpoint writes it, with only the fields the discussions read."""
    cache.mkdir(exist_ok=True)
    (cache / "reviews.jsonl").write_text("".join(json.dumps({"number": n, "merged_at": at}) + "\n"
                                                for n, at in sorted(merged.items())))


def asked_numbers(transport):
    return [[q[f"n{i}"] for i in range(sum(k.startswith("n") and k[1:].isdigit() for k in q))]
            for q in transport.discussion_queries]


def test_discussions_are_read_for_the_merged_pull_requests_of_the_reviews(cfg, tmp_path):
    transport = FakeTransport(routes())
    assert fetch.run_fetch(cfg, ["reviews", "discussions"], "2024-01-01", transport, print) == 0
    rows = {r["number"]: r for r in read(tmp_path / "cache", "discussions.jsonl")}
    assert sorted(rows) == [7, 8, 9]
    assert asked_numbers(transport) == [[9, 8, 7]]  # one query of up to 20, the newest merge first
    nine = rows[9]
    assert (nine["author"], nine["author_type"], nine["merged_at"], nine["complete"]) == (
        "ada", "User", "2025-03-05T05:00:00Z", True)
    assert nine["reactions"] == {"THUMBS_UP": 1}  # a group nobody used is left out
    # an approval without text is no comment; a bot comment is kept and marked
    assert [(c["id"], c["type"], c["author"], c["author_type"], c["review_state"]) for c in nine["comments"]] == [
        ("c1", "conversation", "ben", "User", None), ("i1", "inline", "cem", "User", None),
        ("i2", "inline", "coderabbitai", "Bot", None), ("r1", "review", "cem", "User", "CHANGES_REQUESTED")]
    assert nine["comments"][0]["reactions"] == {"HEART": 2} and nine["comments"][0]["body"] == "Thanks! :tada:"
    assert len(nine["comments"][1]["body"]) == fetch.COMMENT_LIMIT == 8000  # a long body is cut
    assert not rows[8]["complete"]  # GitHub holds 60 more conversation comments than one query reads
    assert all(set(q) - {"owner", "name"} == {f"n{i}" for i in range(len(q) - 2)} for q in transport.discussion_queries)


def test_a_cut_thread_makes_the_row_incomplete():
    node = raw_discussion(1, threads=[[text_node("a", "ben", "one")]], more_in_thread=5)
    assert fetch.discussion_row(node)["complete"] is False
    assert fetch.discussion_row(raw_discussion(1, threads=[[text_node("a", "ben", "one")]]))["complete"] is True


def test_an_old_discussion_is_kept_and_a_recent_one_is_asked_again(cfg, tmp_path):
    cache = tmp_path / "cache"
    # the newest merge is on 1 March, so the 60 days start on 31 December
    merged = {1: "2024-10-01T00:00:00Z", 2: "2024-12-30T23:59:59Z", 3: "2024-12-31T00:00:00Z", 4: "2025-03-01T00:00:00Z"}
    review_file(cache, merged)
    nodes = {n: raw_discussion(n, at, comments=[text_node(f"c{n}", "ben", "first")]) for n, at in merged.items()}
    first = FakeTransport({**routes(), "discussions": nodes})
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", first, print) == 0
    assert asked_numbers(first) == [[4, 3, 2, 1]]

    later = {n: raw_discussion(n, at, comments=[text_node(f"c{n}", "ben", "edited")]) for n, at in merged.items()}
    again = FakeTransport({**routes(), "discussions": later})
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", again, print) == 0
    assert asked_numbers(again) == [[4, 3]]  # 1 and 2 merged before the 60 days: taken from the old file
    bodies = {r["number"]: r["comments"][0]["body"] for r in read(cache, "discussions.jsonl")}
    assert bodies == {1: "first", 2: "first", 3: "edited", 4: "edited"}

    # a pull request that is no longer in reviews.jsonl leaves the file
    review_file(cache, {n: at for n, at in merged.items() if n != 1})
    fetch.run_fetch(cfg, ["discussions"], "2024-01-01", FakeTransport({**routes(), "discussions": later}), print)
    assert [r["number"] for r in read(cache, "discussions.jsonl")] == [2, 3, 4]


def test_discussions_are_asked_in_pages_of_twenty_and_a_slow_page_is_halved(cfg, tmp_path):
    merged = {n: f"2025-01-{n:02d}T00:00:00Z" for n in range(1, 26)}
    review_file(tmp_path / "cache", merged)
    nodes = {n: raw_discussion(n, at) for n, at in merged.items()}
    calls = []

    def slow(variables):
        size = sum(1 for k in variables if k.startswith("n") and k[1:].isdigit())
        calls.append(size)
        if size > 10:
            return fetch.Response(504, {}, {"message": "timeout"})
        return FakeTransport({"discussions": nodes})._discussions(variables)

    assert fetch.DISCUSSION_PAGE == 20
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", FakeTransport({**routes(), "discussions": slow}), print) == 0
    assert calls == [20, 10, 10, 5]
    assert [r["number"] for r in read(tmp_path / "cache", "discussions.jsonl")] == list(range(1, 26))


def test_a_rate_limit_during_the_discussions_keeps_what_was_read(cfg, tmp_path):
    cache = tmp_path / "cache"
    # only 25 merged in the last 60 days
    merged = {**{n: f"2024-01-{n:02d}T00:00:00Z" for n in range(1, 25)}, 25: "2025-06-01T00:00:00Z"}
    review_file(cache, merged)
    (cache / "discussions.jsonl").write_text(json.dumps({"number": 1, "merged_at": merged[1], "comments": [],
                                                         "old": True}) + "\n")
    nodes = {n: raw_discussion(n, at) for n, at in merged.items()}

    def limited(variables):
        if variables["n0"] != 25:  # the second page
            return fetch.Response(200, {}, {"errors": [{"type": "RATE_LIMITED", "message": "API rate limit exceeded"}]})
        return FakeTransport({"discussions": nodes})._discussions(variables)

    lines = []
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", FakeTransport({**routes(), "discussions": limited}),
                           lines.append) == 1
    rows = {r["number"]: r for r in read(cache, "discussions.jsonl")}
    # the first page (25 to 6) is written, and the old row of 1 stays until the next fetch asks it again
    assert sorted(rows) == [1, *range(6, 26)] and rows[1]["old"]
    assert any(line.startswith("discussions: 21 rows, then stopped, rate limit reached") for line in lines)

    again = FakeTransport({**routes(), "discussions": nodes})
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", again, print) == 0
    assert asked_numbers(again) == [[25, 5, 4, 3, 2]]  # the recent one and what is missing; 1 is old and kept
    rows = {r["number"]: r for r in read(cache, "discussions.jsonl")}
    assert sorted(rows) == list(range(1, 26)) and rows[1]["old"]


def test_a_spent_budget_after_a_page_stops_and_keeps_the_rows(cfg, tmp_path):
    cache = tmp_path / "cache"
    merged = {n: f"2025-01-{n:02d}T00:00:00Z" for n in range(1, 26)}
    review_file(cache, merged)
    nodes = {n: raw_discussion(n, at) for n, at in merged.items()}

    def spent(variables):
        reply = FakeTransport({"discussions": nodes})._discussions(variables)
        reply.data["data"]["rateLimit"] = {"cost": 11, "remaining": 3, "resetAt": "2026-11-28T19:00:00Z"}
        return reply

    lines = []
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", FakeTransport({**routes(), "discussions": spent}),
                           lines.append) == 1
    assert len(read(cache, "discussions.jsonl")) == 20 and "reset at 2026-11-28T19:00:00Z" in lines[-1]


def test_discussions_without_reviews_are_not_available(cfg, tmp_path):
    lines = []
    transport = FakeTransport(routes())
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", transport, lines.append) == 0
    assert lines[-1].startswith("discussions: not available") and transport.discussion_queries == []
    assert not (tmp_path / "cache" / "discussions.jsonl").exists()


def test_a_pull_request_github_no_longer_has_is_skipped_and_not_asked_again(cfg, tmp_path):
    cache = tmp_path / "cache"
    merged = {1: "2024-01-01T00:00:00Z", 2: "2024-01-02T00:00:00Z", 3: "2025-06-01T00:00:00Z"}
    review_file(cache, merged)
    nodes = {n: raw_discussion(n, at) for n, at in merged.items() if n != 2}

    def answer(variables):
        reply = FakeTransport({"discussions": nodes})._discussions(variables)
        alias = next((f"p{k[1:]}" for k, v in variables.items() if k.startswith("n") and k[1:].isdigit() and v == 2),
                     None)
        if alias:
            reply.data["errors"] = [{"type": "NOT_FOUND", "path": ["repository", alias],
                                     "message": "Could not resolve to a PullRequest with the number of 2."}]
        return reply

    lines = []
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", FakeTransport({**routes(), "discussions": answer}),
                           lines.append) == 0
    rows = {r["number"]: r for r in read(cache, "discussions.jsonl")}
    assert sorted(rows) == [1, 2, 3] and rows[2] == {"number": 2, "merged_at": merged[2], "missing": True}
    assert "comments" in rows[1] and "comments" in rows[3]
    again = FakeTransport({**routes(), "discussions": answer})
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", again, print) == 0
    assert asked_numbers(again) == [[3]]  # 2 is older than the 60 days: its placeholder stands like a row

    # a NOT_FOUND of the repository itself is still "not available"
    gone = fetch.Response(200, {}, {"data": {"repository": None},
                                    "errors": [{"type": "NOT_FOUND", "path": ["repository"], "message": "gone"}]})
    review_file(cache, {4: "2025-07-01T00:00:00Z"})
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", FakeTransport({**routes(), "discussions": gone}),
                           lines.append) == 0
    assert lines[-1].startswith("discussions: not available")


@pytest.mark.parametrize("failure", [
    fetch.Response(500, {}, {"message": "boom"}),
    fetch.Response(502, {}, {"message": "Something went wrong"}),  # still slow at the smallest page
    fetch.ApiError(0, "ConnectError: connection reset"),
])
def test_a_failure_in_the_middle_of_the_walk_keeps_what_was_read(cfg, tmp_path, failure):
    cache = tmp_path / "cache"
    merged = {n: f"2025-01-{n:02d}T00:00:00Z" for n in range(1, 26)}
    review_file(cache, merged)
    nodes = {n: raw_discussion(n, at) for n, at in merged.items()}

    def answer(variables):
        if variables["n0"] == 25:  # the first page answers
            return FakeTransport({"discussions": nodes})._discussions(variables)
        if isinstance(failure, Exception):
            raise failure
        return failure

    lines = []
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", FakeTransport({**routes(), "discussions": answer}),
                           lines.append) == 1
    assert [r["number"] for r in read(cache, "discussions.jsonl")] == list(range(6, 26))
    assert lines[-1].startswith("discussions: 20 rows, then failed (HTTP ")

    # the same failure on the first page: nothing new, the file stays
    (cache / "discussions.jsonl").unlink()
    first = (lambda _v: (_ for _ in ()).throw(failure)) if isinstance(failure, Exception) else failure
    assert fetch.run_fetch(cfg, ["discussions"], "2024-01-01", FakeTransport({**routes(), "discussions": first}),
                           lines.append) == 1
    assert not (cache / "discussions.jsonl").exists() and lines[-1].startswith("discussions: failed")
