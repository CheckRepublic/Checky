"""feed.reviews: the review log of a repository as notes."""

from __future__ import annotations

from checky.config import RepoConfig
from checky.reviews import append_review, in_force, read_reviews
from conftest import run_pipeline
from fixtures.build_fixture import fixture_config_dict


def entry(adr_id, verdict, at, **more):
    return {"adr_id": adr_id, "verdict": verdict, "reviewer": "Ada", "at": at, "comment": "",
            "draft": {"title": "Split the shop", "decision": "The changes suggest that the team decided to split the shop."},
            "refs": {"prs": [12], "issues": [3], "commits": []}, **more}


def test_the_log_is_only_appended_and_the_last_line_about_a_decision_holds(tmp_path):
    log = tmp_path / "reviews" / "shop.jsonl"
    assert read_reviews(log) == []
    for line in (entry("derived-pr-12", "rejected", "2026-12-01T09:00:00Z"),
                 entry("derived-pr-13", "confirmed", "2026-12-01T10:00:00Z"),
                 entry("derived-pr-12", "confirmed", "2026-12-02T09:00:00Z"),
                 entry("derived-pr-13", "withdrawn", "2026-12-03T09:00:00Z")):
        append_review(log, line)
    with log.open("a") as out:
        out.write("not json\n" + '{"adr_id": "derived-pr-14", "verdict": "maybe"}\n')  # skipped, not fatal
    entries = read_reviews(log)
    assert [e["verdict"] for e in entries] == ["rejected", "confirmed", "confirmed", "withdrawn"]
    assert in_force(entries) == {"derived-pr-12": 2}  # the withdrawn decision has no verdict


def test_every_line_becomes_a_note_and_one_per_decision_is_in_force(shop, tmp_path):
    log = tmp_path / "reviews.jsonl"
    append_review(log, entry("derived-pr-12", "rejected", "2026-12-01T09:00:00Z", comment="Only a clean-up."))
    append_review(log, entry("derived-pr-12", "corrected", "2026-12-02T09:00:00Z", reason="Releases were slow."))
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]) | {"reviews": str(log)})
    board, runner = run_pipeline(cfg, tmp_path / "b.sqlite", only={"feed.reviews"})
    first, second = sorted(board.notes("adr.review"), key=lambda n: n.payload["line"])
    assert (first.level, first.valid_from, first.payload["in_force"]) == (0, "2026-12-01T09:00:00Z", False)
    assert second.payload["in_force"] and second.payload["reason"] == "Releases were slow."
    assert second.summary == "Ada confirmed with a correction the derived decision derived-pr-12 on 2026-12-02."
    # the subject names what the sources of the decision stood for, so a frozen decision can still cite them
    assert second.subject == [{"type": "adr", "ref": "derived-pr-12"}, {"type": "pr", "ref": "12"},
                              {"type": "issue", "ref": "3"}]

    # one more line is new input: the thinker runs again
    append_review(log, entry("derived-pr-12", "withdrawn", "2026-12-03T09:00:00Z"))
    board.close()
    board, runner = run_pipeline(cfg, tmp_path / "b.sqlite", only={"feed.reviews"})
    assert [n.payload["in_force"] for n in board.notes("adr.review")] == [False, False, False]
    board.close()


def test_a_repository_without_a_log_has_no_review(shop_config, tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    board, runner = run_pipeline(shop_config, tmp_path / "b.sqlite", only={"feed.reviews"})
    assert board.notes("adr.review") == [] and runner.report[0]["status"] == "done"
    board.close()
