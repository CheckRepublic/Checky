"""feed.github on the example repository and its cache."""

from __future__ import annotations

import json
from types import SimpleNamespace

from checky.gitrepo import GitRepo
from checky.thinkers.feed_github import FeedGithub
from conftest import run_pipeline


def feed(cfg, tmp_path, name="b.sqlite"):
    lines: list[str] = []
    board, runner = run_pipeline(cfg, tmp_path / name, only={"feed.github"}, log=lines.append)
    return board, runner, lines


def test_pull_requests_and_issues_become_notes(shop_config, shop, tmp_path):
    board, runner, _ = feed(shop_config, tmp_path)
    pulls = board.notes("github.pull_request")
    issues = board.notes("github.issue")
    cached = [json.loads(line) for line in (shop["cache"] / "pulls.jsonl").read_text().splitlines()]
    assert len(pulls) == len(cached) == 21 and len(issues) == 1  # every commit of the example is one PR
    pr10 = next(n for n in pulls if n.payload["number"] == 10)  # the change that makes billing use orders
    commit10 = next(c for c in GitRepo(shop["repo"]).log("main") if c.subject.endswith("(#10)"))
    assert pr10.payload["merge_commit_sha"] == commit10.sha
    assert [r["status"] for r in runner.report] == ["done"]

    pr4 = next(n for n in pulls if n.payload["number"] == 4)
    assert {(s["type"], s["ref"]) for s in pr4.subject} == {("pr", "4"), ("person", "ben")}
    assert pr4.level == 0 and pr4.frame == "repo" and pr4.thinker == "feed.github"
    assert pr4.valid_from == "2024-09-02T10:00:00Z"
    assert pr4.locator == {"url": "https://github.com/example/shop/pull/4"}
    assert pr4.payload["merge_commit_sha"] and pr4.payload["state"] == "closed"
    assert "Pull request #4" in pr4.summary and "merged on 2024-09-02" in pr4.summary

    issue = issues[0]
    assert {(s["type"], s["ref"]) for s in issue.subject} == {("issue", "100"), ("person", "ben")}
    assert issue.payload["labels"] == ["bug"] and issue.valid_from == "2025-03-20T08:00:00Z"
    assert issue.summary.startswith("Issue #100") and "closed on 2025-04-07" in issue.summary


def test_the_approval_of_a_merged_pull_request_is_passed_on(shop_config, tmp_path):
    board, _, _ = feed(shop_config, tmp_path)
    approved = {n.payload["number"]: n.payload["approved"] for n in board.notes("github.pull_request")}
    # the example has every third pull request merged without an approval
    assert sorted(number for number, value in approved.items() if value is False) == [3, 6, 12, 15, 18, 21]
    assert all(value is True for number, value in approved.items() if number % 3)
    assert board.notes("github.issue")[0].payload["approved"] is None  # an issue has no approval

    cache = tmp_path / "cache"
    cache.mkdir()
    row = {"title": "t", "author": "a", "created_at": "2025-01-01T00:00:00Z", "merged_at": "2025-01-02T00:00:00Z"}
    rows = [{**row, "number": 1, "approved": True}, {**row, "number": 2, "approved": False},
            {**row, "number": 3, "approved": None}, {**row, "number": 4}]  # 4: a cache from before the field
    (cache / "pulls.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    board, _, _ = feed(shop_config.model_copy(update={"github_cache": str(cache)}), tmp_path, "c.sqlite")
    notes = board.notes("github.pull_request")
    assert {n.payload["number"]: n.payload["approved"] for n in notes} == {1: True, 2: False, 3: None, 4: None}


def test_no_cache_emits_nothing_and_logs_one_line(shop_config, tmp_path):
    cfg = shop_config.model_copy(update={"github_cache": str(tmp_path / "missing")})
    board, runner, lines = feed(cfg, tmp_path)
    assert board.notes("github.pull_request") == [] and board.notes("github.issue") == []
    assert runner.report[0]["status"] == "done" and runner.report[0]["notes"] == 0
    assert len([line for line in lines if "feed.github" in line and "nothing to feed" in line]) == 1


def test_rows_without_author_or_date(shop_config, tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    rows = [{"number": 1, "title": "Ghost PR", "author": "", "created_at": "2025-01-01T00:00:00Z", "body": None},
            {"number": 2, "title": "No date"}, {"number": 3, "title": "Long", "author": "a", "body": "x" * 5000,
                                                "body_rest": "Generated with a tool",
                                                "created_at": "2025-01-02T00:00:00Z", "state": "open"},
            # U+2028 and U+0085 are line breaks for str.splitlines but sit inside a JSON string
            {"number": 4, "title": "Odd title\u0085", "author": "a", "created_at": "2025-01-03T00:00:00Z"}]
    (cache / "pulls.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows) + "not json\n")
    board, runner, _ = feed(shop_config.model_copy(update={"github_cache": str(cache)}), tmp_path)
    notes = {n.payload["number"]: n for n in board.notes("github.pull_request")}
    assert set(notes) == {1, 3, 4}
    assert notes[4].payload["title"] == "Odd title\u0085"
    assert [s["type"] for s in notes[1].subject] == ["pr"]  # no person without an author
    assert len(notes[3].payload["body"]) == 4000 and "opened on 2025-01-02" in notes[3].summary
    # the text after the limit is kept apart, so a credit at the end of a long text is not lost
    assert notes[3].payload["body_rest"] == "Generated with a tool" and notes[1].payload["body_rest"] == ""
    assert notes[1].locator["url"] == "https://github.com/example/shop/pull/1"
    assert runner.report[0]["rejected"] == 1  # the row without a date is recorded as refused


def test_same_input_same_note_ids_and_fingerprint_follows_content(shop_config, shop, tmp_path):
    a, _, _ = feed(shop_config, tmp_path, "a.sqlite")
    b, _, _ = feed(shop_config, tmp_path, "b.sqlite")
    ids = lambda board: [n.id for n in board.notes("github.pull_request") + board.notes("github.issue")]  # noqa: E731
    assert ids(a) == ids(b)

    cache = tmp_path / "cache"
    cache.mkdir()
    pulls = cache / "pulls.jsonl"
    cfg = SimpleNamespace(repo=shop_config.model_copy(update={"github_cache": str(cache)}))
    pulls.write_text("{}\n")
    first = FeedGithub().fingerprint(cfg)
    pulls.touch()
    assert FeedGithub().fingerprint(cfg) == first  # a new modification time changes nothing
    pulls.write_text('{"a":1}\n')
    assert FeedGithub().fingerprint(cfg) != first
