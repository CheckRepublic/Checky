"""Robustness: two full runs give the same top findings and the same notes, and a rerun does nothing."""

from __future__ import annotations

from checky.export import top_findings
from tests.conftest import run_pipeline

DETERMINISTIC = ("feeder", "deterministic")


def test_two_full_runs_give_the_same_findings_and_note_ids(shop_config, tmp_path):
    first, first_runner = run_pipeline(shop_config, tmp_path / "one" / "shop.sqlite")
    second, second_runner = run_pipeline(shop_config, tmp_path / "two" / "shop.sqlite")
    assert [r for r in first_runner.report if r["status"] == "failed"] == []
    assert [(r["thinker"], r["frame"], r["status"], r["notes"]) for r in first_runner.report] == [
        (r["thinker"], r["frame"], r["status"], r["notes"]) for r in second_runner.report]

    snapshots = [f for f in first_runner.frames if f.type == "snapshot"]
    assert [f.key for f in snapshots] == [f.key for f in second_runner.frames if f.type == "snapshot"]
    for frame in snapshots:
        top = top_findings(first, frame.key)
        assert len(top) >= 5 and [rank for rank, _key in top] == list(range(1, len(top) + 1))
        assert top == top_findings(second, frame.key)

    thinkers = {t.id: t for t in first_runner.order}
    kinds = sorted({kind for t in thinkers.values() if t.type in DETERMINISTIC for kind in t.produces})
    stage2 = {"history.churn", "history.cochange", "history.ownership", "metric.value", "finding.candidate",
              "code.span", "finding.ranked", "briefing"}
    # rules measure the facts of the briefing of the day, the chart data and the balance, so their note ids are
    # equal too
    stage5 = {"news.facts", "insights.facts", "verdict.balance"}
    assert stage2 | stage5 <= set(kinds)
    for kind in kinds:
        ids = [n.id for n in first.notes(kind) if thinkers[n.thinker].type in DETERMINISTIC]
        assert ids == [n.id for n in second.notes(kind) if thinkers[n.thinker].type in DETERMINISTIC], kind
        assert ids or kind not in stage2 | stage5, kind
    assert sorted(r.to_json().items() for r in first.relations()) == sorted(r.to_json().items() for r in second.relations())
    first.close()
    second.close()


def test_a_second_run_on_the_same_board_does_nothing(shop_config, tmp_path):
    board, runner = run_pipeline(shop_config, tmp_path / "shop.sqlite")
    notes = board.counts_by_kind(current_only=False)
    top = top_findings(board, next(f.key for f in runner.frames if f.label == "head"))
    again, again_runner = run_pipeline(shop_config, tmp_path / "shop.sqlite")
    assert again_runner.report == []
    assert again.counts_by_kind(current_only=False) == notes
    assert top_findings(again, next(f.key for f in again_runner.frames if f.label == "head")) == top
