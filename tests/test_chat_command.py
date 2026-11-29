"""``checky chat``: a quick answer from the page and the export, without the board (docs/adr/0310)."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from checky.cli import app
from checky.commands.chat import PURPOSE, SYSTEM, export_facts, user_message
from checky.config import config_dir, load_yaml
from checky.llm.gateway import ModelResult, ModelUnavailable


def _write_export(results, repo="demo"):
    folder = results / repo
    (folder / "notes").mkdir(parents=True)
    snapshots = [{"label": "t0", "frame": "snap:old", "commit": "a" * 40, "date": "2025-01-01T00:00:00Z"},
                 {"label": "head", "frame": "snap:head", "commit": "b" * 40, "date": "2026-11-28T14:04:09Z"}]
    (folder / "manifest.json").write_text(json.dumps({"repo": repo, "snapshots": snapshots}))
    briefings = [
        {"payload": {"role": "cto", "compare": "prev", "headline": "Quiet day, no new rule breaks."}},
        {"payload": {"role": "cto", "compare": "t0", "headline": "Not this one."}},
        {"payload": {"role": "engineer", "compare": "prev", "headline": "Seven endpoints moved."}},
    ]
    (folder / "notes" / "briefing.today.json").write_text(json.dumps({"kind": "briefing.today", "notes": briefings}))
    modules = [{"type": "module", "ref": f"m{i}"} for i in range(6)]
    ranked = [
        {"frame": "snap:head", "subject": modules, "payload": {"rank": 2, "title": "exercise uses exam", "score": 0.85}},
        {"frame": "snap:head", "subject": modules[:1], "payload": {"rank": 1, "title": "Module cycle", "score": 0.9}},
        {"frame": "snap:old", "subject": [], "payload": {"rank": 1, "title": "Old finding", "score": 1.0}},
    ]
    (folder / "notes" / "finding.ranked.json").write_text(json.dumps({"kind": "finding.ranked", "notes": ranked}))


@pytest.fixture()
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("CHECKY_RESULTS_DIR", str(tmp_path / "results"))
    for key in ("CHECKY_LLM_MODE", "ANTHROPIC_API_KEY", "TYPESAFE_API_KEY"):
        monkeypatch.delenv(key, raising=False)

    def invoke(*args):
        return CliRunner().invoke(app, ["chat", *args])

    invoke.data = tmp_path / "data"
    invoke.results = tmp_path / "results"
    return invoke


def test_prints_the_reply_with_model_time_and_cost(run):
    result = run("demo", "What should we refactor first?", "--context", "Briefing\nModule cycle", "--persona", "cto",
                 "--json", "--llm", "fake")
    assert result.exit_code == 0, result.output
    out = json.loads(result.stdout)
    assert set(out) == {"reply", "model", "seconds", "cost_usd"}
    assert out["reply"] and out["model"] == "fake-claude" and out["cost_usd"] == 0.0


def test_needs_no_board_and_takes_no_lock(run):
    # Production while the board is rebuilt: no board file at all. The quick answer still comes.
    result = run("artemis", "Which module first?", "--context", "x", "--json", "--llm", "fake")
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["reply"]
    assert not run.data.exists()


def test_reads_the_headline_and_the_top_findings_of_the_head_from_the_export(run):
    _write_export(run.results)
    facts = export_facts("demo", "cto", run.results)
    assert facts[0] == "Last analysed commit: bbbbbbbbbbbb of 2026-11-28"
    assert facts[1] == "Briefing of the day, against the day before: Quiet day, no new rule breaks."
    assert facts[2].splitlines() == [
        "Top findings, the first ones to fix:",
        "1. Module cycle (score 0.90; modules m0)",
        "2. exercise uses exam (score 0.85; modules m0, m1, m2 and 3 more)",
    ]
    assert "Seven endpoints" in export_facts("demo", "engineer", run.results)[1]


def test_a_missing_or_broken_export_gives_no_facts_and_no_error(run, tmp_path):
    assert export_facts("nothing-here", "cto", run.results) == []
    assert export_facts("../etc", "cto", run.results) == []
    _write_export(run.results, "broken")
    (run.results / "broken" / "notes" / "finding.ranked.json").write_text("{not json")
    facts = export_facts("broken", "cto", run.results)
    assert len(facts) == 2 and not any("Top findings" in f for f in facts)


def test_asks_the_gateway_once_under_its_own_purpose_with_page_history_and_facts(run, monkeypatch):
    _write_export(run.results)
    calls = []

    class Gateway:
        def claude(self, **kw):
            calls.append(kw)
            return ModelResult({"reply": "Start with the module cycle — it ranks first."}, model="claude-haiku-5-5",
                               input_tokens=900, output_tokens=60, cost_usd=0.00012)

    monkeypatch.setattr("checky.commands.chat.build_gateway", lambda _mode: Gateway())
    result = run("demo", "What first?", "--context", "The page\x07 text", "--history", "You: hi\nChecky: hello",
                 "--persona", "engineer", "--json")
    out = json.loads(result.stdout)
    assert result.exit_code == 0 and out["reply"] == "Start with the module cycle, it ranks first."
    assert [c["purpose"] for c in calls] == [PURPOSE] and calls[0]["system"] == SYSTEM and calls[0]["effort"] == "low"
    user = calls[0]["user"]
    assert "The page  text" in user and "You: hi\nChecky: hello" in user and "Question: What first?" in user
    assert "1. Module cycle" in user and "What changed in the code I work in?" in user


def test_a_failed_call_keeps_what_was_paid_and_exits_1(run, monkeypatch):
    class Gateway:
        def claude(self, **_kw):
            raise ModelUnavailable("budget reached", ModelResult({}, model="claude-haiku-5-5", cost_usd=0.002))

    monkeypatch.setattr("checky.commands.chat.build_gateway", lambda _mode: Gateway())
    result = run("demo", "What first?", "--json")
    out = json.loads(result.stdout)
    assert result.exit_code == 1 and out["reply"] is None and out["cost_usd"] == 0.002 and "budget" in out["error"]


def test_without_a_model_it_prints_an_error_and_exits_1(run):
    result = run("demo", "What first?", "--json", "--llm", "off")
    assert result.exit_code == 1 and "switched off" in json.loads(result.stdout)["error"]


@pytest.mark.parametrize("args", [["   "], ["q" * 501], ["ok", "--persona", "boss"]])
def test_refuses_what_the_dashboard_never_sends(run, args):
    assert run("demo", *args, "--json", "--llm", "fake").exit_code == 2


def test_long_context_and_history_are_cut_not_refused(run, monkeypatch):
    calls = []

    class Gateway:
        def claude(self, **kw):
            calls.append(kw)
            return ModelResult({"reply": "Fine."}, model="claude-haiku-5-5")

    monkeypatch.setattr("checky.commands.chat.build_gateway", lambda _mode: Gateway())
    result = run("demo", "q", "--context=" + "c" * 5000, "--history=" + "a" * 1000 + "h" * 2000, "--json")
    assert result.exit_code == 0
    assert "c" * 4000 in calls[0]["user"] and "c" * 4001 not in calls[0]["user"]
    assert "h" * 2000 in calls[0]["user"] and "a" not in calls[0]["user"].split("The chat so far:\n")[1].split("\n")[0]


def test_the_prompt_keeps_the_rules_of_the_product_owner():
    assert "1 to 4 short sentences" in SYSTEM and "Never invent numbers" in SYSTEM
    assert "language of the question" in SYSTEM and "no em dashes" in SYSTEM
    text = user_message("Artemis", "Was zuerst?", "", "", [], None)
    assert "(none available)" in text and "(no page text)" in text and text.endswith("Question: Was zuerst?")


def test_both_model_files_name_opus_at_low_effort():
    deploy = load_yaml(config_dir().parent / "deploy" / "models.yaml")
    for models in (load_yaml(config_dir() / "models.yaml"), deploy):
        assert models["claude_models"][PURPOSE] == "claude-opus-5-5"
        assert models["claude_efforts"][PURPOSE] == "low"
