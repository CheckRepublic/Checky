"""``checky review`` end to end: a full analysis of the example repository with the fake gateway, then the
real command line. The verdict lands in the review log, on the board and in the export."""

from __future__ import annotations

import json

import pytest
import yaml
from typer.testing import CliRunner

from checky.board.store import Board
from checky.cli import app
from checky.commands.review import affected, draft_of, not_applied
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

    run.board_file, run.log, run.results = board_file, tmp_path / "reviews.jsonl", tmp_path / "results" / config["name"]
    return run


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
    result, out = cli(draft, "rejected", "--comment", "Only a clean-up.")
    assert result.exit_code == 0
    after, reviews = decisions(cli.board_file)
    assert draft not in after and len(read_reviews(cli.log)) == 2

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


def test_the_first_step_keeps_the_other_drafts_though_it_asks_no_model(shop, tmp_path, monkeypatch):
    """The deferred gateway has the identity of the real one, so adr.retro finds and keeps its drafts."""
    from checky.commands.review import Deferred
    from checky.llm.gateway import FakeGateway, ModelUnavailable

    real = FakeGateway()
    deferred = Deferred(real)
    assert deferred.identity_for("adr.retro") == real.identity_for("adr.retro") and deferred.identity() == real.identity()
    with pytest.raises(ModelUnavailable):
        deferred.claude(purpose="adr.retro", system="", user="", schema={}, fake=dict)
    with pytest.raises(ModelUnavailable):
        deferred.jev(purpose="relate.adr", state="", questions={}, fake=dict)
