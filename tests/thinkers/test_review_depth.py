"""review.depth on the example repository and its cache."""

from __future__ import annotations

import json

import pytest

from checky.thinkers.review_depth import thinly_reviewed
from conftest import run_pipeline

CHAIN = {"feed.git", "feed.github", "feed.pull_review", "link.change", "review.depth"}
RULE = {"review_thin_min_lines": 50, "review_thin_max_approvals": 1, "review_thin_max_comments_per_100": 0.25}


def depth(cfg, tmp_path, name="b.sqlite"):
    lines: list[str] = []
    board, runner = run_pipeline(cfg, tmp_path / name, only=CHAIN, log=lines.append)
    return board, runner, lines


@pytest.mark.parametrize(("approvals", "per_100", "lines", "thin"), [
    (1, 0.0, 50, True),     # one approval, no comment, at the size limit
    (0, None, 80, True),    # no approval at all
    (1, 0.25, 400, True),   # one comment on 400 lines is still next to none
    (2, 0.0, 400, False),   # two people approved
    (1, 0.3, 400, False),   # discussed
    (0, 0.0, 49, False),    # too small to need a discussion
])
def test_the_rule(approvals, per_100, lines, thin):
    assert thinly_reviewed(approvals, per_100, lines, RULE) is thin


def test_one_note_per_change_with_a_review_record(shop_config, tmp_path):
    board, runner, lines = depth(shop_config, tmp_path)
    notes = {n.payload["pr_number"]: n for n in board.notes("change.review")}
    changes = {n.payload["pr_number"] for n in board.notes("change")}
    assert 20 in changes and 20 not in notes  # in the history, but not in the cache: no record, not "unreviewed"
    assert sorted(notes) == sorted(changes - {20})
    assert sorted(n for n, note in notes.items() if note.payload["thin"]) == [12, 14, 15, 16, 17]

    ten = notes[10].payload
    assert ten == {**ten, "change_id": "pr:10", "approvals": 1, "changes_requested": 1, "reviewers": 2,
                   "review_comments": 6, "review_threads": 3, "conversation_comments": 2, "changed_lines": 8,
                   "lines_source": "github", "comments_per_100_lines": 75.0, "minutes_to_merge": 90,
                   "opened_at": "2025-04-07T08:30:00Z", "merged_at": "2025-04-07T10:00:00Z", "self_merge": False,
                   "bot": False, "thin": False, "modules": ["billing"]}
    changes_by_number = {n.payload["pr_number"]: n.payload for n in board.notes("change")}
    assert ten["title"] == changes_by_number[10]["title"] != ""  # the page names the pull request from this note
    assert ten["module_added"] == {"billing": 6}  # production lines by module, from the commit numstat
    fifteen = notes[15].payload
    assert fifteen["self_merge"] and fifteen["approvals"] == 0 and fifteen["thin"]
    assert fifteen["module_added"]["orders"] > 0 and all(
        path.startswith("server/src/main/") for path in fifteen["file_added"])
    small = notes[21].payload
    assert small["self_merge"] and small["approvals"] == 0 and not small["thin"]  # 5 lines: below the size limit

    note = notes[16]
    assert note.level == 1 and note.frame == "repo" and note.valid_from == "2026-02-02T10:00:00Z"
    assert note.subject[0] == {"type": "pr", "ref": "16"} and {"type": "module", "ref": "orders"} in note.subject
    assert note.summary == ("Pull request #16 was merged with 1 approval and 0 review comments on 36 changed lines, "
                            "90 minutes after it was opened; it counts as thinly reviewed.")
    sources = {board.get(r.dst).kind for r in board.outgoing(note.id, "derived_from")}
    assert sources == {"change", "github.review", "github.pull_request"}  # the trace leads to the pull request
    assert any("20 changes with a review record, 5 thinly reviewed" in line and "1 pull requests outside the cache"
               in line for line in lines)
    assert all(r["status"] == "done" and not r["rejected"] for r in runner.report)


def test_bots_and_missing_counts(shop_config, shop, tmp_path):
    """A pull request of a bot is never thin. A row without line counts takes the numstat of its commits."""
    cache = tmp_path / "cache"
    cache.mkdir()
    for name in ("pulls.jsonl", "issues.jsonl"):
        (cache / name).write_bytes((shop["cache"] / name).read_bytes())
    rows = [json.loads(line) for line in (shop["cache"] / "reviews.jsonl").read_text().splitlines()]
    for row in rows:
        if row["number"] == 16:
            row.update(author="renovate", author_type="Bot")
        if row["number"] == 17:
            row.update(additions=0, deletions=0, created_at="")
        if row["number"] == 15:
            row.update(reviews_complete=False)
    (cache / "reviews.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    board, _, _ = depth(shop_config.model_copy(update={"github_cache": str(cache)}), tmp_path)
    notes = {n.payload["pr_number"]: n.payload for n in board.notes("change.review")}
    assert notes[16]["bot"] and not notes[16]["thin"]
    # more reviews than the cache holds: the comment count is a lower bound, so the change is not called thin
    assert not notes[15]["reviews_complete"] and not notes[15]["thin"]
    assert notes[17]["lines_source"] == "git" and notes[17]["changed_lines"] == 41
    assert notes[17]["opened_at"] == "2026-04-06T10:00:00Z"  # from the pull request note
    assert notes[17]["minutes_to_merge"] == 0


def test_without_reviews_there_is_no_note(shop_config, shop, tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "pulls.jsonl").write_bytes((shop["cache"] / "pulls.jsonl").read_bytes())
    board, runner, _ = depth(shop_config.model_copy(update={"github_cache": str(cache)}), tmp_path)
    assert board.notes("change.review") == [] and board.notes("change")
    assert "review.depth" not in {r["thinker"] for r in runner.report}  # its required input is missing


def test_two_runs_give_the_same_notes(shop_config, tmp_path):
    a, _, _ = depth(shop_config, tmp_path, "a.sqlite")
    b, _, _ = depth(shop_config, tmp_path, "b.sqlite")
    assert [n.id for n in a.notes("change.review")] == [n.id for n in b.notes("change.review")]
