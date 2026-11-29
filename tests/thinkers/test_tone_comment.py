"""tone.comment: one decision model answer per sampled comment, asked once for the same input."""

from __future__ import annotations

import json

from checky.llm.gateway import ModelGateway
from conftest import run_pipeline
from fixtures.build_fixture import AUTHORS, COMMENTER
from tests.thinkers.model_stubs import Gateway

ONLY = {"feed.discussion", "tone.comment"}


def own_cache(shop, tmp_path, change=None):
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    rows = [json.loads(line) for line in (shop["cache"] / "discussions.jsonl").read_text().splitlines()]
    (cache / "discussions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in (change(rows) if change else rows)))
    return cache


def tones(board):
    comments = {n.id: n.payload for n in board.notes("github.comment")}
    return {comments[n.payload["comment"]]["comment_id"]: n.payload for n in board.notes("comment.tone")}


def test_each_comment_gets_a_tone_and_the_same_text_is_asked_once(shop_config, tmp_path):
    gateway = Gateway()
    board, runner = run_pipeline(shop_config, tmp_path / "b.sqlite", only=ONLY, gateway=gateway)
    found = tones(board)
    assert sorted(found) == sorted(n.payload["comment_id"] for n in board.notes("github.comment"))
    assert (found["c10-thanks"]["tone"], found["c10-thanks"]["thanks"]) == ("warm", 0.9)
    assert (found["c10-harsh"]["tone"], found["c10-harsh"]["thanks"]) == ("tense", 0.1)
    assert found["c12-lgtm"]["tone"] == "neutral" and found["c12-lgtm"]["confidence"] == 0.8
    assert found["c10-review"] == {**found["c10-review"], "number": 10, "merged_at": "2025-04-07T10:00:00Z",
                                   "model": "fake-jev"}
    # LGTM on a dozen pull requests is one call; the four texts of #10 are one each
    assert gateway.count("tone.comment") == 5
    # the model reads the text and the sort of comment, and nothing that names a person or a pull request
    for call in gateway.calls:
        state = json.loads(call["text"])
        assert set(state) == {"text", "type"}
        assert not any(login in call["text"] for login in (*(n.split()[0].lower() for n, _ in AUTHORS.values()),
                                                            COMMENTER))
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == []
    tone = board.notes("comment.tone")[0]
    assert tone.level == 2 and {r.dst for r in board.outgoing(tone.id, "derived_from")} == {tone.payload["comment"]}


def test_a_new_reaction_asks_nothing_and_an_edited_comment_asks_once(shop_config, shop, tmp_path):
    cfg = shop_config.model_copy(update={"github_cache": str(own_cache(shop, tmp_path))})
    gateway = Gateway()
    board, _ = run_pipeline(cfg, tmp_path / "b.sqlite", only=ONLY, gateway=gateway)
    before = {n.id for n in board.notes("comment.tone")}
    board.close()
    calls = len(gateway.calls)

    def react(rows):
        for row in rows:
            row["reactions"] = {"HEART": 5}
            for comment in row["comments"]:
                comment["reactions"] = {"THUMBS_UP": 7}
        return rows

    own_cache(shop, tmp_path, react)
    board, runner = run_pipeline(cfg, tmp_path / "b.sqlite", only=ONLY, gateway=gateway)
    assert [r["thinker"] for r in runner.report] == ["feed.discussion"]  # the comments are the same notes
    assert len(gateway.calls) == calls and {n.id for n in board.notes("comment.tone")} == before
    board.close()

    def edit(rows):
        rows = react(rows)
        for row in rows:
            for comment in row["comments"]:
                if comment["id"] == "c10-harsh":
                    comment["body"] = "Could the order be read once?"
        return rows

    own_cache(shop, tmp_path, edit)
    board, runner = run_pipeline(cfg, tmp_path / "b.sqlite", only=ONLY, gateway=gateway)
    assert gateway.count("tone.comment") == 5 + 1
    assert tones(board)["c10-harsh"]["tone"] == "neutral" and len(before & {n.id for n in board.notes("comment.tone")}) == \
        len(before) - 1


def test_an_unusable_answer_is_refused_and_the_others_stay(shop_config, tmp_path):
    def broken(purpose, text, data):
        return {"tone": {"choice": "furious", "confidence": 0.9}, "thanks": data["thanks"]} \
            if "nonsense" in text else data

    board, runner = run_pipeline(shop_config, tmp_path / "b.sqlite", only=ONLY, gateway=Gateway(answer=broken))
    run, = [r for r in runner.report if r["thinker"] == "tone.comment"]
    assert run["status"] == "partial" and run["rejected"] == 1
    assert "c10-harsh" not in tones(board) and "c10-thanks" in tones(board)


def test_without_models_no_tone_is_written(shop_config, tmp_path):
    board, runner = run_pipeline(shop_config, tmp_path / "b.sqlite", only=ONLY, gateway=ModelGateway())
    assert board.notes("comment.tone") == [] and board.notes("github.comment")
    assert {r["thinker"]: r["status"] for r in runner.report}["tone.comment"] == "skipped"


def test_a_refused_text_is_not_asked_again_in_the_same_run(shop_config, shop, tmp_path):
    def twice(rows):
        rows[0]["comments"].append({**rows[0]["comments"][0], "id": "c-again"})  # a second LGTM
        return rows

    cfg = shop_config.model_copy(update={"github_cache": str(own_cache(shop, tmp_path, twice))})

    def refuse(purpose, text, data):
        return {"tone": {"choice": "furious", "confidence": 0.9}, "thanks": data["thanks"]} if "LGTM" in text else data

    gateway = Gateway(answer=refuse)
    _, runner = run_pipeline(cfg, tmp_path / "b.sqlite", only=ONLY, gateway=gateway)
    run, = [r for r in runner.report if r["thinker"] == "tone.comment"]
    lgtm = sum(c["body"] == "LGTM" for line in (tmp_path / "cache" / "discussions.jsonl").read_text().splitlines()
               for c in json.loads(line)["comments"])
    assert run["rejected"] == lgtm > 1 and gateway.count("tone.comment") == 5
