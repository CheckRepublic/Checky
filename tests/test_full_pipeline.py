"""The whole catalogue in one run: every discovered thinker on the example repo, with the fake model gateway.

The example runs in its complete configuration (``complete_config_dict``): scanner results, a deployment,
a saved question and a light snapshot at every quarter start, with one more commit that switches a test off.
So every thinker has work, every kind of note occurs, and all sorts of frames take part: repo, key and light
snapshots, key and light pairs.
"""

from __future__ import annotations

import pytest

from checky import kinds
from checky.config import RepoConfig
from checky.runner.runner import check_catalog, discover
from conftest import run_pipeline
from fixtures.build_fixture import TEST, complete_config_dict
from tests.thinkers.stage2_support import clone_with_commit

THINKERS = (
    "adr.retro", "answer.agent", "api.surface", "briefing.persona", "briefing.today", "change.hotspots", "classify.drift",
    "cohort.ai", "detector.change", "detector.disabled", "detector.duplicates", "detector.review", "detector.rules",
    "detector.structure", "detector.untested", "drift.cause", "drift.changepoint", "drift.diff", "evidence.spans", "feed.ci",
    "feed.config", "feed.discussion", "feed.docs", "feed.git", "feed.github", "feed.pull_review", "feed.reviews",
    "feed.scan", "flow.facts",
    "history.churn", "import.scan", "insights.facts", "judge.finding", "link.change", "metric.change", "metric.structure",
    "module.facts",
    "news.facts", "parse.treesitter", "rank.score", "relate.adr", "resolve.imports", "review.depth",
    "signal.ai_marker", "team.harmony", "test.map", "tone.comment", "topic.cluster", "triage.change",
    "triage.finding", "verdict.balance", "work.facts",
)
# every kind a thinker of the catalogue produces
KINDS = (
    "adr", "adr.coverage", "adr.occasion", "adr.review", "answer", "api.spec", "api.surface", "briefing",
    "briefing.today", "change", "change.ai_signal", "change.hotspots", "change.review", "change.triage", "ci.run",
    "code.dependency_graph", "code.span", "code.symbols", "code.test_map", "cohort.report", "comment.tone",
    "deploy.event",
    "drift.cause", "drift.changepoint", "drift.item", "drift.verdict", "finding.candidate", "finding.ranked",
    "finding.triage", "flow.facts",
    "git.commit", "github.comment", "github.discussion", "github.issue", "github.pull_request", "github.review",
    "history.churn", "history.cochange",
    "history.ownership", "insights.facts", "judgment", "metric.value",
    "module.facts",
    "module.map", "news.facts", "persona", "question",
    "repo.snapshot", "rule", "rule.check", "scan.finding", "team.harmony", "topic", "verdict.balance", "work.facts",
)
RELATIONS_BETWEEN_DECISIONS = ("supersedes", "patches", "relates_to")


@pytest.fixture(scope="module")
def full(shop, tmp_path_factory):
    # One more commit switches the test of the example off, so detector.disabled has work too. The example
    # itself keeps its commits: the note ids follow from them, and other tests rely on the order of these ids.
    repo = tmp_path_factory.mktemp("repo") / "shop"
    test = f"{TEST}/orders/OrderServiceTest.java"

    def switch_off(git):
        text = (repo / test).read_text(encoding="utf-8")
        (repo / test).write_text(text.replace("    @Test\n", "    @org.junit.jupiter.api.Disabled\n    @Test\n"),
                                 encoding="utf-8")
        git("add", "--", test)

    clone_with_commit(shop, repo, switch_off, "Switch the order test off")
    cfg = RepoConfig.model_validate(complete_config_dict(repo, shop["cache"]))
    board, runner = run_pipeline(cfg, tmp_path_factory.mktemp("full") / "shop.sqlite")
    yield board, runner
    board.close()


def test_the_catalogue_is_complete_and_has_no_cycle():
    found = discover()
    order = check_catalog(found, strict=True)  # strict: every kind a thinker needs has a writer
    assert tuple(sorted(t.id for t in order)) == THINKERS and len(THINKERS) == 52
    assert tuple(sorted({kind for t in found for kind in t.produces})) == KINDS
    # question is the one kind a command writes too (checky ask). Every registered kind has a writer
    assert set(KINDS) == set(kinds.all_kinds())


def test_every_thinker_ran_and_nothing_failed_or_was_rejected(full):
    board, runner = full
    assert runner.dropped == []
    assert [r for r in runner.report if r["status"] != "done"] == []
    assert [(r["thinker"], r["frame"], r["rejected"]) for r in runner.report if r["rejected"]] == []
    runs = board.runs()
    assert {r["thinker"] for r in runs if r["status"] == "done"} == set(THINKERS)
    assert [(r["thinker"], r["status"]) for r in runs if r["status"] != "done"] == []
    assert [(r["thinker"], r["rejected"]) for r in runs if r["rejected"]] == []
    # no thinker stopped early at its token budget
    assert [(r["thinker"], r["error"]) for r in runs if r["error"]] == []


def test_every_kind_and_note_producing_thinker_has_a_current_note(full):
    board, _runner = full
    counts = board.counts_by_kind()
    assert [kind for kind in KINDS if not counts.get(kind)] == []
    assert set(counts) == set(KINDS)
    writers = {note.thinker for note in board.notes()}
    assert writers == {thinker.id for thinker in discover() if thinker.produces}


def test_the_example_holds_every_source_in_both_of_its_forms(full):
    board, runner = full
    events = {n.payload["type"] for n in board.notes("deploy.event")}
    assert events == {"release", "deployment"}
    assert [n.payload["saved"] for n in board.notes("question")] == [True]
    assert {n.payload["origin"] for n in board.notes("adr")} == {"documented", "derived"}
    assert {n.payload["tool"] for n in board.notes("scan.finding")} == {"sample-scanner"}
    scanner = [n for n in board.notes("finding.candidate") if n.payload["detector"] == "scanner"]
    assert scanner and all(n.payload["analysis_status"] == "analysed" for n in scanner)
    frames = {(f.type, f.key_frame) for f in runner.frames}
    assert frames == {("repo", True), ("snapshot", True), ("snapshot", False), ("pair", True), ("pair", False)}
    assert {n.thinker for n in board.notes("question")} == {"feed.config"}
    assert len(board.notes("answer")) == 1  # the saved question has its answer


def test_relate_adr_wrote_relations_between_decisions(full):
    board, _runner = full
    decisions = {n.id for n in board.notes("adr")}
    stated = [r for r in board.relations()
              if r.type in RELATIONS_BETWEEN_DECISIONS and r.src in decisions and r.dst in decisions]
    assert stated and all(r.confidence == 0.6 for r in stated)
    run = next(r for r in board.runs() if r["thinker"] == "relate.adr")
    assert run["status"] == "done" and run["output_ids"] == [] and run["models"] == "fake"
    assert run["id"] in board.current_run_ids() and board.run_has_relations(run["id"])
