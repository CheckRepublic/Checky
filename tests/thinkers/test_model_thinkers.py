"""The six model thinkers together: their manifests, one run of the whole chain, and a second board."""

from __future__ import annotations

from checky.board.store import Board
from checky.runner.runner import check_catalog, discover
from checky.thinkers.adr_retro import AdrRetro
from checky.thinkers.classify_drift import ClassifyDrift
from checky.thinkers.judge_finding import JudgeFinding
from checky.thinkers.relate_adr import RelateAdr
from checky.thinkers.topic_cluster import TopicCluster
from checky.thinkers.triage_change import TriageChange
from checky.thinkers.triage_finding import TriageFinding

from .model_stubs import ADR_BILLING, Changes, Decisions, Drift, Findings, Gateway, run_thinkers

# id: (type, level, stage, frame, required inputs, optional inputs, outputs), as the catalogue states them.
# Two inputs differ from the catalogue on purpose: classify.drift also reads the metric series of a pair
# (docs/adr/0204), and topic.cluster needs no decision (docs/adr/0195).
CATALOGUE = {
    "triage.finding": ("decision_model", 2, 2, "snapshot", {"finding.ranked"}, set(), ("finding.triage",)),
    "triage.change": ("decision_model", 2, 3, "repo", {"change"}, set(), ("change.triage",)),
    "judge.finding": ("llm", 3, 2, "snapshot", {"finding.ranked", "code.span"}, {"finding.triage", "drift.verdict"},
                      ("judgment",)),
    "classify.drift": ("decision_model", 3, 3, "pair", {"drift.item"}, {"change", "adr", "metric.value"},
                       ("drift.verdict",)),
    "adr.retro": ("llm", 3, 3, "repo", {"change", "change.triage"},
                  {"drift.item", "drift.changepoint", "git.commit", "github.pull_request", "github.issue", "adr.review"},
                  ("adr", "adr.occasion", "adr.coverage")),
    "relate.adr": ("decision_model", 3, 3, "repo", {"adr"}, set(), ()),
    "topic.cluster": ("llm", 4, 5, "snapshot", {"judgment"}, {"adr"}, ("topic",)),
    # the seventh model thinker reads the measured facts of a comparison, not the chain above: its run, its
    # second run and its second board are in test_briefing_today.py
    "briefing.today": ("llm", 4, 5, "pair", {"news.facts", "persona"}, set(), ("briefing.today",)),
    # reads the sampled comments of feed.discussion, apart from the chain above: its runs are in test_tone_comment.py
    "tone.comment": ("decision_model", 2, 5, "repo", {"github.comment"}, set(), ("comment.tone",)),
}


def model_thinkers():
    return [TriageFinding(), TriageChange(), JudgeFinding(), ClassifyDrift(), AdrRetro(), RelateAdr(), TopicCluster()]


def stubs():
    return [Findings(count=4), Drift(changepoints=True), Changes(), Decisions(ADR_BILLING)]


def test_manifests_match_the_catalogue():
    found = {t.id: t for t in discover()}
    for thinker_id, (type_, level, stage, frame, required, optional_kinds, produces) in CATALOGUE.items():
        t = found[thinker_id]
        assert (t.type, t.level, t.stage, t.frame, t.produces) == (type_, level, stage, frame, produces)
        assert {c.kind for c in t.consumes if not c.optional} == required
        assert {c.kind for c in t.consumes if c.optional} == optional_kinds
        assert t.budget_tokens > 0
    assert found["judge.finding"].budget_tokens == 300_000


def test_the_chain_runs_in_an_order_without_a_cycle():
    order = [t.id for t in check_catalog(stubs() + model_thinkers())]
    assert order.index("triage.finding") < order.index("judge.finding") < order.index("topic.cluster")
    assert order.index("adr.retro") < order.index("classify.drift") < order.index("judge.finding")
    assert order.index("triage.change") < order.index("adr.retro") < order.index("relate.adr")


def test_one_run_of_all_model_thinkers_with_the_fake_gateway(shop_config, tmp_path):
    def run(name):
        store = Board(tmp_path / name)
        gateway = Gateway()
        runner = run_thinkers(shop_config, store, stubs() + model_thinkers(), gateway)
        return store, runner, gateway

    board, runner, gateway = run("a.sqlite")
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"] or r["error"]] == []
    counts = board.counts_by_kind()
    assert counts["finding.triage"] == 4 and counts["judgment"] == 4 and counts["drift.verdict"] == 4
    assert counts["adr"] == 2 and counts["topic"] >= 2  # one documented decision, one draft of the step
    assert counts["change.triage"] == 4 and counts["adr.occasion"] == 1 and counts["adr.coverage"] == 1
    drafts = [n for n in board.notes("adr") if n.payload["origin"] == "derived"]
    assert all(n.thinker == "adr.retro" and n.payload["adr_status"] == "proposed" for n in drafts)
    assert any(r.type == "relates_to" and board.get(r.src).kind == "adr" for r in board.relations())
    used = {c["purpose"] for c in gateway.calls}
    assert used == {"triage.finding", "triage.change", "judge.finding", "classify.drift", "adr.retro", "relate.adr",
                    "topic.cluster"}

    # nothing changed: a second run on the same board executes no thinker and asks no model
    calls = len(gateway.calls)
    again = run_thinkers(shop_config, board, stubs() + model_thinkers(), gateway)
    assert again.report == [] and len(gateway.calls) == calls

    # a second board from zero gives the same notes: the fake answers are built from the input alone
    other, _, _ = run("b.sqlite")
    assert {n.id for n in other.notes()} == {n.id for n in board.notes()}
    board.close()
    other.close()


def test_every_model_thinker_says_what_its_model_does_and_no_other_thinker_does():
    found = discover()
    assert [t.id for t in found if t.type in ("llm", "decision_model") and not t.model_use.strip()] == []
    assert [t.id for t in found if t.type in ("feeder", "deterministic") and t.model_use] == []
    # answer.agent is typed llm but also asks the decision model to route a question
    assert "decision model" in next(t for t in found if t.id == "answer.agent").model_use
