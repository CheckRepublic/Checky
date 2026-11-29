"""work.facts: the work per month, the AI markers per tool and the bug backlog, counted from every change."""

import json

from checky.board.model import subject
from checky.runner.manifest import Thinker
from checky.thinkers.work_facts import WorkFacts, _prefix
from tests.thinkers.test_news_facts import Repo
from tests.thinkers.test_test_map import run


def change(number, merged, title="Change", labels=(), issues=(), commit=None):
    return {"number": number, "merged": merged, "title": title, "labels": list(labels), "issues": list(issues),
            "commit": commit}


def issue(number, created, closed=None, labels=("bug",)):
    return {"number": number, "title": f"Issue {number}", "author": "ben", "labels": list(labels),
            "state": "closed" if closed else "open", "created_at": created, "closed_at": closed,
            "url": f"https://github.com/example/shop/issues/{number}"}


class Work(Thinker):
    """Changes with titles, labels and issues, issues, and AI markers by change_ref."""

    id, type, level, frame = "stub.work", "feeder", 0, "repo"
    produces = ("git.commit", "change", "github.issue", "change.ai_signal")

    def __init__(self, changes=(), issues=(), markers=()):
        self.changes, self.issues, self.markers = changes, issues, markers

    def fingerprint(self, ctx):
        return [list(rows) for rows in (self.changes, self.issues, self.markers)]

    def run(self, ctx):
        seed = Repo._commit(ctx, "f" * 40, [], "2023-01-01T00:00:00Z")
        for item in self.changes:
            number = item["number"]
            sha = item["commit"] or f"{number:040x}"
            commit = Repo._commit(ctx, sha, ["README.md"], item["merged"])
            ctx.emit(ctx.note("change", f"Change {number}.", [subject("pr", str(number))],
                              {"change_id": f"pr:{number}", "title": item["title"], "pr_number": number,
                               "commits": [sha], "merged_at": item["merged"], "files": 1, "modules": ["orders"],
                               "labels": item["labels"], "issue_numbers": item["issues"], "authors": ["Ada"]},
                              valid_from=item["merged"]), sources=[commit])
        for payload in self.issues:
            ctx.emit(ctx.note("github.issue", f"Issue {payload['number']}.", [subject("issue", str(payload["number"]))],
                              payload, valid_from=payload["created_at"], locator={"url": payload["url"]}))
        for ref, tool, date in self.markers:
            ctx.emit(ctx.note("change.ai_signal", f"Marker on {ref}.", [subject("repo", ctx.repo.name)],
                              {"change_ref": ref, "tool": tool, "source": "commit_trailer", "marker": tool,
                               "date": date}, valid_from=date), sources=[seed])


def work(cfg, board, **rows) -> dict:
    run(cfg, board, Work(**rows), WorkFacts())
    notes = board.notes("work.facts")
    assert len(notes) <= 1
    return notes[0].payload if notes else None


def test_a_prefix_is_one_to_four_words_of_letters_before_a_colon():
    assert _prefix("`Programming exercises`: Fix the editor") == "Programming exercises"
    assert _prefix("Development: Update dependencies") == "Development"
    assert _prefix("KAFKA-1234: Fix the log cleaner") is None
    assert _prefix("This one fixes the crash in the editor: done") is None
    assert _prefix("feat(dashboard): add a page") is None
    assert _prefix("Fix the crash") is None


def test_kinds_by_title_prefix_fill_every_month_and_fold_the_rest_into_other(shop_config, board):
    names = ["Development", "Exam mode", "Quiz", "Iris", "Lectures", "Assessment", "Tutorial", "Plagiarism"]
    changes = []
    number = 100
    # Development 8 times, Exam mode 7 times, ... Plagiarism once: eight prefixes, six are named
    for rank, name in enumerate(names):
        for _ in range(len(names) - rank):
            changes.append(change(number, "2023-01-15T10:00:00Z", f"`{name}`: Change {number}"))
            number += 1
    changes += [change(900, "2023-03-02T10:00:00Z", "development: lower case counts with Development"),
                change(901, "2023-03-03T10:00:00Z", "No prefix here")]
    p = work(shop_config, board, changes=changes)
    assert p["months"] == ["2023-01", "2023-02", "2023-03"]
    assert p["window_from"] == "2023-01-15T10:00:00Z" and p["window_to"] == "2023-03-03T10:00:00Z"
    mix = p["mix"]
    assert mix["by"] == "title_prefix" and 'such as "Development"' in mix["rule"]
    assert mix["kinds"] == ["Development", "Exam mode", "Quiz", "Iris", "Lectures", "Assessment", "other"]
    january, february, march = mix["rows"]
    assert january["changes"] == 36 and january["counts"]["Development"] == 8 and january["counts"]["other"] == 3
    assert february == {"month": "2023-02", "changes": 0, "bug_fixes": None, "counts": dict.fromkeys(mix["kinds"], 0)}
    assert march["counts"]["Development"] == 1 and march["counts"]["other"] == 1
    assert all(sum(row["counts"].values()) == row["changes"] for row in mix["rows"])
    # no bug label and no issue note: bugs are not measured, and no marker note: no AI part
    assert mix["bugs_measured"] is False and p["ai"] is None and p["bugs"] is None


def test_the_rule_names_the_most_frequent_prefix_of_the_repository(shop_config, board):
    p = work(shop_config, board, changes=[change(1, "2024-05-01T10:00:00Z", "MINOR: one"),
                                          change(2, "2024-05-02T10:00:00Z", "MINOR: two"),
                                          change(3, "2024-05-03T10:00:00Z", "Docs: three")])
    assert p["mix"]["kinds"] == ["MINOR", "Docs", "other"] and 'such as "MINOR"' in p["mix"]["rule"]


def test_kinds_by_label_and_without_any_reading(shop_config, board):
    labelled = [change(1, "2024-05-01T10:00:00Z", labels=["client", "server"]),
                change(2, "2024-05-02T10:00:00Z", labels=["server"]),
                change(3, "2024-05-03T10:00:00Z")]
    p = work(shop_config, board, changes=labelled)
    # server is carried by two changes, so the first change counts as server
    assert p["mix"]["by"] == "label" and p["mix"]["kinds"] == ["server", "other"]
    assert p["mix"]["rows"][0]["counts"] == {"server": 2, "other": 1}


def test_no_reading_counts_every_change_as_other(shop_config, board):
    p = work(shop_config, board, changes=[change(1, "2024-05-01T10:00:00Z"), change(2, "2024-06-01T10:00:00Z")])
    assert p["mix"]["by"] is None and p["mix"]["kinds"] == ["other"]
    assert [row["counts"] for row in p["mix"]["rows"]] == [{"other": 1}, {"other": 1}]


def test_a_bug_fix_has_a_bug_label_or_names_a_bug_issue(shop_config, board):
    p = work(shop_config, board,
             changes=[change(1, "2024-05-01T10:00:00Z", "Fix: one", labels=["BugFix"]),
                      change(2, "2024-05-02T10:00:00Z", "Fix: two", issues=[50]),
                      change(3, "2024-05-03T10:00:00Z", "Feature: three", issues=[51]),
                      change(4, "2024-05-04T10:00:00Z", "Feature: four")],
             issues=[issue(50, "2024-04-01T10:00:00Z", "2024-05-02T10:00:00Z"),
                     issue(51, "2024-04-01T10:00:00Z", labels=["feature"])])
    assert p["mix"]["bugs_measured"] is True and p["mix"]["rows"][0]["bug_fixes"] == 2


def test_a_change_counts_once_under_the_tool_of_its_first_marker(shop_config, board):
    sha = "ab" * 20
    p = work(shop_config, board,
             changes=[change(1, "2026-01-10T10:00:00Z", commit=sha), change(2, "2026-01-11T10:00:00Z"),
                      change(3, "2026-03-01T10:00:00Z")],
             markers=[(f"commit:{sha[:12]}", "copilot", "2026-01-09T10:00:00Z"),
                      ("pr:1", "claude", "2026-01-10T10:00:00Z"),
                      ("pr:3", "claude", "2026-03-01T10:00:00Z"),
                      ("pr:99", "claude", "2026-03-01T10:00:00Z")])  # no merged change: not counted
    ai = p["ai"]
    assert ai["tools"] == ["claude", "copilot"]  # one change each: by name
    assert ai["first"] == "2026-01-10"
    january, february, march = ai["rows"]
    assert january == {"month": "2026-01", "changes": 1, "of": 2, "by_tool": {"claude": 0, "copilot": 1}}
    assert february["changes"] == 0 and february["of"] == 0
    assert march["by_tool"] == {"claude": 1, "copilot": 0}


def test_the_bug_backlog_per_month(shop_config, board):
    opened = [issue(10 + i, "2024-01-05T00:00:00Z", f"2024-02-{10 + i:02d}T00:00:00Z") for i in range(5)]
    later = [issue(20, "2024-02-01T00:00:00Z", "2024-03-01T00:00:00Z"), issue(21, "2024-02-02T00:00:00Z"),
             issue(22, "2024-02-03T00:00:00Z", labels=["feature"])]
    p = work(shop_config, board, changes=[change(1, "2024-01-01T10:00:00Z"), change(2, "2024-03-31T10:00:00Z")],
             issues=[*opened, *later])
    bugs = p["bugs"]
    assert bugs["label"] == "bug" and bugs["total"] == 7 and bugs["open_now"] == 1
    january, february, march = bugs["rows"]
    assert january == {"month": "2024-01", "opened": 5, "closed": 0, "open_end": 5, "median_days_to_close": None}
    # five bugs closed after 36..40 days
    assert february == {"month": "2024-02", "opened": 2, "closed": 5, "open_end": 2, "median_days_to_close": 38.0}
    assert march == {"month": "2024-03", "opened": 0, "closed": 1, "open_end": 1, "median_days_to_close": None}
    assert p["mix"]["bugs_measured"] is True


def test_no_merged_change_gives_no_note(shop_config, board):
    assert work(shop_config, board, changes=[]) is None


def test_the_note_names_no_person(shop_config, board):
    p = work(shop_config, board, changes=[change(1, "2024-05-01T10:00:00Z", "Fix: one")],
             issues=[issue(1, "2024-04-01T10:00:00Z")], markers=[("pr:1", "claude", "2024-05-01T10:00:00Z")])
    text = json.dumps(p)
    assert "Ada" not in text and "ben" not in text
