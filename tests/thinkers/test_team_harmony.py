"""team.harmony: a ledger of team-level signals per quarter, from stub records with known numbers and from the example."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from checky.board.model import ALWAYS, Note, subject
from checky.runner.manifest import Thinker
from checky.thinkers.team_harmony import (
    BYPASS,
    DISCUSSION,
    SIGNALS,
    THEMES,
    TeamHarmony,
    effective_count,
    format_pair,
    format_value,
    headline,
    movement,
    read_depth,
    read_flow,
    read_spread,
    read_themes,
    read_tone,
)
from conftest import run_pipeline
from fixtures.build_fixture import AUTHORS, COMMENTER
from tests.thinkers.model_stubs import run_thinkers

LOGINS = ("ada", "ben", "cem", "dependabot", COMMENTER)
CHAIN = {"feed.git", "feed.github", "link.change", "feed.pull_review", "review.depth", "feed.discussion",
         "tone.comment", "team.harmony"}


def pr(number, merged, author, reviewers, **kw):
    return {"number": number, "merged": merged, "author": author, "reviewers": reviewers,
            "approvals": kw.get("approvals", len(reviewers)), "changes_requested": kw.get("changes_requested", 0),
            "threads": kw.get("threads", 1), "comments": kw.get("comments", 2), "lines": kw.get("lines", 100),
            "minutes": kw.get("minutes", 60), "thin": kw.get("thin", False), "self_merge": kw.get("self_merge", False),
            "bot": kw.get("bot", False), "signs": kw.get("signs"), "tones": kw.get("tones", [])}


# 2025-Q1 and Q3 have three active people, Q2 two (it states nothing), Q4 is the latest full quarter, 2026-Q1 partial
PULLS = [
    pr(1, "2025-02-01T10:00:00Z", "ada", ["ben"]), pr(2, "2025-02-02T10:00:00Z", "ben", ["cem"]),
    pr(3, "2025-05-01T10:00:00Z", "ada", ["ben"]), pr(4, "2025-05-02T10:00:00Z", "ben", ["ada"]),
    pr(5, "2025-08-01T10:00:00Z", "ada", ["ben", "cem"]), pr(6, "2025-08-02T10:00:00Z", "ben", ["ada", "cem"]),
    pr(7, "2025-11-01T10:00:00Z", "ada", ["ben", "cem"], changes_requested=1, threads=2, comments=4, minutes=30,
       signs=(3, 1), tones=[("warm", 0.9, 0.9), ("tense", 0.7, 0.1)]),
    pr(8, "2025-11-02T10:00:00Z", "ben", ["ada"], approvals=0, threads=0, comments=0, lines=50, minutes=90, thin=True,
       self_merge=True, signs=(1, 0), tones=[("neutral", 0.8, 0.2), ("unclear", 0.9, 0.0), ("warm", 0.5, 0.8)]),
    pr(9, "2025-11-03T10:00:00Z", "cem", ["ada"], lines=50),
    pr(98, "2025-11-04T10:00:00Z", "dependabot", ["ada"], bot=True, signs=(50, 0), tones=[("tense", 0.9, 0.0)]),
    pr(10, "2026-01-15T10:00:00Z", "ada", ["ben"]),
]


class Records(Thinker):
    """change.review, github.review, github.discussion and comment.tone for the pull requests above."""

    id, type, level, stage, frame = "stub.records", "feeder", 1, 1, "repo"
    sources = ("test",)
    produces = ("module.map", "change.review", "github.review", "github.discussion", "comment.tone")

    def __init__(self, pulls=None, with_tone=True):
        self.pulls, self.with_tone = PULLS if pulls is None else pulls, with_tone

    def fingerprint(self, ctx):
        return [self.pulls, self.with_tone]

    def run(self, ctx):
        root = ctx.emit(Note(kind="module.map", summary="Module map.", subject=[subject("repo", "shop")],
                             payload={"patterns": []}, valid_from=ALWAYS))
        for p in self.pulls:
            n, url = p["number"], f"https://github.com/example/shop/pull/{p['number']}"
            on_pr = [subject("pr", str(n))]
            review = ctx.emit(ctx.note(
                "github.review", f"Review of #{n}.", on_pr,
                {"number": n, "author": p["author"], "author_type": "Bot" if p["bot"] else "User",
                 "merged_at": p["merged"], "reviewers": p["reviewers"], "approvers": p["reviewers"][:p["approvals"]]},
                valid_from=p["merged"], locator={"url": url}))
            ctx.emit(ctx.note(
                "change.review", f"Change #{n}.", on_pr,
                {"change_id": f"pr:{n}", "pr_number": n, "merged_at": p["merged"], "author": p["author"],
                 "merged_by": p["author"] if p["self_merge"] else "someone", "bot": p["bot"],
                 "self_merge": p["self_merge"], "approvals": p["approvals"], "changes_requested": p["changes_requested"],
                 "reviewers": len(p["reviewers"]), "review_comments": p["comments"], "review_threads": p["threads"],
                 "changed_lines": p["lines"], "minutes_to_merge": p["minutes"], "thin": p["thin"]},
                valid_from=p["merged"]), sources=[review])
            if p["signs"]:
                good, bad = p["signs"]
                ctx.emit(ctx.note(
                    "github.discussion", f"Discussion of #{n}.", on_pr,
                    {"number": n, "merged_at": p["merged"], "comments_people": len(p["tones"]) + 1,
                     "comments_bots": 1, "reactions_positive": good - 1 if good else 0, "emoji_positive": 1 if good else 0,
                     "reactions_negative": bad},
                    valid_from=p["merged"], locator={"url": url}))
            for i, (tone, confidence, thanks) in enumerate(p["tones"] if self.with_tone else []):
                ctx.emit(ctx.note(
                    "comment.tone", f"Tone {i} of #{n}.", on_pr,
                    {"comment": root.id, "number": n, "merged_at": p["merged"], "tone": tone,
                     "confidence": confidence, "thanks": thanks, "model": "fake-jev"},
                    valid_from=p["merged"]), sources=[root])


def harmony(shop_config, board, pulls=None, with_tone=True, **settings):
    cfg = shop_config.model_copy(update={
        "history_since": "2025-01-01",
        "ranking": {**(shop_config.ranking or {}),
                    "harmony": {"min_people": 3, "min_pull_requests": 2, "min_comments": 2, "min_signs": 2,
                                **settings}}})
    runner = run_thinkers(cfg, board, [Records(pulls, with_tone), TeamHarmony()])
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == []
    note, = board.notes("team.harmony")
    return note


def by_id(note):
    return {s["id"]: s for s in note.payload["signals"]}


def test_the_latest_full_quarter_against_the_median_of_the_earlier_ones(shop_config, board):
    note = harmony(shop_config, board)
    p = note.payload
    assert [q["quarter"] for q in p["quarters"]] == ["2025-Q1", "2025-Q2", "2025-Q3", "2025-Q4", "2026-Q1"]
    q4 = p["quarters"][3]
    assert (q4["from"], q4["to"], q4["partial"], q4["enough_people"], q4["merged_pull_requests"]) == (
        "2025-10-01T00:00:00Z", "2026-01-01T00:00:00Z", False, True, 3)  # the bot pull request is left out
    assert q4["values"] == pytest.approx({
        "reviewers_per_pr": 4 / 3, "share_people_reviewing": 1.0, "effective_reviewers": round(1 / 0.375, 6),
        "share_changes_requested": 1 / 3, "threads_per_pr": 1.0, "comments_per_100_lines": 3.0,
        "share_self_merged": 1 / 3, "share_without_approval": 1 / 3, "share_thin": 1 / 3,
        "median_minutes_to_merge": 60, "share_positive_signs": 0.8, "share_warm": 1 / 3, "share_tense": 1 / 3,
        "share_thanks": 1 / 3}, abs=1e-6)
    # pairs: ben, cem, ada, ada; judged: warm, tense and neutral with enough confidence, not the unclear one and not
    # the warm one below 0.6, which thanks too and must not count for share_thanks either
    assert q4["n"]["effective_reviewers"] == 4 and q4["n"]["share_warm"] == 3 and q4["n"]["share_thanks"] == 3
    assert q4["n"]["share_people_reviewing"] == 3  # the headcount of a quarter with enough people is stated
    assert q4["n"]["share_positive_signs"] == 5 and q4["n"]["reviewers_per_pr"] == 3
    assert p["quarters"][-1]["partial"] and p["quarters"][-1]["to"] == "2026-01-15T10:00:00Z"
    # two active people: the quarter states nothing, no count either
    q2 = p["quarters"][1]
    assert q2 == {"quarter": "2025-Q2", "from": "2025-04-01T00:00:00Z", "to": "2025-07-01T00:00:00Z",
                  "partial": False, "enough_people": False, "merged_pull_requests": 0,
                  "values": dict.fromkeys((s[0] for s in SIGNALS), None), "n": {}}

    signals = by_id(note)
    assert list(signals) == [s[0] for s in SIGNALS]
    assert {s["group"] for s in signals.values()} == {"collaboration", "tone"}
    rpp = signals["reviewers_per_pr"]
    assert rpp["latest"] == {"quarter": "2025-Q4", "value": pytest.approx(4 / 3, abs=1e-6), "n": 3}
    assert (rpp["baseline"], rpp["movement"], rpp["reason"]) == (1.5, "down", "")  # median of 1 (Q1) and 2 (Q3)
    assert (signals["share_changes_requested"]["baseline"], signals["share_changes_requested"]["movement"]) == (0, "up")
    assert signals["threads_per_pr"]["movement"] == "level" and signals["median_minutes_to_merge"]["movement"] == "level"
    warm = signals["share_warm"]
    assert warm["latest"]["value"] == pytest.approx(1 / 3, abs=1e-6) and warm["movement"] == "not_enough_data"
    assert warm["reason"] == "No full quarter before 2025-Q4 states this value, so there is no baseline."
    assert (signals["share_positive_signs"]["unit"], signals["median_minutes_to_merge"]["unit"],
            signals["effective_reviewers"]["unit"]) == ("share", "minutes", "people")

    assert p["coverage"] == {"pull_requests": 10, "with_discussion": 2, "comments": 7, "comments_judged": 3,
                             "bot_comments": 2}
    assert p["tone_model"] == "fake-jev" and p["window_from"] == "2025-01-01" and p["window_to"] == "2026-01-15T10:00:00Z"
    assert p["thresholds"] == {"min_people": 3, "min_pull_requests": 2, "min_comments": 2, "min_signs": 2,
                               "tone_min_confidence": 0.6, "level_band": 0.05, "tone_sample_per_quarter": 400,
                               "baseline_quarters": 4}
    assert p["rule"].startswith("Calendar quarters by merge date") and "within 5% of it is level" in p["rule"]
    assert any("not how the team feels" in c for c in p["caveats"])
    assert "The tone was judged for 3 of 7 comments, a sample of at most 400 per quarter." in p["caveats"]
    assert note.summary == "Team harmony in 2025-Q4: 8 of 14 signals moved against the quarters before."
    assert note.subject == [{"type": "repo", "ref": "shop"}] and note.level == 2
    assert {board.get(r.dst).kind for r in board.outgoing(note.id, "derived_from")} == {"change.review"}


@pytest.mark.parametrize(("settings", "signal", "reason"), [
    ({"min_pull_requests": 4}, "reviewers_per_pr", "Only 3 pull requests of people were merged in 2025-Q4, fewer than 4."),
    ({"min_pull_requests": 4}, "effective_reviewers",
     "Only 3 pull requests of people were merged in 2025-Q4, fewer than 4."),
    ({"min_signs": 6}, "share_positive_signs",
     "Only 5 positive or negative reactions and emoji in 2025-Q4, fewer than 6."),
    ({"min_comments": 4}, "share_warm", "Only 3 judged comments in 2025-Q4, fewer than 4."),
    ({"min_comments": 4}, "share_thanks", "Only 3 judged comments in 2025-Q4, fewer than 4."),
    ({"tone_min_confidence": 0.95}, "share_tense", "Only 0 judged comments in 2025-Q4, fewer than 2."),
    ({"min_people": 4}, "threads_per_pr",
     "Fewer than 4 people opened or reviewed a pull request in 2025-Q4, so the quarter states nothing."),
])
def test_each_threshold_gives_no_value_and_a_reason(shop_config, board, settings, signal, reason):
    found = by_id(harmony(shop_config, board, **settings))[signal]
    assert (found["latest"]["value"], found["baseline"], found["movement"], found["reason"]) == (
        None, None, "not_enough_data", reason)


def test_without_tone_answers_the_tone_is_not_measured(shop_config, board):
    note = harmony(shop_config, board, with_tone=False)
    signals = by_id(note)
    for sid in ("share_warm", "share_tense", "share_thanks"):
        assert signals[sid]["latest"]["value"] is None
        assert signals[sid]["reason"] == "The tone of comments was not measured: no decision model answer is on the board."
    assert signals["share_positive_signs"]["latest"]["value"] == 0.8  # reactions and emoji are counted, not judged
    assert signals["reviewers_per_pr"]["latest"]["value"] is not None
    assert note.payload["tone_model"] is None and note.payload["coverage"]["comments_judged"] == 0
    assert "The tone of comments was not measured: no decision model answer is on the board." in note.payload["caveats"]


def test_a_window_without_a_full_quarter(shop_config, board):
    note = harmony(shop_config, board, pulls=[pr(1, "2025-02-01T10:00:00Z", "ada", ["ben"])])
    assert all(s["latest"] == {"quarter": None, "value": None, "n": 0} and s["reason"] ==
               "The window holds no full quarter yet." for s in note.payload["signals"])
    assert note.summary == "Team harmony has no full quarter yet, so no signal states a value."


def test_the_baseline_is_the_four_quarters_right_before_the_latest(shop_config, board):
    """A quarter without a value narrows the baseline; it does not reach back to an older quarter."""
    def two(number, merged, reviewers):
        return [pr(number, merged, "ada", reviewers), pr(number + 1, merged.replace("-01T", "-02T"), "ben", reviewers)]

    three, one = ["cem", "dan", "eve"], ["cem"]
    pulls = [*two(1, "2025-02-01T10:00:00Z", three), *two(3, "2025-05-01T10:00:00Z", three),
             pr(5, "2025-08-01T10:00:00Z", "ada", ["ben"]), pr(6, "2025-08-02T10:00:00Z", "ben", ["ada"]),
             *two(7, "2025-11-01T10:00:00Z", one), *two(9, "2026-02-01T10:00:00Z", one),
             *two(11, "2026-05-01T10:00:00Z", one), pr(13, "2026-07-15T10:00:00Z", "ada", one)]
    note = harmony(shop_config, board, pulls=pulls)
    quarters = {q["quarter"]: q["values"]["reviewers_per_pr"] for q in note.payload["quarters"]}
    assert quarters == {"2025-Q1": 3, "2025-Q2": 3, "2025-Q3": None, "2025-Q4": 1, "2026-Q1": 1, "2026-Q2": 1,
                        "2026-Q3": None}
    rpp = by_id(note)["reviewers_per_pr"]
    # 2025-Q2 to 2026-Q1, without the empty 2025-Q3: median of 3, 1 and 1; 2025-Q1 lies outside the four
    assert (rpp["latest"]["quarter"], rpp["baseline"], rpp["movement"]) == ("2026-Q2", 1, "level")


def test_movement_and_effective_reviewers():
    assert movement(1.05, 1.0, 0.05) == "level" and movement(1.06, 1.0, 0.05) == "up"
    assert movement(0.9, 1.0, 0.05) == "down" and movement(0, 0, 0.05) == "level" and movement(0.1, 0, 0.05) == "up"
    # on a zero baseline the band is an absolute step: one tense comment in thirty is no rise
    assert movement(1 / 30, 0, 0.05) == "level" and movement(0.05, 0, 0.05) == "level"
    assert movement(0.06, 0, 0.05) == "up" and movement(-0.06, 0, 0.05) == "down"
    assert movement(None, 1.0, 0.05) == movement(1.0, None, 0.05) == "not_enough_data"
    assert effective_count(["a", "b", "c", "d"]) == 4 and effective_count(["a", "a"]) == 1
    assert effective_count([]) is None


def strings(value):
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in [k, *strings(v)]]
    if isinstance(value, list):
        return [s for v in value for s in strings(v)]
    return [value] if isinstance(value, str) else []


def test_no_login_in_the_note(shop_config, board):
    note = harmony(shop_config, board)
    text = " ".join(strings(note.payload) + [note.summary] + strings(note.subject))
    assert not [login for login in LOGINS if re.search(rf"\b{re.escape(login)}\b", text, re.IGNORECASE)]


def test_the_example_chain_names_no_person(shop_config, tmp_path):
    """The real thinkers on the example, with thresholds small enough for its few pull requests."""
    cfg = shop_config.model_copy(update={"ranking": {**(shop_config.ranking or {}), "harmony": {
        "min_people": 2, "min_pull_requests": 1, "min_comments": 1, "min_signs": 1}}})
    board, runner = run_pipeline(cfg, tmp_path / "b.sqlite", only=CHAIN)
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == []
    note, = board.notes("team.harmony")
    stated = [v for q in note.payload["quarters"] for v in q["values"].values() if v is not None]
    assert stated and note.payload["coverage"]["comments_judged"] > 0
    names = {*(n.split()[0].lower() for n, _ in AUTHORS.values()), *(n for n, _ in AUTHORS.values()), *LOGINS,
             "coderabbitai"}
    text = json.dumps(note.payload) + note.summary
    assert not [name for name in names if re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE)]
    assert "person" not in {s["type"] for s in note.subject}


# ---------------------------------------------------------------------------------------------------------------
# Themes: each rule over {signal id: movement}, without a board
# ---------------------------------------------------------------------------------------------------------------

ND = "not_enough_data"
CASES = Path(__file__).parents[1] / "fixtures" / "harmony_themes_cases.json"


def moves(ids, *ways, rest=ND):
    """The movements of ``ids`` in order, the other signals ``rest``."""
    return {**{s[0]: rest for s in SIGNALS}, **dict(zip(ids, ways, strict=True))}


def case_signals(given):
    """The signals of a shared case: each [movement, baseline, latest, reason], an absent one without data."""
    rows = []
    for sid, *_ in SIGNALS:
        way, base, now, reason = given.get(sid, [ND, None, None, ""])
        rows.append({"id": sid, "movement": way, "baseline": base, "latest": {"value": now}, "reason": reason})
    return rows


SPREAD = ("reviewers_per_pr", "share_people_reviewing", "effective_reviewers")
DEPTH = DISCUSSION + BYPASS  # comments, threads, thin, without approval, self merged
TONE = ("share_warm", "share_tense", "share_thanks", "share_positive_signs")
FIGURES = {"median_minutes_to_merge": (1140, 640), "reviewers_per_pr": (1.6, 1.9), "share_without_approval": (0.115, 0.17),
           "share_tense": (0.03, 0.05), "share_people_reviewing": (0.615, 0.73), "threads_per_pr": (2.45, 1.9),
           "share_warm": (0.24, 0.31), "share_thanks": (0.15, 0.1), "comments_per_100_lines": (1.6, 1.2),
           "share_thin": (0.2, 0.25)}


def test_the_themes_cover_every_signal_in_a_fixed_order():
    assert [t[0] for t in THEMES] == ["spread", "depth", "flow", "tone"]
    assert [t[1] for t in THEMES] == ["Review spread", "Review depth", "Flow", "Tone"]
    assert sorted(sid for t in THEMES for sid in t[2]) == sorted(s[0] for s in SIGNALS)
    assert THEMES[1][2] == (*DISCUSSION, *BYPASS, "share_changes_requested")


# The port in dashboard/scripts/harmonyThemes.mjs answers the same file in harmony.test.mjs.
@pytest.mark.parametrize("case", json.loads(CASES.read_text())["cases"], ids=lambda case: case["name"])
def test_the_shared_cases(case):
    themes = read_themes(case_signals(case["signals"]))
    got = [{k: t[k] for k in ("id", "reading", "flag", "sentence", "question")} for t in themes]
    assert got == case["expect"]["themes"]
    assert headline(themes) == case["expect"]["headline"]


def test_the_shared_movements():
    for entry in json.loads(CASES.read_text())["movement"]:
        assert movement(entry["latest"], entry["baseline"], entry["band"]) == entry["expect"], entry


def test_the_shared_cases_cover_every_reading():
    cases = json.loads(CASES.read_text())["cases"]
    seen = {(t["id"], t["reading"], t["flag"]) for case in cases for t in case["expect"]["themes"]}
    assert seen >= {
        ("spread", "Broadening", "good"), ("spread", "Narrowing", "look"), ("spread", "Steady", "none"),
        ("spread", "Mixed", "none"), ("spread", "Not enough data", "none"),
        ("depth", "Getting shallower", "look"), ("depth", "Getting deeper", "good"), ("depth", "Steady", "none"),
        ("depth", "Mixed", "none"), ("depth", "Not enough data", "none"),
        ("flow", "Faster", "good"), ("flow", "Faster", "none"), ("flow", "Slower", "look"), ("flow", "Slower", "none"),
        ("flow", "Steady", "none"), ("flow", "Not enough data", "none"),
        ("tone", "More tense", "look"), ("tone", "Warmer", "good"), ("tone", "Calmer", "good"),
        ("tone", "Cooler", "none"), ("tone", "Mixed", "none"), ("tone", "Steady", "none"),
        ("tone", "First reading", "none"), ("tone", "Not measured", "none")}
    assert {case["expect"]["headline"] for case in cases} >= {
        "Steady.", "Nothing stands out.", "Steady, with one thing to look at.", "Two things to look at.",
        "One thing is going well.", "Two things are going well.", "Not enough data yet."}
    sentences = " ".join(t["sentence"] for case in cases for t in case["expect"]["themes"])
    assert "0.4%" in sentences and "<1%" not in sentences


@pytest.mark.parametrize(("ways", "reading", "flag"), [
    (("up", "up", "level"), "Broadening", "good"),
    (("up", "up", ND), "Broadening", "good"),
    (("down", "down", "level"), "Narrowing", "look"),
    (("down", "level", "level"), "Mixed", "none"),  # one down is no narrowing
    (("down", ND, "level"), "Mixed", "none"),
    (("level", "level", "level"), "Steady", "none"),
    (("level", "level", ND), "Steady", "none"),
    (("up", "down", "level"), "Mixed", "none"),
    (("up", "up", "down"), "Mixed", "none"),
    (("up", ND, ND), "Not enough data", "none"),
    ((ND, ND, ND), "Not enough data", "none"),
])
def test_review_spread(ways, reading, flag):
    theme = read_spread(moves(SPREAD, *ways), FIGURES)
    assert (theme["reading"], theme["flag"]) == (reading, flag)
    assert theme["signals"] == list(SPREAD)
    assert bool(theme["question"]) == (flag == "look")


def test_level_is_claimed_only_for_signals_that_are_level():
    one = read_spread(moves(SPREAD, "up", ND, "level"), FIGURES)["sentence"]
    assert one == ("Reviewers per pull request rose from 1.60 to 1.90, while one other signal held level and one has no "
                   "comparison yet.")
    open_ = read_spread(moves(SPREAD, "up", "up", ND), FIGURES)["sentence"]
    assert open_.endswith(", while one other signal has no comparison yet.") and "held level" not in open_
    assert read_spread(moves(SPREAD, "level", "level", ND), FIGURES)["sentence"] == (
        "Two of the three signals the reading uses held level with the quarters before, and one has no comparison yet.")


@pytest.mark.parametrize(("ways", "reading", "flag"), [
    # comments, threads, thin, without approval, self merged
    (("down", "level", "level", "up", "level"), "Getting shallower", "look"),
    (("level", "level", "up", "up", "level"), "Getting shallower", "look"),
    (("down", "down", "level", "up", "down"), "Getting shallower", "look"),  # three shallow, one deep
    # fewer comments alone is no shallower review: quieter reviews can mean cleaner changes
    (("down", "down", "level", "level", "level"), "Mixed", "none"),
    (("down", "up", "level", "up", "down"), "Mixed", "none"),  # as many deep as shallow
    (("up", "level", "level", "down", "level"), "Getting deeper", "good"),
    (("level", "level", "down", "down", "level"), "Getting deeper", "good"),
    (("up", "up", "level", "level", "level"), "Mixed", "none"),  # more comments alone is not deeper either
    (("level", "level", "level", "level", "level"), "Steady", "none"),
    (("level", ND, ND, "level", ND), "Steady", "none"),
    (("level", "level", "level", "up", "level"), "Mixed", "none"),
    (("down", ND, ND, ND, ND), "Not enough data", "none"),
])
def test_review_depth(ways, reading, flag):
    theme = read_depth(moves(DEPTH, *ways), FIGURES)
    assert (theme["reading"], theme["flag"]) == (reading, flag)
    assert "share_changes_requested" in theme["signals"]
    assert bool(theme["question"]) == (flag == "look")


def test_share_changes_requested_belongs_to_no_rule():
    for way in ("up", "down"):
        assert read_depth({**moves(DEPTH, *["level"] * 5), "share_changes_requested": way}, FIGURES)["reading"] == "Steady"


def test_review_depth_sentences():
    theme = read_depth(moves(DEPTH, "level", "down", "level", "up", "level"), FIGURES)
    assert theme["sentence"] == ("The share merged without an approval rose from 12% to 17%, and review threads per "
                                 "pull request fell from 2.45 to 1.90.")
    # a third sign is counted by what it means, not by its direction
    three = read_depth(moves(DEPTH, "down", "down", "level", "up", "level"), FIGURES)["sentence"]
    assert three.endswith(", and one more signal also points to shallower review.")
    assert read_depth(moves(DEPTH, "down", "down", "level", "level", "level"), FIGURES)["sentence"].endswith(
        ", with no rise in merges around review.")
    assert read_depth(moves(DEPTH, "down", "down", ND, ND, ND), FIGURES)["sentence"].endswith(
        "; merges around review have no comparison yet.")
    too_few = read_depth(moves(DEPTH, "down", ND, ND, ND, ND), FIGURES)["sentence"]
    assert too_few.startswith("Only one of the five signals the reading uses (comments, threads, thin reviews")


@pytest.mark.parametrize(("way", "depth", "reading", "flag"), [
    ("down", "Steady", "Faster", "good"),
    ("down", "Getting deeper", "Faster", "good"),
    ("down", "Getting shallower", "Faster", "none"),
    ("down", "Mixed", "Faster", "none"),
    ("down", "Not enough data", "Faster", "none"),
    ("up", "Steady", "Slower", "look"),
    ("up", "Getting shallower", "Slower", "look"),
    ("up", "Mixed", "Slower", "look"),
    ("up", "Getting deeper", "Slower", "none"),
    ("level", "Steady", "Steady", "none"),
    (ND, "Steady", "Not enough data", "none"),
])
def test_flow(way, depth, reading, flag):
    theme = read_flow({"median_minutes_to_merge": way}, FIGURES, depth)
    assert (theme["reading"], theme["flag"]) == (reading, flag)
    assert bool(theme["question"]) == (flag == "look")


def test_flow_sentences_follow_depth():
    def said(way, depth):
        return read_flow({"median_minutes_to_merge": way}, FIGURES, depth)["sentence"]

    assert said("down", "Steady") == "The median time to merge fell from 19.0 h to 10.7 h."
    assert said("down", "Getting shallower") == ("The median time to merge fell from 19.0 h to 10.7 h, together with "
                                                 "shallower reviews.")
    assert said("down", "Mixed") == "The median time to merge fell from 19.0 h to 10.7 h."
    assert said("up", "Getting deeper").endswith(", with the time going into deeper reviews.")
    assert read_flow({"median_minutes_to_merge": ND}, FIGURES, "Steady", "Only 3 pull requests.")["sentence"] == (
        "Only 3 pull requests.")


def test_read_themes_ties_flow_to_depth():
    signals = [{"id": sid, "movement": "level", "baseline": 1.0, "latest": {"value": 1.0}, "reason": ""}
               for sid, *_ in SIGNALS]
    shallow = {"share_without_approval": "up", "threads_per_pr": "down", "median_minutes_to_merge": "down"}
    for signal in signals:
        signal["movement"] = shallow.get(signal["id"], "level")
    themes = read_themes(signals)
    assert [(t["id"], t["reading"], t["flag"]) for t in themes] == [
        ("spread", "Steady", "none"), ("depth", "Getting shallower", "look"), ("flow", "Faster", "none"),
        ("tone", "Steady", "none")]


@pytest.mark.parametrize(("ways", "reading", "flag"), [
    # warm, tense, thanks, positive signs
    (("level", "up", "level", "level"), "More tense", "look"),
    (("up", "up", "up", "level"), "More tense", "look"),  # tense up wins over warmer
    (("up", "level", "level", "level"), "Warmer", "good"),
    ((ND, "level", "up", "level"), "Warmer", "good"),
    (("up", "down", "level", "level"), "Warmer", "good"),  # warmer wins over calmer
    (("up", "level", "down", "level"), "Mixed", "none"),  # warm up and thanks down
    (("down", "down", "up", "level"), "Mixed", "none"),
    ((ND, "down", ND, "level"), "Calmer", "good"),
    (("level", "down", "level", "up"), "Calmer", "good"),
    (("down", "down", "level", "level"), "Cooler", "none"),  # calmer needs neither warm nor thanks down
    (("down", "level", "level", "level"), "Cooler", "none"),
    (("down", ND, "down", ND), "Cooler", "none"),
    (("level", "level", "level", "down"), "Steady", "none"),
    (("level", ND, ND, "up"), "Steady", "none"),
    ((ND, ND, ND, "up"), "Not measured", "none"),  # reactions and emoji alone decide no reading
    ((ND, ND, ND, ND), "Not measured", "none"),
])
def test_tone(ways, reading, flag):
    given = moves(TONE, *ways)
    # a signal without data has no value here; one with a value and no baseline is the first reading, tested below
    figures = {sid: pair for sid, pair in FIGURES.items() if given.get(sid) != ND}
    theme = read_tone(given, figures, "The tone of comments was not measured.")
    assert (theme["reading"], theme["flag"]) == (reading, flag)
    assert bool(theme["question"]) == (flag == "look")


def test_tone_sentences():
    assert read_tone(moves(TONE, ND, ND, ND, ND), {}, "The tone of comments was not measured.")["sentence"] == (
        "The tone of comments was not measured.")
    signs = read_tone(moves(TONE, ND, ND, ND, "up"), {"share_positive_signs": (0.9, 0.95)})["sentence"]
    assert signs == ("The tone of comments was not measured; the positive share of reactions and emoji rose from 90% "
                     "to 95%.")
    assert read_tone(moves(TONE, "level", "up", "level", "level"), FIGURES)["sentence"] == (
        "The share of comments read as tense rose from 3% to 5%.")
    assert read_tone(moves(TONE, "up", "level", "down", "level"), FIGURES)["sentence"] == (
        "The share of comments read as warm rose from 24% to 31%, while the share of comments that thank or praise "
        "fell from 15% to 10%.")
    calmer = read_tone(moves(TONE, "up", "down", "level", "level"), {**FIGURES, "share_tense": (0.05, 0.03)})
    assert calmer["sentence"] == ("The share of comments read as warm rose from 24% to 31%, and the share of comments "
                                  "read as tense fell from 5% to 3%.")
    # only one comment signal has a sign: the others are not said to be level
    lone = read_tone(moves(TONE, ND, "down", ND, ND), {**FIGURES, "share_tense": (0.05, 0.03)})["sentence"]
    assert lone == "The share of comments read as tense fell from 5% to 3%, while two other signals have no comparison yet."


def test_tone_first_reading():
    figures = {"share_warm": (None, 0.31), "share_tense": (None, 0.004)}
    theme = read_tone(moves(TONE, ND, ND, ND, ND), figures, "No full quarter before 2025-Q4 states this value.")
    assert (theme["reading"], theme["flag"]) == ("First reading", "none")
    assert theme["sentence"] == ("31% of judged comments read as warm and 0.4% as tense, and there is no earlier quarter "
                                 "to compare with.")
    assert headline([theme] + [{"flag": "none", "reading": "Not enough data"}] * 3) == "Not enough data yet."


def theme(flag="none", reading="Steady"):
    return {"flag": flag, "reading": reading}


@pytest.mark.parametrize(("themes", "text"), [
    ([theme(), theme(), theme(), theme()], "Steady."),
    ([theme(), theme(reading="Not enough data"), theme(reading="Not enough data"), theme(reading="Not measured")],
     "Steady."),
    ([theme(), theme(), theme(reading="Mixed"), theme()], "Nothing stands out."),
    ([theme(), theme(reading="Faster"), theme(), theme(reading="Cooler")], "Nothing stands out."),
    ([theme("look", "Narrowing"), theme(), theme(), theme()], "Steady, with one thing to look at."),
    ([theme("look", "Narrowing"), theme("look", "Slower"), theme(), theme()], "Two things to look at."),
    ([theme("good", "Warmer"), theme(), theme(), theme()], "One thing is going well."),
    ([theme("good"), theme("good"), theme("good"), theme()], "Three things are going well."),
    ([theme("good"), theme("look"), theme(), theme()], "One thing going well, one to look at."),
    ([theme("good"), theme("look"), theme("good"), theme()], "Two things going well, one to look at."),
    ([theme(reading="Not enough data")] * 3 + [theme(reading="Not measured")], "Not enough data yet."),
    ([theme(reading="Not enough data")] * 3 + [theme(reading="First reading")], "Not enough data yet."),
])
def test_headline(themes, text):
    assert headline(themes) == text


def test_values_in_sentences():
    assert format_value("share_thin", 0.195) == "20%" and format_value("share_thin", 0.004) == "0.4%"
    assert format_pair("share_tense", 0.004, 0.012) == ["0.4%", "1.2%"]  # one precision for the pair
    assert format_value("share_thin", 0.125) == "13%"  # half up, as JavaScript's toFixed
    assert format_value("median_minutes_to_merge", 640) == "10.7 h"
    assert format_value("median_minutes_to_merge", 45) == "45 min"
    assert format_value("median_minutes_to_merge", 59.6) == "1.0 h"  # the unit follows the rounded value
    assert format_value("median_minutes_to_merge", 2879.9) == "2.0 d"
    assert format_value("median_minutes_to_merge", 3000) == "2.1 d"
    assert format_pair("reviewers_per_pr", 2, 2.4) == ["2.00", "2.40"] and format_value("effective_reviewers", 3) == "3"


def test_the_note_carries_the_themes_and_a_headline_naming_no_person(shop_config, board):
    note = harmony(shop_config, board)
    themes = note.payload["themes"]
    assert [t["id"] for t in themes] == ["spread", "depth", "flow", "tone"]
    assert [t["signals"] for t in themes] == [list(t[2]) for t in THEMES]
    assert note.payload["headline"] == headline(themes)
    # the tone shares of the stub have a latest value and no earlier quarter
    assert themes[3]["reading"] == "First reading"
    for t in themes:
        assert t["flag"] in ("look", "good", "none") and t["sentence"].endswith(".")
        assert bool(t["question"]) == (t["flag"] == "look")
    text = " ".join([note.payload["headline"], *(t[k] for t in themes for k in ("sentence", "question", "reading"))])
    assert not [login for login in LOGINS if re.search(rf"\b{re.escape(login)}\b", text, re.IGNORECASE)]
    assert "mood" not in text.lower()


def test_the_example_themes_name_no_person(shop_config, tmp_path):
    cfg = shop_config.model_copy(update={"ranking": {**(shop_config.ranking or {}), "harmony": {
        "min_people": 2, "min_pull_requests": 1, "min_comments": 1, "min_signs": 1}}})
    board, _runner = run_pipeline(cfg, tmp_path / "b.sqlite", only=CHAIN)
    note, = board.notes("team.harmony")
    text = " ".join([note.payload["headline"], *(t[k] for t in note.payload["themes"] for k in ("sentence", "question"))])
    names = {*(n.split()[0].lower() for n, _ in AUTHORS.values()), *(n for n, _ in AUTHORS.values()), *LOGINS,
             "coderabbitai"}
    assert note.payload["headline"] and not [n for n in names if re.search(rf"\b{re.escape(n)}\b", text, re.IGNORECASE)]


def test_without_a_full_quarter_no_theme_reads(shop_config, board):
    note = harmony(shop_config, board, pulls=[pr(1, "2025-02-01T10:00:00Z", "ada", ["ben"])])
    assert note.payload["headline"] == "Not enough data yet."
    assert [t["reading"] for t in note.payload["themes"]] == ["Not enough data"] * 3 + ["Not measured"]
    assert note.payload["themes"][2]["sentence"] == "The window holds no full quarter yet."


def test_the_sample_of_the_dashboard_reads_as_the_thinker_would():
    """The sample note is generated by the port; on its own signals the thinker must write the same themes."""
    path = Path(__file__).parents[2] / "dashboard" / "sample-results" / "sample" / "notes" / "team.harmony.json"
    payload, = (n["payload"] for n in json.loads(path.read_text())["notes"])
    assert payload["themes"] == read_themes(payload["signals"])
    assert payload["headline"] == headline(payload["themes"])
    assert {t["flag"] for t in payload["themes"]} == {"look", "good", "none"}
