"""``checky watch``: a round does only what has new input, and a source that cannot be reached stops nothing."""

from __future__ import annotations

import json
import os
import subprocess
from types import SimpleNamespace

import pytest
import yaml
from typer.testing import CliRunner

from checky.cli import app
from checky.commands import fetch, watch
from checky.config import RepoConfig
from checky.gitrepo import GitRepo
from checky.llm.gateway import FakeGateway
from fixtures.build_fixture import build_fixture, fixture_config_dict


class Offline:
    name = "offline"

    def get(self, path, params=None):
        raise fetch.ApiError(0, "no connection")

    def graphql(self, query, variables):
        raise fetch.ApiError(0, "no connection")


def commit(repo, message="Touch the order service"):
    file = next(repo.rglob("OrderService.java"))
    file.write_text(file.read_text(encoding="utf-8") + "\n// one more line\n", encoding="utf-8")
    date = "2026-11-28T10:00:00+0000"
    subprocess.run(["git", "-C", str(repo), "commit", "-qam", message], check=True,
                   env={**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date})


@pytest.fixture()
def own_shop(tmp_path):
    """An example repository of its own: these tests add commits and cache lines."""
    repo = build_fixture(tmp_path)
    return {"repo": repo, "cache": tmp_path / "github-cache", "board": tmp_path / "board" / "shop.sqlite",
            "results": tmp_path / "results", "cfg": RepoConfig.model_validate(
                fixture_config_dict(repo, tmp_path / "github-cache"))}


def round_of(shop, lines=None):
    return watch.cycle(shop["cfg"], shop["board"], FakeGateway(), results=shop["results"],
                       say=(lines.append if lines is not None else lambda _line: None))


def head_of(shop):
    manifest = json.loads((shop["results"] / "shop" / "manifest.json").read_text(encoding="utf-8"))
    return next(s["commit"] for s in manifest["snapshots"] if s["label"] == "head")


def test_a_round_without_new_input_writes_nothing(own_shop):
    assert round_of(own_shop) is True  # the first round fills the board and writes the export
    manifest = own_shop["results"] / "shop" / "manifest.json"
    before = manifest.read_text(encoding="utf-8")
    lines: list[str] = []
    assert round_of(own_shop, lines) is False
    assert lines == [] and manifest.read_text(encoding="utf-8") == before


def test_a_new_commit_moves_the_head_of_the_export(own_shop):
    round_of(own_shop)
    first = head_of(own_shop)
    commit(own_shop["repo"])
    assert round_of(own_shop) is True
    assert head_of(own_shop) != first
    assert head_of(own_shop) == GitRepo(own_shop["repo"]).rev_parse("main")


def test_a_new_line_in_a_cache_file_is_new_input(own_shop):
    round_of(own_shop)
    issues = own_shop["cache"] / "issues.jsonl"
    row = {"number": 999, "title": "A new issue", "state": "open", "created_at": "2026-11-28T11:00:00Z",
           "labels": [], "user": "ada", "body": "text", "url": "https://github.com/example/shop/issues/999"}
    issues.write_text(issues.read_text(encoding="utf-8") + json.dumps(row) + "\n", encoding="utf-8")
    lines: list[str] = []
    assert round_of(own_shop, lines) is True
    ran = [line.split()[0] for line in lines if " done " in line]
    assert "feed.github" in ran and "judge.finding" not in ran  # the head is the same: no model is asked


def test_an_unfinished_run_is_not_tried_again_in_every_round(own_shop):
    from checky.llm.gateway import ModelGateway

    assert round_of(own_shop) is True  # filled with the fake models
    retry: dict[str, float] = {}

    def off_round():
        return watch.cycle(own_shop["cfg"], own_shop["board"], ModelGateway(), results=own_shop["results"],
                           say=lambda _line: None, retry_after=retry)

    off_round()  # the model thinkers run once with the models off and do not finish
    manifest = own_shop["results"] / "shop" / "manifest.json"
    before = manifest.read_text(encoding="utf-8")
    assert retry  # the unfinished runs are remembered
    assert off_round() is False  # the next round tries none of them and writes nothing
    assert manifest.read_text(encoding="utf-8") == before


def test_a_missing_export_is_written_again(own_shop):
    round_of(own_shop)
    (own_shop["results"] / "shop" / "manifest.json").unlink()
    assert round_of(own_shop) is True


def test_fetch_clone_moves_the_remote_ref(own_shop, tmp_path):
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", str(own_shop["repo"]), str(clone)], check=True)
    cfg = own_shop["cfg"].model_copy(update={"path": str(clone), "default_ref": "origin/main"})
    commit(own_shop["repo"])
    watch.fetch_clone(cfg)
    assert GitRepo(clone).rev_parse("origin/main") == GitRepo(own_shop["repo"]).rev_parse("main")


def test_a_missing_clone_is_made_first(own_shop, tmp_path, monkeypatch):
    monkeypatch.setattr(watch, "clone_url", lambda github: str(own_shop["repo"]))  # no network in a test
    clone = tmp_path / "repos" / "shop"
    lines: list[str] = []
    watch.fetch_clone(own_shop["cfg"].model_copy(update={"path": str(clone), "default_ref": "origin/main"}), lines.append)
    assert GitRepo(clone).rev_parse("origin/main") == GitRepo(own_shop["repo"]).rev_parse("main")
    assert lines == [f"no clone of shop in {clone}, cloning example/shop"]


def test_a_source_that_is_away_stops_nothing(own_shop, tmp_path):
    lines: list[str] = []
    watch.fetch_clone(own_shop["cfg"].model_copy(update={"path": str(tmp_path / "nowhere"), "github": ""}), lines.append)
    watch.fetch_github(own_shop["cfg"], lines.append, Offline())
    assert lines[0].startswith("git fetch failed") and "cannot read the repository" in lines[1]
    watch.fetch_github(own_shop["cfg"].model_copy(update={"github": ""}), lines.append, Offline())
    assert len(lines) == 2  # a repo without a GitHub name has nothing to fetch
    watch.fetch_reviews(own_shop["cfg"], lines.append, Offline())
    assert len(lines) == 3 and "cannot read the repository" in lines[2]


def test_the_hourly_fetch_leaves_the_reviews_to_their_own_interval(own_shop, monkeypatch):
    asked = []
    monkeypatch.setattr(watch, "run_fetch", lambda cfg, what, since, transport, say: asked.append(what))
    watch.fetch_github(own_shop["cfg"], print, Offline())
    watch.fetch_reviews(own_shop["cfg"], print, Offline())
    assert asked == [["pulls", "issues", "runs", "releases", "deployments"], ["reviews", "discussions"]]


def test_the_command_runs_rounds_until_it_is_stopped(own_shop, tmp_path, monkeypatch):
    repo_file = tmp_path / "shop.yaml"
    repo_file.write_text(yaml.safe_dump(fixture_config_dict(own_shop["repo"], own_shop["cache"])), encoding="utf-8")
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    monkeypatch.setenv("CHECKY_BOARDS", str(tmp_path / "boards"))
    fetched, sleeps = [], []
    monkeypatch.setattr(watch, "fetch_clone", lambda cfg, say: fetched.append("clone"))
    monkeypatch.setattr(watch, "fetch_github", lambda cfg, say: fetched.append("github"))
    monkeypatch.setattr(watch, "fetch_reviews", lambda cfg, say: fetched.append("reviews"))
    now = [0.0, 10.0, 99.0]  # the time of each round

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 3:
            raise KeyboardInterrupt

    # only the clock of the command: the board and the locks keep the real one
    monkeypatch.setattr(watch, "time", SimpleNamespace(monotonic=lambda: now[len(sleeps)], sleep=sleep))
    result = CliRunner().invoke(app, ["watch", str(repo_file), "--llm", "fake", "--interval", "5", "--fetch-interval",
                                      "10", "--github-interval", "50", "--review-interval", "90",
                                      "--results", str(own_shop["results"])])
    assert result.exit_code != 0  # stopped from outside
    assert sleeps == [5, 5, 5]
    # at 0 s all three, at 10 s the clone only, at 99 s all three again
    assert fetched == ["clone", "github", "reviews", "clone", "clone", "github", "reviews"]
    assert result.output.count("exported to") == 1
    assert (own_shop["results"] / "shop" / "manifest.json").exists()


def test_while_verdicts_wait_a_round_follows_them_only_after_a_new_commit(own_shop, tmp_path, monkeypatch):
    from contextlib import closing

    from checky.board.store import Board
    from checky.commands.review import apply, record
    from checky.reviews import waiting

    monkeypatch.delenv("CHECKY_REVIEW_APPLY", raising=False)
    monkeypatch.setenv("CHECKY_LLM_MODE", "fake")
    cfg = own_shop["cfg"]
    cfg.reviews = str(tmp_path / "reviews.jsonl")
    assert round_of(own_shop) is True

    def state():
        with closing(Board(own_shop["board"], read_only=True)) as board:
            origins = {n.payload["adr_id"]: n.payload["origin"] for n in board.notes("adr")}
            return waiting(board)["pending"], origins

    _, origins = state()
    draft = next(i for i, origin in sorted(origins.items()) if origin == "derived")
    with closing(Board(own_shop["board"], read_only=True)) as board:
        assert record(cfg, board, draft, "confirmed", "Ada") is None
    with closing(Board(own_shop["board"])) as board:
        assert apply(cfg, board, draft, "confirmed", llm="fake", export=False)["error"] is None
    assert state() == (1, {**origins, draft: "confirmed"})

    # the repository has not moved: the round shows the verdict and leaves what stands behind decisions alone
    lines: list[str] = []
    round_of(own_shop, lines)
    assert any("reviewed decisions wait" in line for line in lines)
    assert not any(line.startswith(("classify.drift", "relate.adr", "judge.finding", "detector.rules")) for line in lines)
    assert state()[0] == 1

    # a new commit: everything runs, and nothing waits
    commit(own_shop["repo"])
    assert round_of(own_shop) is True
    assert state()[0] == 0


def test_a_run_that_waits_for_its_retry_does_not_follow_the_verdicts(own_shop, tmp_path, monkeypatch):
    from contextlib import closing

    from checky.board.store import Board
    from checky.commands.review import apply, record
    from checky.llm.gateway import ModelGateway
    from checky.reviews import waiting

    monkeypatch.delenv("CHECKY_REVIEW_APPLY", raising=False)
    monkeypatch.setenv("CHECKY_LLM_MODE", "fake")
    cfg = own_shop["cfg"]
    cfg.reviews = str(tmp_path / "reviews.jsonl")
    assert round_of(own_shop) is True

    def pending():
        with closing(Board(own_shop["board"], read_only=True)) as board:
            return waiting(board)["pending"]

    with closing(Board(own_shop["board"], read_only=True)) as board:
        draft = next(n.payload["adr_id"] for n in board.notes("adr") if n.payload["origin"] == "derived")
        assert record(cfg, board, draft, "confirmed", "Ada") is None
    with closing(Board(own_shop["board"])) as board:
        assert apply(cfg, board, draft, "confirmed", llm="fake", export=False)["error"] is None
    assert pending() == 1

    # mode "now": no thinker is held for the verdicts. With the models off the thinkers behind them stop.
    monkeypatch.setenv("CHECKY_REVIEW_APPLY", "now")
    retry: dict[str, float] = {}
    for _ in range(2):
        watch.cycle(cfg, own_shop["board"], ModelGateway(), results=own_shop["results"], say=lambda _line: None,
                    retry_after=retry)
        # the second round tries none of them again: that does not follow the verdict either
        assert pending() == 1
