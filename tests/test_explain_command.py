"""``checky explain``: one line about a box, from the box text alone. No board, no lock (docs/adr/0305)."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from checky.cli import app
from checky.commands.explain import NOTICE_SYSTEM, PURPOSE, SYSTEM, clean_line, user_message
from checky.config import config_dir, load_yaml
from checky.llm.gateway import ModelResult, ModelUnavailable


@pytest.fixture()
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))  # never read a real key file
    monkeypatch.setenv("CHECKY_DATA", str(tmp_path / "data"))
    for key in ("CHECKY_LLM_MODE", "ANTHROPIC_API_KEY", "TYPESAFE_API_KEY"):
        monkeypatch.delenv(key, raising=False)

    def invoke(*args):
        return CliRunner().invoke(app, ["explain", *args])

    invoke.data = tmp_path / "data"
    return invoke


def test_prints_the_line_with_model_time_and_cost(run):
    result = run("sample", "--title", "Merged changes", "--text", "6\nusual 5 a day", "--page", "briefing",
                 "--persona", "cto", "--json", "--llm", "fake")
    assert result.exit_code == 0, result.output
    out = json.loads(result.stdout)
    assert set(out) == {"line", "model", "seconds", "cost_usd"}
    assert out["line"] and "Merged changes" in out["line"] and out["model"] == "fake-claude" and out["cost_usd"] == 0.0


def test_needs_no_board_and_takes_no_lock(run):
    result = run("artemis", "--title", "Bug reports", "--text", "4 issues", "--json", "--llm", "fake")
    assert result.exit_code == 0, result.output
    # not even the data folder: a box line never waits for the analysis (docs/adr/0290)
    assert not run.data.exists()


def test_a_text_that_starts_with_a_dash_is_a_value(run):
    result = run("sample", "--title", "Change", "--text=-12% since Friday", "--json", "--llm", "fake")
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)["line"]


@pytest.mark.parametrize("args", [
    ["--title", "X", "--persona", "boss"],
    ["--title", "X", "--text", "a" * 2001],
    ["--title", "   "],
    ["--title", "t" * 201],
    ["--title", "X", "--notable", "n" * 601],
])
def test_refuses_what_the_dashboard_never_sends(run, args):
    assert run("sample", *args, "--json", "--llm", "fake").exit_code == 2


def test_without_a_model_it_prints_an_error_and_exits_1(run):
    result = run("sample", "--title", "Merged changes", "--json", "--llm", "off")
    assert result.exit_code == 1
    out = json.loads(result.stdout)
    assert out["line"] is None and "switched off" in out["error"]


def test_asks_the_gateway_once_under_its_own_purpose(run, monkeypatch):
    calls = []

    class Gateway:
        def claude(self, **kw):
            calls.append(kw)
            return ModelResult({"line": "A normal day \u2014 nothing here needs you."}, model="claude-haiku-5-5",
                               input_tokens=700, output_tokens=40, cost_usd=0.00011)

    monkeypatch.setattr("checky.commands.explain.build_gateway", lambda _mode: Gateway())
    result = run("sample", "--title", "Merged changes", "--text", "6", "--persona", "engineer", "--json")
    out = json.loads(result.stdout)
    assert out["line"] == "A normal day, nothing here needs you." and out["cost_usd"] == 0.00011
    assert [c["purpose"] for c in calls] == [PURPOSE] and calls[0]["system"] == SYSTEM
    assert "Box title: Merged changes" in calls[0]["user"] and "What changed in my area?" in calls[0]["user"]


def test_a_failed_call_keeps_what_was_paid(run, monkeypatch):
    class Gateway:
        def claude(self, **_kw):
            raise ModelUnavailable("anthropic could not be reached", ModelResult({}, model="claude-haiku-5-5", cost_usd=0.002))

    monkeypatch.setattr("checky.commands.explain.build_gateway", lambda _mode: Gateway())
    result = run("sample", "--title", "Merged changes", "--json")
    out = json.loads(result.stdout)
    assert result.exit_code == 1 and out["line"] is None and out["cost_usd"] == 0.002 and out["model"] == "claude-haiku-5-5"


def test_clean_line_says_it_in_the_house_style():
    assert clean_line(' "A quiet day \u2014 nothing new from 2024\u20132025 \u2014." ') == "A quiet day, nothing new from 2024 to 2025."
    long = clean_line("word " * 100)
    assert len(long) <= 300 and long.endswith("…")


def test_the_role_goes_in_by_its_question_not_its_name():
    text = user_message("Artemis", "Bug reports", "4 issues", "briefing", {"persona_id": "cto", "title": "CTO",
                                                                         "implicit_question": "Did we break anything?"})
    assert "The reader cares about: Did we break anything?" in text and "CTO" not in text


def test_the_notice_asks_what_stands_out_with_the_row(run, monkeypatch):
    calls = []

    class Gateway:
        def claude(self, **kw):
            calls.append(kw)
            return ModelResult({"line": "client-programming carries 15 findings, the most of any module."},
                               model="claude-opus-5-5", input_tokens=1100, output_tokens=64, cost_usd=0.0058)

    monkeypatch.setattr("checky.commands.explain.build_gateway", lambda _mode: Gateway())
    notable = "Row: Module: client-programming · Findings: 15\nWhy it stands out: the highest Findings of 64 rows, 15."
    result = run("artemis", "--title", "Module map", "--text", "68 modules", f"--notable={notable}", "--json")
    out = json.loads(result.stdout)
    assert result.exit_code == 0 and out["line"].startswith("client-programming carries 15 findings")
    assert calls[0]["system"] == NOTICE_SYSTEM and calls[0]["purpose"] == PURPOSE
    assert calls[0]["user"].endswith("The row that stands out:\n" + notable)
    # without a row it stays the box line
    run("artemis", "--title", "Module map", "--text", "68 modules", "--json")
    assert calls[1]["system"] == SYSTEM and "stands out" not in calls[1]["user"]


def test_the_notice_works_without_a_key_in_fake_mode(run):
    result = run("sample", "--title", "Module map", "--notable=Row: exam\nWhy it stands out: only 2 of 14 rows.",
                 "--json", "--llm", "fake")
    assert result.exit_code == 0, result.output
    assert "stands out" in json.loads(result.stdout)["line"]


def test_both_model_files_name_opus_at_low_effort():
    deploy = load_yaml(config_dir().parent / "deploy" / "models.yaml")
    for models in (load_yaml(config_dir() / "models.yaml"), deploy):
        assert models["claude_models"][PURPOSE] == "claude-opus-5-5"
        assert models["claude_efforts"][PURPOSE] == "low"
