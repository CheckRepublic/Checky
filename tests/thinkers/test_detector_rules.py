"""detector.rules on the example repository: the two planted violations, the exceptions and the decision behind a rule."""

from __future__ import annotations

import pytest

from checky.board.model import subject
from checky.board.store import Board
from checky.config import RepoConfig
from checky.gitrepo import GitRepo
from checky.thinkers.detector_rules import DetectorRules, access_violations, forbidden_edges, ignored_paths
from checky.thinkers.feed_config import FeedConfig
from checky.thinkers.feed_docs import FeedDocs
from checky.thinkers.feed_git import FeedGit
from checky.thinkers.parse_treesitter import ParseTreesitter
from checky.thinkers.resolve_imports import ResolveImports
from fixtures.build_fixture import JAVA, fixture_config_dict
from tests.conftest import run_pipeline

from .model_stubs import Decisions, adr

ACCESS = "rule_violation:module-api-access"
FORBIDDEN = "rule_violation:notifications-not-billing|notifications|billing"
INVOICE = f"{JAVA}/billing/service/InvoiceService.java"


def thinkers(*more):
    return [FeedGit(), FeedConfig(), ParseTreesitter(), ResolveImports(), DetectorRules(), *more]


def run(cfg, path, *more, log=None):
    lines: list[str] = []
    board, runner = run_pipeline(cfg, path, thinkers=thinkers(*more), log=lines.append)
    assert [r for r in runner.report if r["status"] != "done" or r["rejected"]] == []
    if log is not None:
        log.extend(lines)
    return board, runner


def findings(board: Board, runner, label: str) -> dict[str, object]:
    frame = next(f.key for f in runner.frames if f.label == label)
    return {n.finding_key: n for n in board.notes("finding.candidate", frames=[frame])}


@pytest.fixture(scope="module")
def shop_rules(shop, tmp_path_factory):
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    return run(cfg, tmp_path_factory.mktemp("rules") / "board.sqlite", FeedDocs())


def test_the_planted_violations_are_found_at_head_and_not_before(shop, shop_rules):
    board, runner = shop_rules
    assert findings(board, runner, "t0") == {}
    head = findings(board, runner, "head")
    assert set(head) == {f"{ACCESS}|billing|orders", f"{ACCESS}|orders|billing", FORBIDDEN}

    # billing imports orders.domain.Order (allowed) and orders.service.OrderService (not allowed)
    finding = head[f"{ACCESS}|billing|orders"]
    p = finding.payload
    assert (p["detector"], p["category"]) == ("rule_violation", "architecture")
    assert p["title"] == "billing uses orders outside its api: 1 import in 1 file"
    assert p["measures"] == {"edges": 1, "files": 1, "target_files": 1, "heuristic_edges": 0, "heuristic_share": 0.0,
                             "file_edges": 1, "heuristic_file_edges": 0}
    assert p["locations"] == [{"path": INVOICE, "start": 4, "end": 4, "role": "import of OrderService.java"}]
    assert GitRepo(shop["repo"]).read_text("main", INVOICE).splitlines()[3] == "import com.example.shop.orders.service.OrderService;"
    assert p["graph_selectors"] == ["billing->orders"] and p["modules"] == ["billing", "orders"] and p["files"] == [INVOICE]
    assert p["details"]["targets"] == [{"path": f"{JAVA}/orders/service/OrderService.java", "edges": 1}]
    # the source module first: rank.score reads reach and activity from the type of the first subject
    assert finding.subject == [subject("module", "billing"), subject("module", "orders"), subject("rule", "module-api-access")]
    assert finding.summary == ("At head billing uses orders outside the packages api, domain and dto with 1 import in "
                               "1 file, against the rule module-api-access; the check works on imports (checked on "
                               "imports, not on bytecode).")
    assert finding.level == 2

    # orders used billing.api from the start. Since step 10 of the pricing it also uses billing.service
    assert head[f"{ACCESS}|orders|billing"].payload["locations"][0]["role"] == "import of InvoiceService.java"

    # notifications imports billing.api: fine for the access rule, forbidden by the second rule
    forbidden = head[FORBIDDEN]
    assert forbidden.payload["title"] == "notifications depends on billing, which the rule forbids"
    assert forbidden.summary == ("At head notifications depends on billing with 1 import in 1 file, which the rule "
                                 "notifications-not-billing forbids; the check works on imports.")
    assert forbidden.payload["locations"][0]["role"] == "import of BillingApi.java"


def test_a_finding_points_to_its_rule_its_decision_and_the_graph(shop_rules):
    board, runner = shop_rules
    head = findings(board, runner, "head")
    finding = head[f"{ACCESS}|billing|orders"]
    violated = {board.get(r.dst).kind: board.get(r.dst) for r in board.outgoing(finding.id, "violates")}
    # the rule states the documented decision as its source, so the finding violates both
    assert violated["rule"].payload["rule_id"] == "module-api-access"
    assert violated["adr"].payload["origin"] == "documented" and finding.payload["details"]["decision"] == violated["adr"].payload["adr_id"]
    (evidence,) = board.outgoing(finding.id, "evidence")
    graph = board.get(evidence.dst)
    assert (graph.kind, graph.frame, evidence.selector) == ("code.dependency_graph", finding.frame, "billing->orders")
    assert {board.get(r.dst).kind for r in board.outgoing(finding.id, "derived_from")} == {"code.dependency_graph", "rule", "adr"}
    # the second rule names no decision
    assert [board.get(r.dst).kind for r in board.outgoing(head[FORBIDDEN].id, "violates")] == ["rule"]


def config(shop, change) -> RepoConfig:
    data = fixture_config_dict(shop["repo"], shop["cache"])
    change(data)
    return RepoConfig.model_validate(data)


def test_exempt_modules_the_ignore_list_and_the_cap(shop, tmp_path):
    # without the exemption every use of shared.util.Strings is outside the api of shared
    cfg = config(shop, lambda d: d["rules"][0]["params"].update(exempt_modules=[]))
    board, runner = run(cfg, tmp_path / "a.sqlite")
    head = findings(board, runner, "head")
    to_shared = {key for key in head if key.endswith("|shared")}
    assert to_shared == {f"{ACCESS}|{m}|shared" for m in ("billing", "inventory", "notifications", "orders")}
    assert f"{ACCESS}|inventory|shared" in findings(board, runner, "t0")
    board.close()

    # a class on the ignore list of its module may be used from outside
    cfg = config(shop, lambda d: d["rules"][0]["params"].update(
        ignored={"orders": ["com.example.shop.orders.service.OrderService"]}))
    board, runner = run(cfg, tmp_path / "b.sqlite")
    assert set(findings(board, runner, "head")) == {f"{ACCESS}|orders|billing", FORBIDDEN}
    board.close()

    # the cap keeps the pairs with the most imports per rule and the log names the total
    def capped(data):
        data["rules"][0]["params"]["exempt_modules"] = []
        data["limits"]["max_candidates_per_detector"] = 1

    log: list[str] = []
    board, runner = run(config(shop, capped), tmp_path / "c.sqlite", log=log)
    assert set(findings(board, runner, "t0")) == {f"{ACCESS}|inventory|shared"}  # two imports, the others have one
    assert "  detector.rules: rule module-api-access at t0: 4 module pairs with 5 imports, the 1 largest are written" in log
    # the true numbers stand next to the capped findings, one note per rule and snapshot
    checks = checks_at(board, runner, "t0")
    assert (checks["module-api-access"].payload["violations"], checks["module-api-access"].payload["module_pairs"],
            checks["module-api-access"].payload["findings_written"]) == (5, 4, 1)
    assert checks["module-api-access"].summary == ("At t0 5 imports in 4 module pairs break the rule module-api-access; "
                                                   "the 1 largest pairs are findings.")
    board.close()


DRAFT = adr("derived-1a2b3c4d", "Notifications stay apart from billing", "2026-01-01",
            "The changes suggest that the team decided to keep notifications apart from billing.",
            origin="derived", status="proposed")


def test_a_derived_decision_never_causes_a_violation(shop, tmp_path):
    cfg = config(shop, lambda d: d["rules"][1].update(adr="derived-1a2b3c4d"))
    log: list[str] = []
    board, runner = run(cfg, tmp_path / "draft.sqlite", Decisions(DRAFT), log=log)
    assert set(findings(board, runner, "head")) == {f"{ACCESS}|billing|orders", f"{ACCESS}|orders|billing"}
    assert ("  detector.rules: rule notifications-not-billing is not checked: no documented or confirmed decision "
            "stands behind it") in log
    board.close()

    # the same decision, confirmed by a human, is binding
    board, runner = run(cfg, tmp_path / "confirmed.sqlite", Decisions({**DRAFT, "origin": "confirmed", "adr_status": "accepted"}))
    finding = findings(board, runner, "head")[FORBIDDEN]
    assert {board.get(r.dst).kind for r in board.outgoing(finding.id, "violates")} == {"rule", "adr"}
    board.close()

    # a rule that names a decision which is not on the board is not checked either
    board, runner = run(cfg, tmp_path / "missing.sqlite")
    assert FORBIDDEN not in findings(board, runner, "head")
    board.close()


GRAPH = {
    "files": ["src/a/service/A.java", "src/a/api/AApi.java", "src/b/service/B.java", "src/b/api/BApi.java", "src/b/B0.java",
              "src/b/service/Inner.java", "lib/c/C.java", "src/a/service/A2.java"],
    "file_module": [0, 0, 1, 1, 1, 1, 2, 0],
    "modules": ["a", "b", "c"],
    "edges": [[0, 2, 5, 0], [0, 3, 6, 0], [0, 4, 7, 1], [7, 5, 3, 0], [0, 1, 8, 0], [0, 6, 9, 0], [6, 2, 4, 0], [2, 0, 2, 0]],
}
PARAMS = {"modules_under": "src", "allowed_subpackages": ["api"], "exempt_modules": [], "ignored": {}}


def checks_at(board: Board, runner, label: str) -> dict[str, object]:
    frame = next(f.key for f in runner.frames if f.label == label)
    return {n.payload["rule_id"]: n for n in board.notes("rule.check", frames=[frame])}


def test_a_rule_check_states_the_true_numbers_also_without_violations(shop_rules):
    board, runner = shop_rules
    t0, head = checks_at(board, runner, "t0"), checks_at(board, runner, "head")
    assert set(t0) == set(head) == {"module-api-access", "notifications-not-billing"}
    assert t0["module-api-access"].payload["violations"] == 0
    assert t0["module-api-access"].summary == "At t0 no import breaks the rule module-api-access."
    assert (head["module-api-access"].payload["violations"], head["module-api-access"].payload["module_pairs"]) == (2, 2)
    assert head["notifications-not-billing"].subject == [subject("rule", "notifications-not-billing"), subject("repo", "shop")]


def test_a_rejected_decision_causes_no_violation(shop, tmp_path):
    rejected = adr("0009", "Notifications stay apart from billing", "2024-01-01", "Notifications must not use billing.",
                   status="rejected")
    cfg = config(shop, lambda d: d["rules"][1].update(adr="0009"))
    board, runner = run(cfg, tmp_path / "rejected.sqlite", Decisions(rejected))
    assert FORBIDDEN not in findings(board, runner, "head")
    assert "notifications-not-billing" not in checks_at(board, runner, "head")
    board.close()
    board, runner = run(cfg, tmp_path / "accepted.sqlite", Decisions({**rejected, "adr_status": "accepted"}))
    assert FORBIDDEN in findings(board, runner, "head")
    board.close()


def test_access_check_on_a_hand_built_graph():
    found = access_violations(GRAPH, PARAMS)
    # a -> b: the service, the file directly in the module (heuristic edge) and the second service.
    # Not counted: b.api, the edge inside a, the edge to c and the edge from c (both outside modules_under).
    assert sorted(found[("a", "b")]) == [(0, "src/a/service/A.java", 5, "src/b/service/B.java"),
                                         (0, "src/a/service/A2.java", 3, "src/b/service/Inner.java"),
                                         (1, "src/a/service/A.java", 7, "src/b/B0.java")]
    assert sorted(found) == [("a", "b"), ("b", "a")]
    assert access_violations(GRAPH, {**PARAMS, "exempt_modules": ["b"]}).keys() == {("b", "a")}
    # class names end like the paths: b.service.B is src/b/service/B.java, and a nested class lives in its outer file
    ignored = access_violations(GRAPH, {**PARAMS, "ignored": {"b": ["b.service.B", "b.service.Inner.Deep"]}})
    assert [e[3] for e in ignored[("a", "b")]] == ["src/b/B0.java"]
    assert ignored_paths(["x.y.Outer.Inner"]) == ("x/y/Outer.java", "x/y/Outer/Inner.java")
    assert forbidden_edges(GRAPH, {"from": "c", "to": "b"}) == {("c", "b"): [(0, "lib/c/C.java", 4, "src/b/service/B.java")]}
    assert forbidden_edges(GRAPH, {"from": "b", "to": "c"}) == {} and forbidden_edges(GRAPH, {"from": "x", "to": "b"}) == {}


def test_two_runs_give_the_same_findings(shop, shop_rules, tmp_path):
    board, _ = shop_rules
    cfg = RepoConfig.model_validate(fixture_config_dict(shop["repo"], shop["cache"]))
    again, _ = run_pipeline(cfg, tmp_path / "again.sqlite", thinkers=list(reversed(thinkers(FeedDocs()))))
    assert [n.id for n in again.notes("finding.candidate")] == [n.id for n in board.notes("finding.candidate")]
    again.close()


def test_the_ranking_reads_modules_and_the_violating_imports_only(shop_board):
    board, _ = shop_board
    ranked = [n for n in board.notes("finding.ranked") if n.payload["detector"] == "rule_violation"]
    assert ranked
    for note in ranked:
        finding = board.get(note.payload["finding"])
        m = finding.payload["measures"]
        assert note.payload["basis"] == {"reach": "module.fan_in", "activity": "module.churn_12m"}
        assert note.payload["factors"]["confidence"] == round(1 - m["heuristic_file_edges"] / m["file_edges"], 4)
