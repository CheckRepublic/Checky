"""detector.review with hand-made review notes and module fan-in, and on the example board."""

from __future__ import annotations

from checky.board.model import subject
from checky.runner.manifest import Thinker, needs
from checky.thinkers.detector_review import DetectorReview
from tests.fixtures.build_fixture import JAVA
from tests.thinkers.test_test_map import FixtureSnapshots, run

ORDERS = f"{JAVA}/orders/service/OrderService.java"
EXPORT = f"{JAVA}/orders/service/OrderExport.java"
BILLING = f"{JAVA}/billing/service/InvoiceService.java"
FAN_IN = {"shared": 4, "orders": 3, "billing": 0, "inventory": 0, "notifications": 0}


def review(number, merged_at, module_added, thin=True, bot=False, approvals=1, self_merge=False, comments=0):
    files = {ORDERS if m == "orders" else BILLING if m == "billing" else f"{JAVA}/{m}/X.java": n
             for m, n in module_added.items()}
    if "orders" in module_added:
        files = {ORDERS: module_added["orders"] - 10, EXPORT: 10, **{p: n for p, n in files.items() if p != ORDERS}}
    return {"change_id": f"pr:{number}", "pr_number": number, "merged_at": merged_at, "bot": bot, "thin": thin,
            "approvals": approvals, "self_merge": self_merge, "review_comments": comments,
            "changed_lines": sum(module_added.values()), "module_added": module_added, "file_added": files}


ROWS = [
    review(1, "2026-01-10T00:00:00Z", {"orders": 400}, approvals=0, self_merge=True),
    review(2, "2026-03-10T00:00:00Z", {"orders": 300, "billing": 700}),
    review(3, "2026-05-10T00:00:00Z", {"orders": 100}, thin=False, approvals=2, comments=9),
    review(4, "2026-06-10T00:00:00Z", {"orders": 5000}, thin=False, bot=True),  # a bot: neither way
    review(5, "2024-12-10T00:00:00Z", {"orders": 900}),  # before t0 and more than a year before head
    review(6, "2026-06-10T00:00:00Z", {"inventory": 900}),  # thin, but nothing depends on inventory
]


class StubReviews(Thinker):
    id, frame = "stub.reviews", "repo"
    consumes = needs("repo.snapshot")
    produces = ("change.review",)
    rows = ROWS

    def run(self, ctx):
        source = ctx.inputs("repo.snapshot")
        for row in self.rows:
            ctx.emit(ctx.note("change.review", f"Review of {row['change_id']}.", [subject("pr", str(row["pr_number"]))],
                              row, valid_from=row["merged_at"]), sources=source)


class StubFanIn(Thinker):
    id = "stub.fan_in"
    level = 2
    consumes = needs("repo.snapshot")
    produces = ("metric.value",)

    def run(self, ctx):
        snap = ctx.one("repo.snapshot")
        for module, value in FAN_IN.items():
            ctx.emit(ctx.note("metric.value", f"Fan-in of {module}.", [subject("module", module)],
                              {"metric": "module.fan_in", "scope": "module", "value": value}), sources=[snap])


def snapshot(runner, label):
    return next(f.key for f in runner.frames if f.type == "snapshot" and f.label == label)


def test_thin_lines_in_a_module_with_reach(shop_config, board):
    lines: list[str] = []
    runner = run(shop_config, board, FixtureSnapshots(), StubReviews(), StubFanIn(), DetectorReview(), log=lines.append)
    head = snapshot(runner, "head")
    found = [n for n in board.notes("finding.candidate") if n.frame == head]
    assert [n.finding_key for n in found] == ["thin_review:orders"]
    note = found[0]
    p = note.payload
    # 400 + 300 thin lines in orders against 400 + 300 + 100 with a record; the bot and the old change are out
    assert p["measures"] == {**p["measures"], "thin_lines": 700, "added_lines": 800, "thin_share": 0.875,
                             "thin_pull_requests": 2, "without_approval": 1, "self_merged": 1, "review_comments": 0,
                             "fan_in": 3, "fan_in_rank": 2, "modules": 5, "reach_percentile": 0.75,
                             "window_from": "2025-10-05T10:00:00Z", "window_to": "2026-10-05T10:00:00Z"}
    assert p["category"] == "change_risk" and p["modules"] == ["orders"] and p["files"] == [ORDERS, EXPORT]
    assert p["title"] == "orders took 700 lines through 2 thinly reviewed pull requests"
    assert note.summary.startswith(p["title"] + " in the 365 days up to 2026-10-05. That is 88% of the 800 lines added")
    assert p["impact"] == ("700 lines that at most one person approved and that drew no inline review comment landed "
                           "in orders, which 3 of the 4 other modules depend on. A mistake in them can reach those 3 "
                           "modules, and the review record shows next to no discussion of them.")
    assert p["action"] == ("Read the largest of these pull requests after the fact, starting with #1 (400 lines added "
                           "to orders), or require a second approval for changes to orders.")
    assert "ranks 2 of 5 modules by fan-in" in note.summary and "1 was merged by the author" in note.summary
    assert [loc["path"] for loc in p["locations"]] == [ORDERS, EXPORT]
    assert p["locations"][0]["role"] == "took 680 of these lines"
    assert note.subject[0] == {"type": "module", "ref": "orders"}  # rank.score reads module reach and activity
    evidence = [(board.get(r.dst).kind, r.selector) for r in board.outgoing(note.id, "evidence")]
    assert sorted(evidence) == [("change.review", "pr:1"), ("change.review", "pr:2"), ("metric.value", "orders")]
    assert p["details"] == {"pull_requests": [1, 2]}
    # billing has 700 thin lines too, but is below the reach cut; inventory has no fan-in at all
    assert not any(n.finding_key == "thin_review:billing" for n in board.notes("finding.candidate"))


def test_each_snapshot_counts_its_own_window(shop_config, board):
    runner = run(shop_config, board, FixtureSnapshots(), StubReviews(), StubFanIn(), DetectorReview())
    t0 = snapshot(runner, "t0")
    early = [n for n in board.notes("finding.candidate") if n.frame == t0]
    assert [n.payload["measures"]["thin_lines"] for n in early] == [900]  # only #5 lies in the year before t0
    assert early[0].payload["measures"]["window_to"] == "2025-02-10T10:00:00Z"


def test_a_low_share_or_a_small_amount_does_not_fire(shop_config, board):
    class Discussed(StubReviews):
        rows = [review(1, "2026-01-10T00:00:00Z", {"orders": 600}),
                review(2, "2026-02-10T00:00:00Z", {"orders": 900}, thin=False, approvals=2, comments=20),
                review(3, "2026-03-10T00:00:00Z", {"shared": 50})]  # thin share 1.0, but only 50 lines

    lines: list[str] = []
    run(shop_config, board, FixtureSnapshots(), Discussed(), StubFanIn(), DetectorReview(), log=lines.append)
    assert board.notes("finding.candidate") == []
    assert any("head: 3 pull requests with a review record in the window, no findings" in line for line in lines)


def test_the_example_finds_the_orders_module(shop_board):
    board, runner = shop_board
    head = snapshot(runner, "head")
    found = [n for n in board.notes("finding.candidate") if n.payload["detector"] == "thin_review"]
    assert [(n.frame, n.finding_key) for n in found] == [(head, "thin_review:orders")]
    assert found[0].payload["details"]["pull_requests"] == [17, 16, 15, 14]
    ranked = next(n for n in board.notes("finding.ranked") if n.payload["finding"] == found[0].id)
    assert ranked.payload["basis"] == {"reach": "module.fan_in", "activity": "module.churn_12m"}
    assert ranked.payload["missing"] == []
    # the trace: finding -> review notes -> change and pull request
    review_note = next(board.get(r.dst) for r in board.outgoing(found[0].id, "evidence")
                       if board.get(r.dst).kind == "change.review")
    kinds = {board.get(r.dst).kind for r in board.outgoing(review_note.id, "derived_from")}
    assert {"change", "github.pull_request", "github.review"} <= kinds
    spans = [board.get(r.dst) for r in board.outgoing(found[0].id, "evidence") if board.get(r.dst).kind == "code.span"]
    assert sorted(span.payload["path"].rsplit("/", 1)[1] for span in spans) == ["OrderExport.java", "OrderService.java"]
