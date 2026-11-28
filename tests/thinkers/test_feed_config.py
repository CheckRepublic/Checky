"""feed.config on the example repository: module map, rules, personas and saved questions."""

from __future__ import annotations

from checky.board.model import ALWAYS
from checky.config import RepoConfig
from fixtures.build_fixture import fixture_config_dict
from tests.conftest import run_pipeline


def config(shop, **changes) -> RepoConfig:
    return RepoConfig.model_validate({**fixture_config_dict(shop["repo"], shop["cache"]), **changes})


def test_module_map_rules_personas_and_questions(shop, tmp_path):
    cfg = config(shop, questions=[
        {"text": "Which modules depend on each other in a cycle?", "persona": "architect", "saved": True},
        {"text": "A question nobody saved", "persona": "cto"},
    ])
    board, runner = run_pipeline(cfg, tmp_path / "board.sqlite", only={"feed.config"})
    assert [(r["thinker"], r["status"], r["rejected"]) for r in runner.report] == [("feed.config", "done", 0)]

    (module_map,) = board.notes("module.map")
    assert module_map.subject == [{"type": "repo", "ref": "shop"}] and module_map.valid_from == ALWAYS
    assert [p["pattern"] for p in module_map.payload["patterns"]] == [
        "server/src/main/java/com/example/shop/{module}/**", "client/app/{module}/**"]
    assert module_map.payload["patterns"][1]["name"] == "client-{module}"
    assert len(module_map.payload["source_roots"]) == 3
    assert module_map.payload["test_patterns"] == ["**/*.spec.ts", "server/src/test/**"]
    assert module_map.payload["typescript"] == {"tsconfig": "tsconfig.json"}

    rules = {n.payload["rule_id"]: n for n in board.notes("rule")}
    assert set(rules) == {"module-api-access", "notifications-not-billing"}
    access = rules["module-api-access"]
    assert access.subject == [{"type": "rule", "ref": "module-api-access"}]
    assert access.payload["type"] == "allowed_access"
    assert access.payload["params"]["allowed_subpackages"] == ["api", "domain", "dto"]
    assert rules["notifications-not-billing"].payload["params"] == {"from": "notifications", "to": "billing"}

    # the example configuration names no personas, so the shared ones of config/personas.yaml are used
    assert sorted(n.payload["persona_id"] for n in board.notes("persona")) == ["architect", "cto", "developer", "newcomer"]

    (question,) = board.notes("question")
    assert question.payload["text"] == "Which modules depend on each other in a cycle?"
    assert question.payload["saved"] is True and question.payload["persona"] == "architect"
    assert question.payload["scope"] == "repo:shop"
    assert {"type": "persona", "ref": "architect"} in question.subject
    assert all(n.level == 0 and n.frame == "repo" for kind in ("module.map", "rule", "persona", "question")
               for n in board.notes(kind))
    board.close()


def test_runs_again_only_when_the_configuration_changes(shop, tmp_path):
    board_file = tmp_path / "board.sqlite"
    board, runner = run_pipeline(config(shop), board_file, only={"feed.config"})
    assert len(runner.report) == 1
    board.close()
    board, runner = run_pipeline(config(shop), board_file, only={"feed.config"})
    assert runner.report == []
    board.close()
    changed = config(shop, rules=[{"rule_id": "only-one", "title": "billing must not depend on orders",
                                   "type": "forbidden_dependency", "params": {"from": "billing", "to": "orders"}}])
    board, runner = run_pipeline(changed, board_file, only={"feed.config"})
    assert len(runner.report) == 1
    assert [n.payload["rule_id"] for n in board.notes("rule")] == ["only-one"]  # the view shows the last run only
    board.close()
