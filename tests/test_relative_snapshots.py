"""Snapshots that are counted back from the head commit: "prev", "d30" and one light snapshot per day (ADR 0251)."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from checky.board.model import Frame
from checky.config import RepoConfig
from checky.export import export_board
from checky.runner.runner import resolve_frames
from checky.thinkers.briefing_persona import _previous_key
from conftest import run_pipeline
from fixtures.build_fixture import fixture_config_dict

RELATIVE = [{"label": "d30", "days_before_head": 30}, {"label": "prev", "days_before_head": 0}]

# One line of commits, oldest first. The head is half an hour after midnight UTC: its day is the 27th.
HISTORY = {
    "c00": "2025-02-20T10:00:00Z",
    "c01": "2026-09-20T12:00:00Z",
    "c02": "2026-10-27T23:59:59Z",  # the last commit before 2026-10-28, which is 30 days before the 27th
    "c03": "2026-10-28T00:00:01Z",
    "c04": "2026-11-13T10:00:00Z",
    "c05": "2026-11-20T10:00:00Z",  # a Friday, and nothing on the weekend after it
    "c06": "2026-11-24T09:00:00Z",
    "c07": "2026-11-25T15:00:00Z",
    "c08": "2026-11-26T23:30:00Z",  # the 27th in Munich, and the day before the head in UTC
    "c09": "2026-11-27T00:30:00Z",
}


class Clone:
    """A stand-in for the clone. "origin/main" is the newest commit, "HEAD" is a checkout that was never moved."""

    def __init__(self, history: dict[str, str], stale: str = "c01"):
        self.history, self.stale = history, stale
        self.asked: list[tuple[str, str]] = []

    def rev_parse(self, ref):
        return {"origin/main": list(self.history)[-1], "HEAD": self.stale}.get(ref, ref)

    def commit_date(self, sha):
        return self.history[sha]

    def commit_before(self, date, ref):
        self.asked.append((date, ref))
        tip = self.history[self.rev_parse(ref)]
        older = [sha for sha, at in self.history.items() if at <= f"{date}T00:00:00Z" and at <= tip]
        if not older:
            raise ValueError(f"no commit before {date} on {ref}")
        return older[-1]


def config(shop_config, **changes) -> RepoConfig:
    data = {**shop_config.model_dump(), "default_ref": "HEAD", "quarterly_since": None, "compare": [["t0", "head"]],
            "snapshots": [{"label": "t0", "commit": "c00"}, {"label": "head", "ref": "origin/main"}]}
    return RepoConfig.model_validate({**data, **changes})


def snapshots(frames: list[Frame]) -> list[tuple[str, str]]:
    return [(f.label, f.commit) for f in frames if f.type == "snapshot"]


def pairs(frames: list[Frame]) -> list[tuple[str, str, bool]]:
    return [(f.label, f.key, f.key_frame) for f in frames if f.type == "pair"]


def test_prev_and_d30_are_counted_back_from_the_utc_day_of_the_head_commit(shop_config):
    clone = Clone(HISTORY)
    cfg = config(shop_config, snapshots=[{"label": "t0", "commit": "c00"}, *RELATIVE,
                                         {"label": "head", "ref": "origin/main"}])
    frames = resolve_frames(cfg, clone)
    assert snapshots(frames) == [("t0", "c00"), ("d30", "c02"), ("prev", "c08"), ("head", "c09")]
    # on the commit of the head snapshot, not on default_ref: that one stands at c01 here
    assert clone.asked == [("2026-10-28", "c09"), ("2026-11-27", "c09")]
    flags = {f.label: (f.relative, f.key_frame) for f in frames if f.type == "snapshot"}
    assert flags == {"t0": (False, True), "d30": (True, True), "prev": (True, True), "head": (False, True)}


def test_each_day_before_prev_is_a_light_snapshot_named_by_its_date(shop_config):
    frames = resolve_frames(config(shop_config, snapshots=[{"label": "t0", "commit": "c00"}, *RELATIVE,
                                                           {"label": "head", "ref": "origin/main"}], daily_light=13),
                            Clone(HISTORY))
    daily = [f for f in frames if f.type == "snapshot" and f.relative and f.label not in ("d30", "prev")]
    # 13 days, from the end of the 13th to the end of the 25th. A day without a commit of its own shows the
    # commit of an earlier day again and is skipped: 9 days are.
    assert [(f.label, f.commit) for f in daily] == [("2026-11-13", "c04"), ("2026-11-20", "c05"),
                                                    ("2026-11-24", "c06"), ("2026-11-25", "c07")]
    assert all(not f.key_frame for f in daily)
    assert [f.label for f in frames if f.type == "snapshot"] == [
        "t0", "d30", "2026-11-13", "2026-11-20", "2026-11-24", "2026-11-25", "prev", "head"]


def test_a_day_that_shows_a_commit_already_taken_is_skipped(shop_config):
    # nothing was committed on the 26th: "prev" and the day before it show the same commit
    history = {sha: at for sha, at in HISTORY.items() if sha != "c08"}
    frames = resolve_frames(config(shop_config, snapshots=[{"label": "head", "ref": "origin/main"}, *RELATIVE],
                                   daily_light=2), Clone(history))
    assert snapshots(frames) == [("d30", "c02"), ("2026-11-24", "c06"), ("prev", "c07"), ("head", "c09")]
    # a day is also skipped when a named snapshot holds its commit
    pinned = config(shop_config, snapshots=[{"label": "pinned", "commit": "c06"}, {"label": "head", "ref": "origin/main"}],
                    daily_light=2)
    assert snapshots(resolve_frames(pinned, Clone(history))) == [("pinned", "c06"), ("2026-11-25", "c07"),
                                                                 ("head", "c09")]


def test_a_history_that_is_too_short_skips_the_relative_snapshot(shop_config):
    young = {"c08": HISTORY["c08"], "c09": HISTORY["c09"]}
    cfg = config(shop_config, snapshots=[{"label": "head", "ref": "origin/main"}, *RELATIVE], daily_light=13,
                 compare=[["d30", "head"], ["prev", "head"]])
    frames = resolve_frames(cfg, Clone(young, stale="c08"))
    assert snapshots(frames) == [("prev", "c08"), ("head", "c09")]
    assert [label for label, _key, _is_key in pairs(frames)] == ["prev..head"]
    # a repository with one commit has no day before: only the head is left
    assert snapshots(resolve_frames(cfg, Clone({"c09": HISTORY["c09"]}, stale="c09"))) == [("head", "c09")]


def test_the_steps_between_the_snapshots_do_not_change(shop_config):
    base = {"default_ref": "origin/main", "quarterly_since": "2026-07-01"}
    before = resolve_frames(config(shop_config, **base), Clone(HISTORY))
    assert pairs(before) == [("t0..head", "pair:c00..c09", True), ("t0..2026-10", "pair:c00..c01", False),
                             ("2026-10..head", "pair:c01..c09", False)]
    relative = config(shop_config, **base, daily_light=13, compare=[["t0", "head"], ["d30", "head"], ["prev", "head"]],
                      snapshots=[{"label": "t0", "commit": "c00"}, {"label": "head", "ref": "origin/main"}, *RELATIVE])
    after = resolve_frames(relative, Clone(HISTORY))
    assert len([f for f in after if f.type == "snapshot" and f.relative]) == 6
    # the same steps with the same keys, and the first pair is still the first
    declared = [("d30..head", "pair:c02..c09", True), ("prev..head", "pair:c08..c09", True)]
    assert pairs(after) == [pairs(before)[0], *declared, *pairs(before)[1:]]
    # and the snapshots that are not relative are the same ones
    assert [f.to_json() for f in after if f.type == "snapshot" and not f.relative] == \
           [f.to_json() for f in before if f.type == "snapshot"]


def test_a_frame_keeps_the_flag_through_the_board(shop_config):
    frames = resolve_frames(config(shop_config, snapshots=[{"label": "head", "ref": "origin/main"}, *RELATIVE],
                                   compare=[["d30", "head"], ["prev", "head"]]), Clone(HISTORY))
    again = [Frame.from_json(json.loads(json.dumps(f.to_json()))) for f in frames]
    assert [(f.label, f.relative) for f in again] == [("repo", False), ("d30", True), ("prev", True), ("head", False),
                                                      ("d30..head", False), ("prev..head", False)]
    # a frame that a run recorded before the flag existed is not relative
    old = {key: value for key, value in frames[1].to_json().items() if key != "relative"}
    assert Frame.from_json(old).relative is False


def test_the_snapshot_before_the_head_is_never_a_relative_one(shop_config):
    frames = resolve_frames(config(shop_config, snapshots=[{"label": "t0", "commit": "c00"}, *RELATIVE,
                                                           {"label": "head", "ref": "origin/main"}], daily_light=13),
                            Clone(HISTORY))
    by_label = {f.label: f for f in frames}

    def previous(label):
        ctx = SimpleNamespace(frame=by_label[label], snapshot_frames=lambda: [f for f in frames if f.type == "snapshot"])
        found = _previous_key(ctx)
        return found.label if found else None

    assert previous("head") == "t0" and previous("prev") == "t0" and previous("t0") is None


@pytest.fixture(scope="module")
def analysed(shop, tmp_path_factory):
    """The example repository with the snapshots of the three real repo files, run once with the fake gateway."""
    data = fixture_config_dict(shop["repo"], shop["cache"])
    data["snapshots"] += RELATIVE
    data["daily_light"] = 13
    data["compare"] = [["t0", "head"], ["d30", "head"], ["prev", "head"]]
    cfg = RepoConfig.model_validate(data)
    folder = tmp_path_factory.mktemp("relative")
    board, runner = run_pipeline(cfg, folder / "shop.sqlite")
    return cfg, board, runner, folder


def test_the_example_resolves_its_relative_snapshots_on_the_real_clone(analysed, shop_board):
    _cfg, _board, runner, _folder = analysed
    snaps = {f.label: f for f in runner.frames if f.type == "snapshot"}
    # the head is of 2026-10-05: the day before ends with the commit of 09-07, and 30 days before with the one of 08-03.
    # The 13 days before "prev" show the commit of 09-07 again, so none of them is a snapshot.
    assert [(f.label, (f.date or "")[:10], f.relative) for f in snaps.values()] == [
        ("t0", "2025-02-10", False), ("d30", "2026-08-03", True), ("prev", "2026-09-07", True),
        ("head", "2026-10-05", False)]
    assert [(f.label, f.key_frame) for f in runner.frames if f.type == "pair"] == [
        ("t0..head", True), ("d30..head", True), ("prev..head", True)]
    plain = {f.label: f.key for f in shop_board[1].frames}
    assert {label: f.key for label, f in snaps.items() if not f.relative} == {"t0": plain["t0"], "head": plain["head"]}


def test_the_example_still_runs_with_relative_snapshots(analysed):
    _cfg, board, runner, _folder = analysed
    assert [(r["thinker"], r["frame"], r["status"], r["rejected"]) for r in runner.report
            if r["status"] != "done" or r["rejected"]] == []
    frames = {f.label: f.key for f in runner.frames}
    # a relative key snapshot is analysed in full, and its comparison with the head is measured
    for label in ("d30", "prev"):
        assert board.notes("code.dependency_graph", frames=[frames[label]]), label
        assert board.analysis_completed("drift.diff", frames[f"{label}..head"]), label
    # the briefing of the head compares with t0, as it does without relative snapshots
    against = {entry["against"] for note in board.notes("briefing", frames=[frames["head"]])
               for entry in note.payload["trend"].values() if entry.get("against")}
    assert against == {"t0"}


def test_every_comparison_with_the_head_has_its_facts_and_one_briefing_of_the_day_per_role(analysed):
    _cfg, board, runner, _folder = analysed
    label = {f.key: f.label for f in runner.frames if f.type == "pair"}
    facts = {label[n.frame]: n for n in board.notes("news.facts")}
    assert {pair: n.payload["compare"] for pair, n in facts.items()} == {
        "t0..head": "t0", "d30..head": "d30", "prev..head": "prev"}
    # the briefing of a role is in the frame of its comparison and names the facts of that frame
    briefings = sorted((label[n.frame], n.payload["role"], n.payload["compare"], n.payload["facts"])
                       for n in board.notes("briefing.today"))
    assert briefings == sorted((pair, role, n.payload["compare"], n.id)
                               for pair, n in facts.items() for role in ("cto", "engineer"))


def test_what_is_read_over_a_long_time_does_not_change_with_relative_snapshots(analysed, shop_board):
    _cfg, board, runner, _folder = analysed
    plain = shop_board[0]
    head = next(f.key for f in runner.frames if f.label == "head")
    # the restructuring and the decision drafts derived from it: "prev..head" and "d30..head" are no changepoints
    for kind in ("drift.changepoint", "adr"):
        assert [n.id for n in board.notes(kind)] == [n.id for n in plain.notes(kind)] != [], kind
    # and the trend of the head briefing has one point per snapshot that stays
    for note in board.notes("briefing", frames=[head]):
        assert {tuple(point["label"] for point in entry["series"]) for entry in note.payload["trend"].values()} == {
            ("t0", "head")}


def test_a_second_run_with_relative_snapshots_executes_nothing(analysed):
    cfg, board, _runner, folder = analysed
    notes = board.counts_by_kind(current_only=False)
    again, again_runner = run_pipeline(cfg, folder / "shop.sqlite")
    assert again_runner.report == [] and again.counts_by_kind(current_only=False) == notes
    again.close()


def test_the_manifest_marks_a_relative_snapshot(analysed):
    cfg, board, _runner, folder = analysed
    manifest = json.loads((export_board(cfg, board, None, folder / "results") / "manifest.json").read_text())
    assert [(s["label"], s["relative"], s["key"]) for s in manifest["snapshots"]] == [
        ("t0", False, True), ("d30", True, True), ("prev", True, True), ("head", False, True)]
    assert all("relative" not in pair for pair in manifest["pairs"])
