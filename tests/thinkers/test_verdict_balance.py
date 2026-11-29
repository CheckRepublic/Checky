import pytest

from checky.board.model import subject
from checky.board.store import Board
from checky.config import SnapshotConfig
from checky.llm.gateway import FakeGateway
from checky.runner.manifest import Thinker, needs
from checky.runner.runner import Runner
from checky.thinkers.verdict_balance import VerdictBalance, headline, status, summary
from tests.thinkers.test_test_map import FixtureSnapshots, run


def verdict_settings(cfg, **settings):
    """The repo file overrides single keys of the verdict block, as ``ranking:`` in config/repos/<repo>.yaml."""
    ranking = dict(cfg.ranking)
    ranking["verdict"] = {**ranking.get("verdict", {}), **settings}
    return cfg.model_copy(update={"ranking": ranking})


@pytest.fixture()
def shop_config(shop_config):
    """The stub histories have a few changes per period, so the median needs one."""
    return verdict_settings(shop_config, min_changes=1)


def facts(**sides):
    """Per snapshot label: loc, modules, in_cycle, rules {rule_id: violations}, untested (count),
    duplicates [lines per finding]. A key left out is not written."""
    base = {"loc": 10000, "modules": 4, "in_cycle": 0, "rules": {"layers": 10}, "untested": 1, "duplicates": [20]}
    return {label: {**base, **sides.get(label, {})} for label in ("t0", "head")}


class Metrics(Thinker):
    id = "stub.metrics"
    level = 2
    consumes = needs("repo.snapshot")
    produces = ("metric.value",)

    def __init__(self, data):
        self.data = data

    def run(self, ctx):
        side = self.data[ctx.frame.label]

        def emit(metric, scope, value, who):
            ctx.emit(ctx.note("metric.value", f"{metric} at {ctx.frame.label}.", [who],
                              {"metric": metric, "scope": scope, "value": value}))

        if side.get("loc") is not None:
            emit("repo.loc", "repo", side["loc"], subject("repo", ctx.repo.name))
        if side.get("modules") is not None:
            emit("repo.modules", "repo", side["modules"], subject("repo", ctx.repo.name))
            for index in range(side["modules"]):
                emit("module.in_cycle", "module", int(index < side["in_cycle"]), subject("module", f"m{index}"))


class Rules(Thinker):
    id, type, level, frame = "stub.rules", "feeder", 0, "repo"
    produces = ("rule",)

    def __init__(self, data):
        self.data = data

    def run(self, ctx):
        for rule_id in sorted({r for side in self.data.values() for r in side.get("rules") or {}}):
            ctx.emit(ctx.note("rule", f"Rule {rule_id}.", [subject("rule", rule_id)],
                              {"rule_id": rule_id, "title": rule_id, "type": "forbidden_dependency"}))


class RuleChecks(Thinker):
    id = "detector.rules"
    level = 2
    consumes = needs("repo.snapshot")
    produces = ("rule.check",)

    def __init__(self, data):
        self.data = data

    def run(self, ctx):
        for rule_id, violations in sorted((self.data[ctx.frame.label].get("rules") or {}).items()):
            ctx.emit(ctx.note("rule.check", f"{rule_id} at {ctx.frame.label}.",
                              [subject("rule", rule_id), subject("repo", ctx.repo.name)],
                              {"rule_id": rule_id, "violations": violations, "module_pairs": 1,
                               "findings_written": 1}))


class Findings(Thinker):
    level = 2
    consumes = needs("repo.snapshot")
    produces = ("finding.candidate",)
    detector, field = "", ""

    def __init__(self, data):
        self.data = data

    def fingerprint(self, ctx):  # as every writer of findings: the cap is part of the input (docs/adr/0224)
        return ctx.repo.limit("max_candidates_per_detector", 40)

    def run(self, ctx):
        found = self.data[ctx.frame.label].get(self.field)
        for index, lines in enumerate([1] * found if isinstance(found, int) else found or []):
            ctx.emit(ctx.note("finding.candidate", f"Finding {index}.", [subject("repo", ctx.repo.name)],
                              {"detector": self.detector, "category": "testing", "title": f"Finding {index}",
                               "measures": {"lines": lines}}, finding_key=f"{self.detector}:{index}"))


class Untested(Findings):
    id, detector, field = "detector.untested", "untested_hotspot", "untested"


class Duplicates(Findings):
    id, detector, field = "detector.duplicates", "duplicates", "duplicates"


class Changes(Thinker):
    id, frame = "stub.changes", "repo"
    consumes = needs("repo.snapshot")
    produces = ("change",)

    def __init__(self, changes):
        self.changes = changes

    def run(self, ctx):
        for index, (date, files) in enumerate(self.changes):
            ctx.emit(ctx.note("change", f"Change {index}.", [subject("repo", ctx.repo.name)],
                              {"change_id": f"pr:{index}", "title": f"Change {index}", "merged_at": date,
                               "files": files}, valid_from=date))


class DriftItems(Thinker):
    id, level, frame = "stub.drift", 2, "pair"
    consumes = needs("repo.snapshot")
    produces = ("drift.item",)

    def __init__(self, items):
        self.items = items

    def run(self, ctx):
        for index, (type_, metric, magnitude, _verdict) in enumerate(self.items):
            ctx.emit(ctx.note("drift.item", f"Drift {index}.", [subject("repo", ctx.repo.name)],
                              {"type": type_, "title": f"Drift {index}", "from_commit": ctx.frame.commit_from,
                               "to_commit": ctx.frame.commit, "magnitude": magnitude,
                               "measures": {"metric": metric} if metric else {}}))


class DriftVerdicts(Thinker):
    id, level, frame = "stub.verdicts", 3, "pair"
    consumes = needs("drift.item")
    produces = ("drift.verdict",)

    def __init__(self, items):
        self.verdicts = {f"Drift {index}": item[3] for index, item in enumerate(items)}

    def run(self, ctx):
        for item in ctx.inputs("drift.item"):
            ctx.emit(ctx.note("drift.verdict", f"Verdict on {item.payload['title']}.", [subject("repo", "shop")],
                              {"drift_item": item.id, "verdict": self.verdicts[item.payload["title"]]}))


CHANGES = [("2024-06-01T10:00:00Z", 3), ("2024-09-01T10:00:00Z", 5), ("2025-06-01T10:00:00Z", 4),
           ("2026-01-01T10:00:00Z", 6)]


def thinkers(data, changes=CHANGES, drift=()):
    return [FixtureSnapshots(), Metrics(data), Rules(data), RuleChecks(data), Untested(data), Duplicates(data),
            Changes(changes), DriftItems(drift), DriftVerdicts(drift), VerdictBalance()]


def ledger(cfg, board, data, **kw):
    log = kw.pop("log", lambda _: None)
    runner = run(cfg, board, *thinkers(data, **kw), log=log)
    note, = board.notes("verdict.balance")
    return note, {row["id"]: row for row in note.payload["rows"]}, runner


def test_a_flat_count_on_doubled_lines_reads_better(shop_config, board):
    note, rows, runner = ledger(shop_config, board, facts(head={"loc": 20000}))
    pair = runner.frames[-1]
    assert note.frame == pair.key and note.subject == [subject("repo", "shop")]
    p = note.payload
    assert p["from"] == {"label": "t0", "commit": pair.commit_from, "date": pair.date_from[:10]}
    assert p["to"] == {"label": "head", "commit": pair.commit, "date": pair.date[:10]}
    assert p["cutoff"] == "2025-03-01" and p["same_band"] == 0.02
    assert p["loc"] == {"from": 10000, "to": 20000}
    assert [row["id"] for row in p["rows"]] == ["rule_violations", "untested_hotspots", "duplicated_lines",
                                                "modules_in_cycle", "files_per_change"]
    assert rows["rule_violations"] == {
        "id": "rule_violations", "label": "Rule violations", "basis": "per_kloc", "good": "lower",
        "from": {"count": 10, "value": 1, "at_least": False}, "to": {"count": 10, "value": 0.5, "at_least": False},
        "status": "better", "reason": "", "detector": "rule_violation", "verdicts": []}
    assert rows["untested_hotspots"]["status"] == rows["duplicated_lines"]["status"] == "better"
    assert rows["modules_in_cycle"]["status"] == "same"
    assert rows["files_per_change"]["from"]["value"] == 4 and rows["files_per_change"]["to"]["value"] == 5
    assert rows["files_per_change"]["status"] == "worse" and rows["files_per_change"]["detector"] is None
    assert p["counts"] == {"better": 3, "same": 1, "worse": 1, "not_comparable": 0, "not_measured": 0}
    assert p["verdict"] == "mixed" and p["worse_with_decision"] == 0
    assert note.summary == "Better on 3 counts, worse on 1, unchanged on 1 between t0 and head."
    sources = [board.get(r.dst) for r in board.outgoing(note.id, "derived_from")]
    assert sorted(s.kind for s in sources) == (["change"] * 4 + ["finding.candidate"] * 4 + ["metric.value"] * 4
                                               + ["rule.check"] * 2)


@pytest.mark.parametrize(("violations", "expected"), [(101, "same"), (102, "same"), (103, "worse"), (97, "better")])
def test_a_change_within_the_band_is_the_same(shop_config, board, violations, expected):
    _note, rows, _runner = ledger(shop_config, board, facts(t0={"rules": {"layers": 100}},
                                                            head={"rules": {"layers": violations}}))
    assert rows["rule_violations"]["status"] == expected


def test_the_band_comes_from_the_configuration(shop_config, board):
    cfg = verdict_settings(shop_config, same_band=0.05)
    note, rows, _runner = ledger(cfg, board, facts(t0={"rules": {"layers": 100}}, head={"rules": {"layers": 104}}))
    assert note.payload["same_band"] == 0.05 and rows["rule_violations"]["status"] == "same"


def test_zero_stays_the_same_and_from_zero_is_worse():
    assert status(0, 0, 0.02) == "same"
    assert status(0, 0.001, 0.02) == "worse"
    assert status(0.001, 0, 0.02) == "better"
    assert status(1, 1.02, 0.02) == "same" and status(1, 1.03, 0.02) == "worse"


def test_zero_rule_violations_at_both_ends(shop_config, board):
    _note, rows, _runner = ledger(shop_config, board, facts(t0={"rules": {"layers": 0}},
                                                            head={"rules": {"layers": 0}, "loc": 30000}))
    assert rows["rule_violations"]["status"] == "same"
    assert rows["rule_violations"]["to"] == {"count": 0, "value": 0, "at_least": False}


def test_capped_counts_are_lower_bounds_that_count_only_on_the_worse_side(shop_config, tmp_path):
    cfg = shop_config.model_copy(update={"limits": {**shop_config.limits, "max_candidates_per_detector": 3}})
    cases = [
        ({"untested": 3}, {"untested": 1}, "better"),  # the cut side is the worse one: the direction is certain
        ({"untested": 1}, {"untested": 3}, "worse"),
        ({"untested": 3}, {"untested": 3}, "not_comparable"),  # both cut
        ({"untested": 1}, {"untested": 3, "loc": 60000}, "not_comparable"),  # the cut side reads better
        ({"untested": 3}, {"untested": 3, "loc": 10100}, "not_comparable"),  # cut and within the band
    ]
    for index, (t0, head, expected) in enumerate(cases):
        board = Board(tmp_path / f"{index}.sqlite")
        try:
            _note, rows, _runner = ledger(cfg, board, facts(t0=t0, head=head))
            row = rows["untested_hotspots"]
            assert row["status"] == expected, (t0, head)
            assert row["from"]["at_least"] is (t0["untested"] == 3)
            assert row["to"]["at_least"] is (head["untested"] == 3)
            assert bool(row["reason"]) is (expected == "not_comparable")
        finally:
            board.close()


def test_a_missing_source_is_a_row_not_measured_with_a_reason(shop_config, board):
    lines = []
    data = facts(t0={"rules": None, "loc": None}, head={"rules": None})
    run(shop_config, board, FixtureSnapshots(), Metrics(data), Rules(data), RuleChecks(data), Untested(data),
        Changes(CHANGES[2:]), VerdictBalance(), log=lines.append)
    note, = board.notes("verdict.balance")
    rows = {row["id"]: row for row in note.payload["rows"]}
    assert rows["rule_violations"]["reason"] == "This repository states no rules."
    assert rows["untested_hotspots"]["reason"] == "The snapshot t0 has no count of lines of code."
    assert rows["duplicated_lines"]["reason"] == "The search for duplicates did not finish at t0 and head."
    assert rows["files_per_change"]["reason"] == "No change was merged before the cutoff, too few for a median."
    for row_id in ("rule_violations", "untested_hotspots", "duplicated_lines", "files_per_change"):
        row = rows[row_id]
        assert row["status"] == "not_measured"
        assert row["from"] == row["to"] == {"count": None, "value": None, "at_least": False}
        assert any(f"verdict.balance: t0..head: {row_id} not measured: {row['reason']}" in line for line in lines)
    assert rows["modules_in_cycle"]["status"] == "same"
    assert note.payload["loc"] == {"from": None, "to": 10000}
    assert note.payload["verdict"] == "unchanged"
    assert note.summary == "Unchanged on 1 count between t0 and head."


def test_a_rule_checked_at_one_snapshot_only_is_not_compared(shop_config, board):
    _note, rows, _runner = ledger(shop_config, board, facts(t0={"rules": {"layers": 4}},
                                                            head={"rules": {"layers": 4, "late": 50}}))
    assert rows["rule_violations"]["to"]["count"] == 4 and rows["rule_violations"]["status"] == "same"


def test_a_worse_row_carries_the_verdicts_of_its_drift_items(shop_config, board):
    drift = [("cycle_added", None, 0.2, "incidental"), ("metric_delta", "repo.cycle_count", 0.9, "goal_unknown"),
             ("metric_delta", "repo.loc", 1.0, "intended"), ("hotspot_emerging", None, 0.5, "intended"),
             *[("cycle_merged", None, 0.11 * n, "intended") for n in range(1, 6)]]
    note, rows, _runner = ledger(shop_config, board, facts(head={"in_cycle": 2, "untested": 1}), drift=drift)
    cycles = rows["modules_in_cycle"]
    assert cycles["status"] == "worse"
    assert cycles["from"] == {"count": 0, "value": 0, "at_least": False}
    assert cycles["to"] == {"count": 2, "value": 0.5, "at_least": False}
    assert [(v["title"], v["verdict"]) for v in cycles["verdicts"]] == [
        ("Drift 1", "goal_unknown"), ("Drift 8", "intended"), ("Drift 7", "intended"), ("Drift 6", "intended"),
        ("Drift 5", "intended")]  # the largest five; the item on repo.loc and the emerging hotspot do not belong
    for verdict in cycles["verdicts"]:
        assert board.get(verdict["note"]).payload["drift_item"] == verdict["drift_item"]
    assert rows["untested_hotspots"]["status"] == "same" and rows["untested_hotspots"]["verdicts"] == []
    assert note.payload["worse_with_decision"] == 1
    sources = {r.dst for r in board.outgoing(note.id, "derived_from")}
    assert {v["note"] for v in cycles["verdicts"]} <= sources


def test_a_worse_row_without_an_intended_verdict_has_no_decision(shop_config, board):
    drift = [("cycle_added", None, 0.2, "against_goal")]
    note, rows, _runner = ledger(shop_config, board, facts(head={"in_cycle": 1}), drift=drift)
    assert [v["verdict"] for v in rows["modules_in_cycle"]["verdicts"]] == ["against_goal"]
    assert note.payload["worse_with_decision"] == 0


def test_the_headline_is_a_count_of_rows():
    def counts(**kw):
        return {"better": 0, "same": 0, "worse": 0, "not_comparable": 0, "not_measured": 0, **kw}

    assert headline(counts(better=2, not_measured=3)) == "better"
    assert headline(counts(worse=1, same=4)) == "worse"
    assert headline(counts(better=1, worse=1)) == "mixed"
    assert headline(counts(same=1, not_comparable=4)) == "unchanged"
    assert headline(counts(not_comparable=2, not_measured=3)) == "not_measured"
    assert summary(counts(worse=1, same=2), "t0", "head") == "Worse on 1 count, unchanged on 2 between t0 and head."
    assert summary(counts(not_measured=5), "t0", "head") == "No measure could be compared between t0 and head."


@pytest.mark.parametrize(("head", "expected"), [
    ({"loc": 20000}, "mixed"),
    ({"loc": 5000, "untested": 1, "duplicates": [10]}, "worse"),
])
def test_each_headline_on_the_board(shop_config, board, head, expected):
    note, _rows, _runner = ledger(shop_config, board, facts(head=head),
                                  changes=[CHANGES[0], CHANGES[2]] if expected == "worse" else CHANGES)
    assert note.payload["verdict"] == expected


def test_better_and_unchanged_and_not_measured_on_the_board(shop_config, tmp_path):
    cases = [(facts(head={"loc": 20000}), [CHANGES[1], CHANGES[2]], "better"),
             (facts(), [CHANGES[0], CHANGES[0]], "unchanged")]
    for index, (data, changes, expected) in enumerate(cases):
        board = Board(tmp_path / f"{index}.sqlite")
        try:
            note, _rows, _runner = ledger(shop_config, board, data, changes=changes)
            assert note.payload["verdict"] == expected
        finally:
            board.close()
    board = Board(tmp_path / "empty.sqlite")
    try:
        data = facts(t0={"loc": None, "modules": 0, "rules": None}, head={"loc": None, "modules": 0, "rules": None})
        run(shop_config, board, FixtureSnapshots(), Metrics(data), VerdictBalance())
        note, = board.notes("verdict.balance")
        assert note.payload["verdict"] == "not_measured"
        assert note.payload["counts"]["not_measured"] == 5
        assert note.summary == "No measure could be compared between t0 and head."
    finally:
        board.close()


def test_only_the_key_pair_that_spans_the_cutoff_and_ends_at_the_newest_snapshot_writes(shop_config, board):
    cfg = shop_config.model_copy(update={
        "snapshots": [*shop_config.snapshots, SnapshotConfig(label="recent", before="2026-10-01")],
        "compare": [["t0", "head"], ["recent", "head"], ["t0", "recent"]],
    })
    lines = []
    runner = run(cfg, board, *thinkers(facts() | {"recent": facts()["t0"]}), log=lines.append)
    note, = board.notes("verdict.balance")
    assert note.frame == next(frame.key for frame in runner.frames if frame.label == "t0..head")
    assert any("verdict.balance: recent..head: not the pair" in line for line in lines)


def test_no_note_when_no_pair_spans_the_cutoff(shop_config, board):
    cfg = shop_config.model_copy(update={"cutoff": "2020-01-01"})
    run(cfg, board, *thinkers(facts()))
    assert board.notes("verdict.balance") == []


def test_reversed_order_gives_the_same_note(shop_config, board, tmp_path):
    drift = [("cycle_added", None, 0.2, "intended")]
    data = facts(head={"loc": 20000, "in_cycle": 1, "rules": {"layers": 30}})
    first = thinkers(data, drift=drift)
    run(shop_config, board, *first)
    replay = Board(tmp_path / "replay.sqlite")
    try:
        run(shop_config, replay, *reversed(thinkers(data, drift=drift)))
        for kind in ("rule.check", "finding.candidate", "drift.verdict", "verdict.balance"):
            assert [n.id for n in board.notes(kind)] == [n.id for n in replay.notes(kind)], kind
    finally:
        replay.close()


@pytest.mark.parametrize(("changes", "reason"), [
    (CHANGES, "Only 2 changes were merged before the cutoff, too few for a median."),  # both short: the earlier
    ([CHANGES[0], *CHANGES], "Only 2 changes were merged from the cutoff on, too few for a median."),
    ([CHANGES[0], *CHANGES[:3]], "Only 1 change was merged from the cutoff on, too few for a median."),
    (CHANGES[:2] * 2, "No change was merged from the cutoff on, too few for a median."),
])
def test_a_median_needs_enough_changes_in_each_period(shop_config, board, changes, reason):
    _note, rows, _runner = ledger(verdict_settings(shop_config, min_changes=3), board, facts(), changes=changes)
    row = rows["files_per_change"]
    assert row["status"] == "not_measured" and row["reason"] == reason
    assert row["from"] == row["to"] == {"count": None, "value": None, "at_least": False}


def test_enough_changes_in_each_period_give_a_median(shop_config, board):
    changes = [CHANGES[0], *CHANGES[:2], CHANGES[2], *CHANGES[2:]]
    _note, rows, _runner = ledger(verdict_settings(shop_config, min_changes=3), board, facts(), changes=changes)
    assert rows["files_per_change"]["status"] == "worse"  # 3, 3, 5 before against 4, 4, 6 after
    assert rows["files_per_change"]["from"]["count"] == 3 and rows["files_per_change"]["to"]["count"] == 4


def balance_runs(cfg, board, data):
    runner = Runner(cfg, board, thinkers=thinkers(data), gateway=FakeGateway(), log=lambda _: None)
    return [r for r in runner.run() if r["thinker"] == "verdict.balance"]


def test_a_second_run_does_nothing_and_a_changed_setting_or_cap_runs_again(shop_config, board):
    data = facts(head={"loc": 20000})
    first, = balance_runs(shop_config, board, data)
    assert first["status"] == "done" and first["notes"] == 1
    assert balance_runs(shop_config, board, data) == []
    for cfg in (verdict_settings(shop_config, same_band=0.05), verdict_settings(shop_config, min_changes=2),
                shop_config.model_copy(update={"limits": {**shop_config.limits, "max_candidates_per_detector": 7}})):
        again, = balance_runs(cfg, board, data)
        assert again["status"] == "done", cfg
        assert balance_runs(cfg, board, data) == []


def test_t0_on_the_cutoff_writes_no_note(shop_config, tmp_path):
    probe = Board(tmp_path / "probe.sqlite")
    try:
        t0 = next(f for f in run(shop_config, probe, *thinkers(facts())).frames if f.label == "t0")
    finally:
        probe.close()
    for index, cutoff in enumerate((t0.date[:10], t0.date)):  # the day of t0, and its exact time
        board = Board(tmp_path / f"{index}.sqlite")
        try:
            cfg = shop_config.model_copy(update={"cutoff": cutoff})
            run(cfg, board, *thinkers(facts()))
            assert board.notes("verdict.balance") == [], cutoff
        finally:
            board.close()
