"""flow.facts: reviewed pull requests as points without identity, and the time from merge to release.

Stub records with known numbers, then the example repository with every thinker.
"""

from __future__ import annotations

import json

from checky.board.model import ALWAYS, Note, subject
from checky.export import NO_SOURCES_EXPORTED
from checky.runner.manifest import Thinker
from checky.thinkers.flow_facts import FlowFacts, _months_before, _time, bucket
from tests.thinkers.model_stubs import run_thinkers


def review(number, merged, lines=100, comments=2, minutes=60, thin=False, bot=False, author="ada"):
    return {"number": number, "merged": merged, "lines": lines, "comments": comments, "minutes": minutes,
            "thin": thin, "bot": bot, "author": author}


def change(number, merged, release=None):
    return {"number": number, "merged": merged, "release": release}


class Records(Thinker):
    """change, change.review and deploy.event notes as the rows say."""

    id, type, level, stage, frame = "stub.flow", "feeder", 1, 1, "repo"
    sources = ("test",)
    produces = ("module.map", "change", "change.review", "deploy.event")

    def __init__(self, changes=(), reviews=(), releases=()):
        self.changes, self.reviews, self.releases = list(changes), list(reviews), list(releases)

    def fingerprint(self, ctx):
        return [self.changes, self.reviews, self.releases]

    def run(self, ctx):
        root = ctx.emit(Note(kind="module.map", summary="Module map.", subject=[subject("repo", "shop")],
                             payload={"patterns": []}, valid_from=ALWAYS))
        for c in self.changes:
            n = c["number"]
            ctx.emit(ctx.note("change", f"Change {n}.", [subject("pr", str(n))],
                              {"change_id": f"pr:{n}", "title": f"Change {n}", "pr_number": n,
                               "merged_at": c["merged"], "release": c["release"]}, valid_from=c["merged"] or ALWAYS), sources=[root])
        for r in self.reviews:
            n = r["number"]
            ctx.emit(ctx.note("change.review", f"Review {n}.", [subject("pr", str(n))],
                              {"change_id": f"pr:{n}", "pr_number": n, "merged_at": r["merged"], "author": r["author"],
                               "bot": r["bot"], "review_comments": r["comments"], "changed_lines": r["lines"],
                               "minutes_to_merge": r["minutes"], "thin": r["thin"]}, valid_from=r["merged"]), sources=[root])
        for i, (kind, name, created) in enumerate(self.releases):
            ctx.emit(ctx.note("deploy.event", f"{kind} {name}.", [subject("repo", ctx.repo.name)],
                              {"type": kind, "name": name, "created_at": created},
                              locator={"url": f"https://example.org/{i}"}, valid_from=created))


def flow(shop_config, board, **rows) -> dict:
    runner = run_thinkers(shop_config, board, [Records(**rows), FlowFacts()])
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == [], [r.get("rejected") for r in runner.report]
    note, = board.notes("flow.facts")
    return note.payload


def test_reviews_are_points_of_people_in_the_twelve_months_up_to_the_newest_merge(shop_config, board):
    p = flow(shop_config, board, changes=[change(1, "2026-10-01T10:00:00Z")], reviews=[
        review(1, "2025-10-05T10:00:00Z", lines=999),  # older than twelve months: out
        review(2, "2025-11-10T10:00:00Z", lines=50, comments=0, minutes=30, thin=True),
        review(3, "2026-03-01T10:00:00Z", lines=50, comments=3, minutes=None),
        review(4, "2026-06-01T10:00:00Z", lines=400, comments=1, minutes=60 * 30),
        review(5, "2026-11-10T10:00:00Z", lines=10, comments=0, minutes=60 * 24 * 8, thin=True),
        review(6, "2026-11-20T10:00:00Z", lines=5000, bot=True, author="dependabot[bot]"),  # a bot: out
    ])
    r = p["reviews"]
    assert (r["months"], r["from"], r["to"], r["prs"], r["thin"]) == (
        12, "2025-11-10T10:00:00Z", "2026-11-10T10:00:00Z", 3, 1)  # the twelve months end at the newest person
    # the first month of the span is left out at its edge: 2025-11-10 is not after 2025-11-10
    assert r["points"] == [
        {"lines": 10, "comments": 0, "thin": True, "minutes": 60 * 24 * 8},
        {"lines": 50, "comments": 3, "thin": False, "minutes": None},
        {"lines": 400, "comments": 1, "thin": False, "minutes": 60 * 30},
    ]
    t = r["merge_time"]
    assert (t["median_minutes"], t["p90_minutes"]) == (60 * 30 + (60 * 24 * 8 - 60 * 30) // 2,
                                                       round(60 * 30 + 0.9 * (60 * 24 * 8 - 60 * 30)))
    assert [(b["label"], b["prs"]) for b in t["buckets"]] == [
        ("under 1 hour", 0), ("1 to 4 hours", 0), ("4 to 24 hours", 0), ("1 to 3 days", 1), ("3 to 7 days", 0),
        ("over 7 days", 1)]
    assert p["release"] is None  # no release event on the board


def test_a_point_has_no_identity_and_the_note_names_no_person(shop_config, board):
    p = flow(shop_config, board, changes=[change(7, "2026-10-01T10:00:00Z", "v1")],
             reviews=[review(7, "2026-10-01T10:00:00Z", author="secret-login")],
             releases=[("release", "v1", "2026-10-02T10:00:00Z")])
    assert set(p["reviews"]["points"][0]) == {"lines", "comments", "thin", "minutes"}
    assert "secret-login" not in json.dumps(p) and "pr:7" not in json.dumps(p)
    assert "flow.facts" in NO_SOURCES_EXPORTED  # the links to the records are not followed by the export


def test_merge_time_buckets_hold_their_lower_limit():
    assert [bucket(m) for m in (0, 59, 60, 239, 240, 1439, 1440, 4319, 4320, 10079, 10080)] == [
        "under 1 hour", "under 1 hour", "1 to 4 hours", "1 to 4 hours", "4 to 24 hours", "4 to 24 hours",
        "1 to 3 days", "1 to 3 days", "3 to 7 days", "3 to 7 days", "over 7 days"]
    assert _months_before(_time("2026-03-31T10:00:00Z"), 1).isoformat() == "2026-02-28T10:00:00+00:00"
    assert _months_before(_time("2026-11-10T10:00:00Z"), 12).isoformat() == "2025-11-10T10:00:00+00:00"


def test_lead_time_per_quarter_from_merge_to_the_first_release_that_holds_the_change(shop_config, board):
    p = flow(shop_config, board, changes=[
        change(1, "2026-01-01T00:00:00Z", "v0"),  # before the first release on the board: out of the lead time
        change(2, "2026-02-01T00:00:00Z", "v1"),  # 2 days
        change(3, "2026-02-02T00:00:00Z", "v1"),  # 1 day
        change(4, "2026-03-01T00:00:00Z", "gone"),  # a release name without an event: out of the lead time
        change(5, "2026-07-01T00:00:00Z", "v2"),  # 10 days
        change(6, "2026-07-05T00:00:00Z", None),  # unreleased
        change(7, "2026-07-06T00:00:00Z", ""),  # unreleased
    ], releases=[
        ("release", "v1", "2026-02-03T00:00:00Z"), ("release", "v1", "2026-02-04T00:00:00Z"),  # earliest counts
        ("release", "v2", "2026-07-11T00:00:00Z"), ("deployment", "production", "2026-07-12T00:00:00Z"),
        ("release", "v0", "2026-01-15T00:00:00Z"),
    ])
    assert (p["window_from"], p["window_to"]) == ("2026-01-01T00:00:00Z", "2026-07-06T00:00:00Z")
    assert p["reviews"] is None  # no change.review note on the board
    r = p["release"]
    assert (r["releases"], r["last"], r["unreleased"]) == (3, {"name": "v2", "date": "2026-07-11"}, 2)
    assert r["rows"] == [
        {"quarter": "2026-Q1", "changes": 2, "median_days": 1.5, "p90_days": 1.9, "releases": 2, "partial": False},
        {"quarter": "2026-Q3", "changes": 1, "median_days": 10.0, "p90_days": 10.0, "releases": 1, "partial": True},
    ]


def test_without_review_records_and_releases_both_parts_are_null(shop_config, board):
    p = flow(shop_config, board, changes=[change(1, "2026-10-01T10:00:00Z"), change(2, "")],
             releases=[("deployment", "staging", "2026-10-02T10:00:00Z")])
    assert p == {"window_from": "2026-10-01T10:00:00Z", "window_to": "2026-10-01T10:00:00Z",
                 "reviews": None, "release": None}


def test_without_a_merged_change_there_is_no_note(shop_config, board):
    runner = run_thinkers(shop_config, board, [Records(changes=[change(1, "")]), FlowFacts()])
    assert [r for r in runner.report if r["status"] != "done"] == []
    assert board.notes("flow.facts") == []


def test_the_example_repository_gets_one_note_with_reviews_and_releases(shop_board):
    board, _runner = shop_board
    note, = board.notes("flow.facts")
    p = note.payload
    reviews = [n for n in board.notes("change.review") if not n.payload["bot"]]
    assert p["reviews"]["prs"] == len(p["reviews"]["points"]) > 0
    assert p["reviews"]["prs"] <= len(reviews)
    assert p["reviews"]["thin"] == sum(q["thin"] for q in p["reviews"]["points"]) > 0
    assert sum(b["prs"] for b in p["reviews"]["merge_time"]["buckets"]) == sum(
        q["minutes"] is not None for q in p["reviews"]["points"])
    releases = {n.payload["name"] for n in board.notes("deploy.event") if n.payload["type"] == "release"}
    assert p["release"]["releases"] == len(releases) > 0
    merged = [n for n in board.notes("change") if n.payload["merged_at"]]
    assert p["release"]["unreleased"] == sum(not n.payload.get("release") for n in merged)
    assert sum(1 for row in p["release"]["rows"] if row["partial"]) == 1
