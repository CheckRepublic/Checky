"""feed.pull_review on the example cache."""

from __future__ import annotations

import json

from conftest import run_pipeline


def feed(cfg, tmp_path, name="b.sqlite"):
    lines: list[str] = []
    board, runner = run_pipeline(cfg, tmp_path / name, only={"feed.pull_review"}, log=lines.append)
    return board, runner, lines


def test_every_row_becomes_a_note(shop_config, shop, tmp_path):
    board, runner, _ = feed(shop_config, tmp_path)
    notes = {n.payload["number"]: n for n in board.notes("github.review")}
    rows = [json.loads(line) for line in (shop["cache"] / "reviews.jsonl").read_text().splitlines()]
    assert sorted(notes) == sorted(r["number"] for r in rows) and 20 not in notes  # #20 has no row
    ten = notes[10]
    assert ten.level == 0 and ten.frame == "repo" and ten.thinker == "feed.pull_review"
    assert {(s["type"], s["ref"]) for s in ten.subject} == {("pr", "10"), ("person", "ben")}
    assert ten.locator == {"url": "https://github.com/example/shop/pull/10"}
    assert ten.valid_from == "2025-04-07T10:00:00Z"
    assert (ten.payload["approvals"], ten.payload["changes_requested"], ten.payload["review_comments"]) == (1, 1, 6)
    assert ten.summary == ("Pull request #10 was merged by ada on 2025-04-07 with 1 approval, 6 review comments and "
                           "8 changed lines.")
    assert notes[15].payload["merged_by"] == notes[15].payload["author"] == "ada"
    assert [r["status"] for r in runner.report] == ["done"]


def test_no_file_emits_nothing_and_logs_one_line(shop_config, tmp_path):
    cfg = shop_config.model_copy(update={"github_cache": str(tmp_path / "missing")})
    board, runner, lines = feed(cfg, tmp_path)
    assert board.notes("github.review") == []
    assert runner.report[0]["status"] == "done" and runner.report[0]["notes"] == 0
    assert len([line for line in lines if "feed.pull_review" in line and "nothing to feed" in line]) == 1


def test_odd_rows(shop_config, tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    rows = [{"number": 1, "merged_at": "2025-01-01T00:00:00Z", "approvals": "two", "author_type": "Organization"},
            {"number": 2, "created_at": "2025-01-01T00:00:00Z"}, {"title": "no number"}]
    (cache / "reviews.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows) + "not json\n")
    board, runner, _ = feed(shop_config.model_copy(update={"github_cache": str(cache)}), tmp_path)
    note, = board.notes("github.review")
    assert note.payload["approvals"] == 0 and note.payload["author_type"] == "User" and note.payload["reviews_complete"]
    assert note.subject == [{"type": "pr", "ref": "1"}]  # no author, no person
    assert runner.report[0]["rejected"] == 1  # the row without merged_at


def test_the_fingerprint_reads_only_reviews_jsonl(shop_config, shop, tmp_path):
    """feed.github must not run again for review data, and feed.pull_review not for a changed pulls.jsonl."""
    from checky.thinkers.feed_github import FILES as GITHUB_FILES

    cache = tmp_path / "cache"
    cache.mkdir()
    for name in ("pulls.jsonl", "issues.jsonl", "reviews.jsonl"):
        (cache / name).write_bytes((shop["cache"] / name).read_bytes())
    assert "reviews.jsonl" not in {name for name, *_ in GITHUB_FILES}
    cfg = shop_config.model_copy(update={"github_cache": str(cache)})
    board, _, _ = feed(cfg, tmp_path)
    before = [n.id for n in board.notes("github.review")]
    board.close()
    (cache / "pulls.jsonl").write_text("")
    again, runner, _ = feed(cfg, tmp_path)
    assert [n.id for n in again.notes("github.review")] == before and runner.report == []
