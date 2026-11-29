"""feed.discussion on the example cache: counts per pull request, and a stable sample of cleaned comments."""

from __future__ import annotations

import json

from checky.thinkers.feed_discussion import clean, emoji, quarter_of, sample_rank
from conftest import run_pipeline
from fixtures.build_fixture import AUTHORS, COMMENTER, DISCUSSION_SENTINEL, QUOTED_PHRASE

LOGINS = sorted({*(name.split()[0].lower() for name, _ in AUTHORS.values()), COMMENTER, "coderabbitai"})


def feed(cfg, tmp_path, name="b.sqlite"):
    lines: list[str] = []
    board, runner = run_pipeline(cfg, tmp_path / name, only={"feed.discussion"}, log=lines.append)
    return board, runner, lines


def with_sample(cfg, size):
    return cfg.model_copy(update={"ranking": {**(cfg.ranking or {}), "harmony": {"tone_sample_per_quarter": size}}})


def own_cache(shop, tmp_path, change=None):
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    rows = [json.loads(line) for line in (shop["cache"] / "discussions.jsonl").read_text().splitlines()]
    if change:
        rows = change(rows)
    (cache / "discussions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return cache


def test_every_row_becomes_a_discussion_with_counts(shop_config, shop, tmp_path):
    board, runner, _ = feed(shop_config, tmp_path)
    notes = {n.payload["number"]: n for n in board.notes("github.discussion")}
    rows = [json.loads(line) for line in (shop["cache"] / "discussions.jsonl").read_text().splitlines()]
    assert sorted(notes) == sorted(r["number"] for r in rows)
    ten = notes[10]
    assert ten.level == 0 and ten.frame == "repo" and ten.subject == [{"type": "pr", "ref": "10"}]
    assert ten.locator == {"url": "https://github.com/example/shop/pull/10"}
    p = ten.payload
    # people: the thanks, the harsh comment, the emoji, the quote and the review text; the bot apart
    assert (p["comments_people"], p["comments_bots"], p["participants"]) == (5, 1, 3)
    # 3 thumbs up, a heart and a confused face on the pull request, a thumbs up and a thumbs down on comments of
    # people; the four thumbs down on the bot comment do not count, the eyes are other
    assert (p["reactions_positive"], p["reactions_negative"], p["reactions_other"]) == (5, 2, 2)
    assert (p["emoji_positive"], p["emoji_negative"]) == (2, 0)  # the party popper and :+1:, not the bot's thumbs down
    assert (p["comments_eligible"], p["comments_sampled"]) == (4, 4)  # an emoji alone is no text to judge
    assert notes[17].payload["complete"] is False and p["complete"] is True
    assert ten.summary == ("Pull request #10, merged on 2025-04-07, drew 5 comments of people and 1 bot comment, "
                           "with 7 positive and 2 negative signs.")
    assert [r["status"] for r in runner.report] == ["done"]


def test_a_sampled_comment_holds_cleaned_text_and_no_login(shop_config, tmp_path):
    board, _, _ = feed(shop_config, tmp_path)
    comments = {n.payload["comment_id"]: n for n in board.notes("github.comment")}
    ten = {i: n for i, n in comments.items() if n.payload["number"] == 10}
    assert sorted(ten) == ["c10-harsh", "c10-quote", "c10-review", "c10-thanks"]  # no bot, no emoji alone
    assert ten["c10-review"].payload == {
        "comment_id": "c10-review", "number": 10, "type": "review", "created_at": "2025-04-07T10:00:00Z",
        "merged_at": "2025-04-07T10:00:00Z", "url": "https://github.com/example/shop/pull/10",
        "text": f"Please read the current order state, {DISCUSSION_SENTINEL}. See"}
    assert ten["c10-quote"].payload["text"] == "I agree with @someone and @someone."  # no quote, no code
    assert ten["c10-thanks"].payload["text"] == "Thanks @someone, this is a great fix 🎉"
    assert ten["c10-review"].summary == "A sampled review text on pull request #10."
    for note in board.notes("github.comment") + board.notes("github.discussion"):
        text = json.dumps([note.summary, note.payload, note.subject])
        assert DISCUSSION_SENTINEL not in note.summary and QUOTED_PHRASE not in text and "secretCode" not in text
        assert not any(f'"{login}"' in text or f"@{login}" in text for login in LOGINS), note.payload
    assert len(comments) == len(board.notes("github.discussion")) - 1 + 4  # one LGTM per other pull request


def test_the_sample_takes_the_smallest_hashes_of_each_quarter_and_keeps_past_quarters(shop_config, shop, tmp_path):
    cfg = with_sample(shop_config.model_copy(update={"github_cache": str(own_cache(shop, tmp_path))}), 1)
    board, _, _ = feed(cfg, tmp_path)
    rows = [json.loads(line) for line in (shop["cache"] / "discussions.jsonl").read_text().splitlines()]
    expected = {}
    for row in rows:
        for c in row["comments"]:
            if c["id"] in ("c10-emoji", "c10-bot"):
                continue
            quarter = quarter_of(row["merged_at"])
            expected[quarter] = min(expected.get(quarter, c["id"]), c["id"], key=sample_rank)
    sampled = sorted(n.payload["comment_id"] for n in board.notes("github.comment"))
    assert sampled == sorted(expected.values())
    q2 = {n.payload["comment_id"]: n.id for n in board.notes("github.comment")
          if quarter_of(n.payload["merged_at"]) == "2025-Q2"}
    board.close()

    # a new comment in the last quarter, and new reactions everywhere: the past quarter keeps its comment note
    def more(rows):
        for row in rows:
            row["reactions"] = {"HOORAY": 9}
            for comment in row["comments"]:
                comment["reactions"] = {"ROCKET": 2}
        rows[-1]["comments"].append({"id": "a-new-one", "type": "conversation", "author": "ada", "author_type": "User",
                                     "created_at": rows[-1]["merged_at"], "body": "One more thought.", "reactions": {}})
        return rows

    own_cache(shop, tmp_path, more)
    again, runner, _ = feed(cfg, tmp_path)
    assert runner.report and runner.report[0]["status"] == "done"
    assert {n.payload["comment_id"]: n.id for n in again.notes("github.comment")
            if quarter_of(n.payload["merged_at"]) == "2025-Q2"} == q2
    assert all(n.payload["reactions_positive"] >= 9 for n in again.notes("github.discussion"))  # counted here


def test_comments_on_a_bot_pull_request_are_counted_and_not_sampled(shop_config, shop, tmp_path):
    def by_bot(rows):
        for row in rows:
            if row["number"] == 10:
                row["author_type"] = "Bot"
        return rows

    cfg = shop_config.model_copy(update={"github_cache": str(own_cache(shop, tmp_path, by_bot))})
    board, _, _ = feed(cfg, tmp_path)
    ten, = [n for n in board.notes("github.discussion") if n.payload["number"] == 10]
    assert ten.payload["author_type"] == "Bot" and ten.payload["comments_people"] == 5
    assert (ten.payload["comments_eligible"], ten.payload["comments_sampled"]) == (0, 0)
    assert not [n for n in board.notes("github.comment") if n.payload["number"] == 10]


def test_no_file_emits_nothing_and_logs_one_line(shop_config, tmp_path):
    cfg = shop_config.model_copy(update={"github_cache": str(tmp_path / "missing")})
    board, runner, lines = feed(cfg, tmp_path)
    assert board.notes("github.discussion") == [] and board.notes("github.comment") == []
    assert runner.report[0]["status"] == "done" and runner.report[0]["notes"] == 0
    assert len([line for line in lines if "feed.discussion" in line and "nothing to feed" in line]) == 1


def test_the_fingerprint_reads_only_discussions_jsonl(shop_config, shop, tmp_path):
    cache = own_cache(shop, tmp_path)
    for name in ("pulls.jsonl", "reviews.jsonl"):
        (cache / name).write_bytes((shop["cache"] / name).read_bytes())
    cfg = shop_config.model_copy(update={"github_cache": str(cache)})
    board, _, _ = feed(cfg, tmp_path)
    board.close()
    (cache / "reviews.jsonl").write_text("")
    again, runner, _ = feed(cfg, tmp_path)
    assert runner.report == []
    again.close()
    # another sample size is another input
    _, runner, _ = feed(with_sample(cfg, 1), tmp_path)
    assert [r["thinker"] for r in runner.report] == ["feed.discussion"]


def test_cleaning_and_emoji():
    body = ("<!-- template -->Thanks @ben-k and @org/team!\n> old words\n```\ncode here\n```\n"
            "Use `x()` see https://a.b/c www.d.e ok ❤️ :heart: :-1: 👎 email me@example.org")
    assert clean(body) == "Thanks @someone and @someone! Use see ok ❤️ :heart: :-1: 👎 email me@example.org"
    assert emoji(clean(body)) == (2, 2)
    assert emoji(":tada::rocket: 🙂") == (3, 0)
    assert clean("> only a quote") == ""


def test_a_placeholder_is_skipped_and_a_long_quote_leaves_the_words(shop_config, shop, tmp_path):
    def odd(rows):
        rows.append({"number": 900, "merged_at": "2026-01-01T00:00:00Z", "missing": True})
        rows[0]["comments"].append({"id": "long-quote", "type": "conversation", "author": "ada", "author_type": "User",
                                    "created_at": rows[0]["merged_at"], "reactions": {},
                                    "body": "> " + "q" * 5000 + "\nI see the point, let us keep it."})
        return rows

    cfg = shop_config.model_copy(update={"github_cache": str(own_cache(shop, tmp_path, odd))})
    board, runner, lines = feed(cfg, tmp_path)
    assert 900 not in {n.payload["number"] for n in board.notes("github.discussion")}
    assert runner.report[0]["rejected"] == 0 and any("1 pull requests GitHub no longer has" in line for line in lines)
    quote, = [n for n in board.notes("github.comment") if n.payload["comment_id"] == "long-quote"]
    assert quote.payload["text"] == "I see the point, let us keep it."
    assert len(clean("word " * 1000)) == 2000
