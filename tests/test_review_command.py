"""``checky review`` end to end: a full analysis of the example repository with the fake gateway, then the
real command line. The verdict lands in the review log, on the board and in the export."""

from __future__ import annotations

import json
from contextlib import closing

import pytest
import yaml
from typer.testing import CliRunner

from checky.board.store import Board
from checky.cli import app
from checky.commands.review import affected, apply_mode, draft_of, not_applied, own_budget
from checky.config import RepoConfig
from checky.reviews import in_force, read_reviews
from checky.runner.runner import discover
from conftest import run_pipeline
from fixtures.build_fixture import fixture_config_dict


@pytest.fixture()
def cli(shop, tmp_path, monkeypatch):
    """An analysed board, a repo file, and a function that runs ``checky review`` on them."""
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    monkeypatch.setenv("CHECKY_RESULTS_DIR", str(tmp_path / "results"))
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    for key in ("CHECKY_LLM_MODE", "ANTHROPIC_API_KEY", "TYPESAFE_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    # most tests here look at what runs behind a verdict, so the rest follows at once. The default is "later".
    monkeypatch.setenv("CHECKY_REVIEW_APPLY", "now")
    config = fixture_config_dict(shop["repo"], shop["cache"]) | {"reviews": str(tmp_path / "reviews.jsonl")}
    board_file = tmp_path / "board.sqlite"
    store, _ = run_pipeline(RepoConfig.model_validate(config), board_file)
    store.close()
    repo_file = tmp_path / "shop.yaml"
    repo_file.write_text(yaml.safe_dump(config), encoding="utf-8")

    def run(adr_id, verdict, *args):
        result = CliRunner().invoke(app, ["review", str(repo_file), adr_id, "--verdict", verdict, "--reviewer", "Ada",
                                          *args, "--json", "--llm", "fake", "--board", str(board_file)])
        # the command prints one JSON object per step: recorded, applied, done. The last one is the result.
        steps = [json.loads(line) for line in result.output.splitlines() if line.startswith("{")]
        run.steps = steps
        return result, (steps[-1] if steps else None)

    def follow():
        result = CliRunner().invoke(app, ["apply-reviews", str(repo_file), "--json", "--llm", "fake", "--board",
                                          str(board_file)])
        return result, json.loads(result.output.splitlines()[-1])

    run.board_file, run.log, run.results = board_file, tmp_path / "reviews.jsonl", tmp_path / "results" / config["name"]
    run.follow = follow
    return run


def waits(cli):
    """What the export says about verdicts the analysis has not followed."""
    return json.loads((cli.results / "manifest.json").read_text())["reviews"]


def decisions(board_file):
    board = Board(board_file, read_only=True)
    try:
        return {n.payload["adr_id"]: n for n in board.notes("adr")}, board.notes("adr.review")
    finally:
        board.close()


def test_a_review_changes_the_decision_on_the_board_and_in_the_export(cli):
    before, _ = decisions(cli.board_file)
    (draft,) = (i for i, n in before.items() if n.payload["origin"] == "derived")  # the example has one changepoint

    result, out = cli(draft, "corrected", "--reason", "The old layout slowed every release.", "--comment", "I decided it.")
    assert result.exit_code == 0 and out["error"] is None
    ran = {run["thinker"] for run in out["runs"]}
    assert {"feed.reviews", "adr.retro"} <= ran and "feed.git" not in ran
    after, reviews = decisions(cli.board_file)
    p = after[draft].payload
    assert (p["origin"], p["adr_status"], p["review"]["reviewer"]) == ("confirmed", "accepted", "Ada")
    assert p["decision"] == before[draft].payload["decision"]
    assert p["reviewer_reason"] == "The old layout slowed every release."
    assert [r.payload["verdict"] for r in reviews] == ["corrected"] and reviews[0].payload["in_force"]
    exported = json.loads((cli.results / "notes" / "adr.review.json").read_text())["notes"]
    assert [n["payload"]["adr_id"] for n in exported] == [draft]
    shown = {n["payload"]["adr_id"]: n["payload"]["origin"]
             for n in json.loads((cli.results / "notes" / "adr.json").read_text())["notes"]}
    assert shown[draft] == "confirmed"

    # a rejection takes the decision off the board, and the log keeps both lines
    result, out = cli(draft, "rejected", "--comment", "A feature.", "--ground", "not_architecture")
    assert result.exit_code == 0
    after, reviews = decisions(cli.board_file)
    assert draft not in after and len(read_reviews(cli.log)) == 2
    # the ground says the sorting was wrong here: the log, the review note and the coverage count it
    assert read_reviews(cli.log)[-1]["ground"] == "not_architecture"
    with closing(Board(cli.board_file)) as store:
        assert [n.payload["not_architecture"] for n in store.notes("adr.coverage")] == [1]
    result, _ = cli(draft, "confirmed", "--ground", "not_architecture")  # a ground goes with a rejection only
    assert result.exit_code == 2 and len(read_reviews(cli.log)) == 2

    # the rejected decision has no note any more: a later verdict takes its text from the log
    result, out = cli(draft, "confirmed")
    assert result.exit_code == 0
    after, reviews = decisions(cli.board_file)
    assert after[draft].payload["origin"] == "confirmed"
    assert after[draft].payload["decision"] == before[draft].payload["decision"]
    assert after[draft].payload["reviewer_reason"] == ""  # the correction belonged to the first verdict
    entries = read_reviews(cli.log)
    assert [e["verdict"] for e in entries] == ["corrected", "rejected", "confirmed"] and in_force(entries) == {draft: 2}
    assert [r.payload["in_force"] for r in sorted(reviews, key=lambda r: r.payload["line"])] == [False, False, True]

    # withdrawn: the draft of the model is back, kept from the first run
    result, out = cli(draft, "withdrawn")
    after, _ = decisions(cli.board_file)
    assert result.exit_code == 0 and after[draft].id == before[draft].id


def test_a_review_works_on_a_board_that_is_older_than_feed_reviews(cli):
    board = Board(cli.board_file)
    board.set_meta("thinkers", [t for t in board.get_meta("thinkers") if t != "feed.reviews"])
    board.close()
    before, _ = decisions(cli.board_file)
    (draft,) = (i for i, n in before.items() if n.payload["origin"] == "derived")
    result, out = cli(draft, "confirmed")
    assert result.exit_code == 0 and out["error"] is None
    after, reviews = decisions(cli.board_file)
    assert after[draft].payload["origin"] == "confirmed" and len(reviews) == 1


def test_a_verdict_the_board_does_not_show_is_reported(cli):
    before, _ = decisions(cli.board_file)
    (draft,) = (i for i, n in before.items() if n.payload["origin"] == "derived")
    board = Board(cli.board_file)
    try:
        assert not_applied(board, draft, "confirmed", []) .startswith("the verdict is in the review log, but the board")
        assert not_applied(board, draft, "rejected", []) is not None
        assert not_applied(board, draft, "withdrawn", []) is None  # a draft is what a withdrawn verdict leaves
        # the references a frozen decision may cite come from the whole pack, not only from the cited sources
        text, refs = draft_of(board, draft, [])
        pack = board.get_many(r.dst for r in board.outgoing(before[draft].id, "derived_from"))
        numbers = {n.payload["pr_number"] for n in pack if n.kind == "change" and n.payload.get("pr_number")}
        assert numbers and numbers <= set(refs["prs"]) and text["title"] == before[draft].payload["title"]
    finally:
        board.close()


def test_a_review_of_an_unknown_decision_or_without_a_correction_writes_nothing(cli):
    result, out = cli("derived-pr-99999", "confirmed")
    assert result.exit_code == 1 and "no derived decision" in out["error"]
    result, _ = cli("derived-pr-1", "corrected")
    assert result.exit_code == 2 and "needs --reason or --alternatives" in result.output
    result, _ = cli("derived-pr-1", "maybe")
    assert result.exit_code == 2
    assert not cli.log.exists()


def test_a_review_reruns_what_reads_decisions_and_nothing_before_them():
    found = affected(discover())
    assert {"feed.reviews", "adr.retro", "relate.adr", "detector.rules", "classify.drift", "topic.cluster"} <= found
    assert not found & {"feed.git", "feed.github", "parse.treesitter", "drift.diff", "drift.changepoint", "link.change"}


def test_a_review_says_recorded_then_applied_then_done_and_asks_no_model_before_the_last_step(cli):
    before, _ = decisions(cli.board_file)
    (draft,) = (i for i, n in before.items() if n.payload["origin"] == "derived")
    result, out = cli(draft, "confirmed")
    assert result.exit_code == 0
    assert [step["phase"] for step in cli.steps] == ["recorded", "applied", "done"]
    recorded, applied, done = cli.steps
    assert recorded == {"phase": "recorded", "adr_id": draft, "verdict": "confirmed", "error": None}
    # the first step makes the verdict visible with the two thinkers that need no model for it
    assert applied["error"] is None and {run["thinker"] for run in applied["runs"]} <= {"feed.reviews", "adr.retro"}
    assert applied["usage"] == {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    assert {run["thinker"] for run in applied["runs"]} < {run["thinker"] for run in done["runs"]}
    after, _ = decisions(cli.board_file)
    assert after[draft].payload["origin"] == "confirmed"



def test_by_default_a_verdict_is_shown_at_once_and_the_rest_waits_until_it_is_asked_for(cli, monkeypatch):
    monkeypatch.delenv("CHECKY_REVIEW_APPLY")
    before, _ = decisions(cli.board_file)
    (draft,) = (i for i, n in before.items() if n.payload["origin"] == "derived")
    result, out = cli(draft, "confirmed")
    assert result.exit_code == 0 and out["error"] is None
    # only what makes the verdict visible ran, and it called no model
    assert {run["thinker"] for run in out["runs"]} <= {"feed.reviews", "adr.retro"}
    assert out["usage"] == {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    after, _ = decisions(cli.board_file)
    assert after[draft].payload["origin"] == "confirmed"
    state = waits(cli)
    assert state["pending"] == 1 and state["since"]
    exported = json.loads((cli.results / "notes" / "adr.json").read_text())["notes"]
    # the export shows the verdict, although the rest waits. It still holds the draft too, marked as replaced,
    # because notes that have not followed yet point to it.
    shown = {n["payload"]["adr_id"]: n["payload"]["origin"] for n in exported if n["current"]}
    assert shown[draft] == "confirmed"
    assert [n["payload"]["origin"] for n in exported if not n["current"]] == ["derived"]

    # a second verdict on the same decision is still one decision that waits
    cli(draft, "withdrawn")
    assert waits(cli)["pending"] == 1

    # asked for: everything behind the decisions runs, and nothing waits
    result, out = cli.follow()
    assert result.exit_code == 0 and out["error"] is None and out["reviews"]["pending"] == 0
    assert {"feed.reviews", "relate.adr"} & {run["thinker"] for run in out["runs"]} or out["runs"] == []
    assert waits(cli)["pending"] == 0


def test_the_next_regular_run_follows_the_verdicts_too(cli, shop, monkeypatch):
    monkeypatch.delenv("CHECKY_REVIEW_APPLY")
    before, _ = decisions(cli.board_file)
    (draft,) = (i for i, n in before.items() if n.payload["origin"] == "derived")
    cli(draft, "confirmed")
    assert waits(cli)["pending"] == 1
    config = fixture_config_dict(shop["repo"], shop["cache"]) | {"reviews": str(cli.log)}
    store, _ = run_pipeline(RepoConfig.model_validate(config), cli.board_file)
    try:
        from checky.reviews import waiting

        assert waiting(store) == {"pending": 0, "since": None}
    finally:
        store.close()


def test_a_run_of_a_part_of_the_thinkers_follows_no_verdict(cli, shop, monkeypatch):
    monkeypatch.delenv("CHECKY_REVIEW_APPLY")
    before, _ = decisions(cli.board_file)
    (draft,) = (i for i, n in before.items() if n.payload["origin"] == "derived")
    cli(draft, "confirmed")
    config = fixture_config_dict(shop["repo"], shop["cache"]) | {"reviews": str(cli.log)}
    store, _ = run_pipeline(RepoConfig.model_validate(config), cli.board_file, only={"feed.reviews", "adr.retro"})
    try:
        from checky.reviews import waiting

        assert waiting(store)["pending"] == 1
    finally:
        store.close()


def test_the_mode_of_a_verdict_comes_from_the_environment_or_the_repo_and_a_wrong_one_stops_it(cli, shop_config, monkeypatch):
    assert apply_mode(shop_config, {}) == "later"
    shop_config.limits["review_apply"] = "now"
    assert apply_mode(shop_config, {}) == "now" and apply_mode(shop_config, {"CHECKY_REVIEW_APPLY": "later"}) == "later"
    # a wrong value is refused before the verdict is in the log
    monkeypatch.setenv("CHECKY_REVIEW_APPLY", "cheap")
    result, _ = cli("derived-pr-1", "confirmed")
    # the command line draws a box around an error and wraps the text to the width of the terminal:
    # read the sentence without the border and the line breaks
    said = " ".join(result.output.replace("│", " ").split())
    assert result.exit_code == 2 and "one of: later, now" in said and not cli.log.exists()


def test_verdicts_can_have_a_usage_log_and_a_budget_per_day_of_their_own():
    env = {"CHECKY_USAGE_LOG": "/data/llm-usage.jsonl", "CHECKY_BUDGET_ANTHROPIC_PER_DAY_USD": "20",
           "CHECKY_REVIEW_USAGE_LOG": "/data/review-usage.jsonl", "CHECKY_REVIEW_BUDGET_ANTHROPIC_PER_DAY_USD": "2"}
    own_budget(env)
    assert env["CHECKY_USAGE_LOG"] == "/data/review-usage.jsonl" and env["CHECKY_BUDGET_ANTHROPIC_PER_DAY_USD"] == "2"
    assert "CHECKY_BUDGET_TYPESAFE_PER_DAY_USD" not in env  # no own budget for Jev: its general one, here none
    untouched = {"CHECKY_USAGE_LOG": "/data/llm-usage.jsonl"}
    own_budget(untouched)
    assert untouched == {"CHECKY_USAGE_LOG": "/data/llm-usage.jsonl"}


def test_only_the_quick_step_of_a_verdict_forbids_new_questions_the_follow_up_may_ask(cli, monkeypatch):
    from checky.commands import review

    asked = []

    class Recording(review.Runner):
        def __init__(self, cfg, *args, **kwargs):
            asked.append(cfg.limits.get("adr_ask", True))
            super().__init__(cfg, *args, **kwargs)

    monkeypatch.setattr(review, "Runner", Recording)
    before, _ = decisions(cli.board_file)
    (draft,) = (i for i, n in before.items() if n.payload["origin"] == "derived")
    # mode "now": the verdict is applied without a model, then the follow-up may ask open occasions
    assert cli(draft, "confirmed")[0].exit_code == 0
    assert asked == [False, True]
    # "Apply now" is the follow-up of mode "later": it may ask too, and new drafts can show new problems
    asked.clear()
    assert cli.follow()[0].exit_code == 0
    assert asked == [True]
