"""The live model gateway without network: the SDK and the HTTP client talk to mock transports."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime, timedelta

import anthropic
import httpx
import httpx2
import pytest
from typer.testing import CliRunner

from checky.board.store import Board
from checky.commands.usage import usage_report
from checky.llm.gateway import (
    BudgetExceeded,
    FakeGateway,
    ModelRefused,
    ModelUnavailable,
    build_gateway,
    check_answers,
)
from checky.llm.live import LiveGateway, LiveSettings
from checky.llm.schema import validate
from checky.llm.usage import Price, UsageLog, budgets_per_day, load_prices, price_for, read_entries
from checky.runner.manifest import JEV_PARALLEL, BoundModels, Thinker
from checky.runner.runner import Runner

CLAUDE_KEY = "sk-ant-test-0123456789"
JEV_KEY = "ts-test-9876543210"
SCHEMA = {
    "type": "object",
    "properties": {"verdict": {"type": "string", "enum": ["confirmed", "disputed"]},
                   "confidence": {"type": "number", "minimum": 0, "maximum": 1}},
    "required": ["verdict", "confidence"],
}
QUESTIONS = {
    "plausible": {"type": "noul", "instructions": "Is this finding plausible?"},
    "area": {"type": "choice", "instructions": "Which area?", "criteria": {"structure": "", "change": ""}},
    "severity": {"type": "score", "instructions": "How severe?", "criteria": ["low", "medium", "high"]},
}
ANSWERS = {
    "plausible": {"type": "noul", "noul": 0.91},
    "area": {"type": "choice", "choice": "structure", "confidence": 0.8, "probabilities": {"structure": 0.9, "change": 0.1}},
    "severity": {"type": "score", "score": 1.4, "confidence": 0.6, "legend": {}, "probabilities": {}},
}


def fail_fake():
    raise AssertionError("the live gateway must not use the fake answer")


def message(text: str, stop_reason: str = "end_turn", input_tokens: int = 120, output_tokens: int = 30,
            **usage: int) -> httpx2.Response:
    return httpx2.Response(200, json={
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": text}], "stop_reason": stop_reason, "stop_sequence": None,
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens, **usage}})


def claude_error(status: int, text: str) -> httpx2.Response:
    return httpx2.Response(status, json={"type": "error", "error": {"type": "invalid_request_error", "message": text}})


class Server:
    """Answers with the queued responses and records every request."""

    def __init__(self, response_type, *responses):
        self.response_type, self.responses, self.requests = response_type, list(responses), []

    def __call__(self, request):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def body(self, index: int = 0) -> dict:
        return json.loads(self.requests[index].content)


def make(tmp_path, claude=(), jev=(), **overrides):
    settings = LiveSettings(anthropic_key=CLAUDE_KEY, typesafe_key=JEV_KEY, usage_log=tmp_path / "usage.jsonl",
                            budgets_usd={"anthropic": 50.0, "typesafe": 10.0}, prices=load_prices({}))
    for key, value in overrides.items():
        setattr(settings, key, value)
    claude_server, jev_server = Server(httpx2.Response, *claude), Server(httpx.Response, *jev)
    sleeps: list[float] = []
    gateway = LiveGateway(settings, sleep=sleeps.append, jev_transport=httpx.MockTransport(jev_server),
                          anthropic_http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(claude_server)))
    return gateway, claude_server, jev_server, sleeps


def ask(gateway, **kw):
    return gateway.claude(purpose="judge.finding", system="You judge findings.", user="Finding: a cycle. SECRET-PROMPT",
                          schema=SCHEMA, fake=fail_fake, **kw)


def ask_jev(gateway):
    return gateway.jev(purpose="triage.finding", state={"finding": "a cycle, SECRET-STATE"}, questions=QUESTIONS,
                       fake=fail_fake)


def spend(tmp_path, provider: str, cost: float) -> None:
    (tmp_path / "usage.jsonl").write_text(json.dumps({"provider": provider, "cost_usd": cost}) + "\n")


# ---- Claude ----

def test_claude_happy_path(tmp_path):
    gateway, server, _, _ = make(tmp_path, claude=[message('{"verdict": "confirmed", "confidence": 0.8}')])
    result = ask(gateway)
    assert result.data == {"verdict": "confirmed", "confidence": 0.8}
    assert (result.model, result.provider) == ("claude-haiku-5-5", "anthropic")
    assert (result.input_tokens, result.output_tokens) == (120, 30)
    assert result.cost_usd == pytest.approx((120 * 0.10 + 30 * 0.50) / 1_000_000)
    request, body = server.requests[0], server.body()
    assert request.url.path == "/v1/messages"
    assert request.headers["authorization"] == f"Bearer {CLAUDE_KEY}"
    assert body["model"] == "claude-haiku-5-5" and body["max_tokens"] == 2000
    assert body["system"] == "You judge findings."
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert "effort" not in body["output_config"]


def test_no_sampling_parameter_is_sent(tmp_path):
    gateway, server, _, _ = make(tmp_path, claude=[message('{"verdict": "confirmed", "confidence": 0.8}')])
    ask(gateway, model="claude-sonnet-5-5", effort="low", max_tokens=500)
    body = server.body()
    assert not {"temperature", "top_p", "top_k", "thinking", "tools", "tool_choice"} & set(body)
    assert set(body) == {"model", "max_tokens", "system", "messages", "output_config"}
    assert body["output_config"]["effort"] == "low" and body["model"] == "claude-sonnet-5-5"


def test_usage_log_line(tmp_path):
    gateway, _, _, _ = make(tmp_path, claude=[message('{"verdict": "confirmed", "confidence": 0.8}',
                                                      cache_read_input_tokens=1000)])
    ask(gateway)
    text = (tmp_path / "usage.jsonl").read_text()
    lines = text.splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["timestamp"].endswith("Z")
    assert {k: entry[k] for k in ("provider", "model", "purpose", "input_tokens", "output_tokens", "status")} == {
        "provider": "anthropic", "model": "claude-haiku-5-5", "purpose": "judge.finding", "input_tokens": 1120,
        "output_tokens": 30, "status": "end_turn"}
    assert entry["cost_usd"] == pytest.approx((120 * 0.10 + 1000 * 0.10 * 0.1 + 30 * 0.50) / 1_000_000)
    assert "SECRET-PROMPT" not in text and CLAUDE_KEY not in text and "judge findings" not in text
    assert not (tmp_path / "usage.jsonl.open").exists()  # the reservation is settled


def test_cost_computation():
    prices = load_prices({})
    haiku = price_for(prices, "anthropic", "claude-haiku-5-5")
    assert haiku.cost(1_000_000, 0) == pytest.approx(0.50)  # more than 100,000 prompt tokens: the long rate
    assert haiku.cost(100_000, 1_000) == pytest.approx(0.01 + 0.0005)
    assert haiku.cost(100_001, 1_000) == pytest.approx(100_001 * 0.5e-6 + 0.0025)
    assert price_for(prices, "anthropic", "claude-sonnet-5-5").cost(1_000_000, 1_000_000) == pytest.approx(12.0)
    assert price_for(prices, "anthropic", "claude-opus-5-5").cost(1_000_000, 1_000_000) == pytest.approx(24.0)
    assert price_for(prices, "typesafe", "jev-1.14.0").cost(1_000_000, 500) == pytest.approx(0.042)
    assert Price(2.0, 10.0).cost(0, 0, cache_read=1_000_000, cache_write=1_000_000) == pytest.approx(0.2 + 2.5)
    assert price_for(load_prices({"CHECKY_PRICES": "check24"}), "typesafe", "jev-1.13").input == 0.05
    with pytest.raises(ModelUnavailable, match="no price"):
        price_for(prices, "anthropic", "claude-unknown-9")
    with pytest.raises(ModelUnavailable):
        load_prices({"CHECKY_PRICES": "nowhere"})


def test_a_model_without_a_price_is_not_called(tmp_path):
    gateway, server, _, _ = make(tmp_path)
    with pytest.raises(ModelUnavailable, match="no price"):
        ask(gateway, model="claude-unknown-9")
    assert not server.requests


@pytest.mark.parametrize(("spent", "stopped"), [(45.0, True), (47.0, True), (44.9, False)])
def test_budget_stop_at_90_percent(tmp_path, spent, stopped):
    spend(tmp_path, "anthropic", spent)
    gateway, server, _, _ = make(tmp_path, claude=[message('{"verdict": "confirmed", "confidence": 0.8}')])
    if stopped:
        with pytest.raises(BudgetExceeded, match="limit is 45.00 USD"):
            ask(gateway)
        assert not server.requests  # nothing was sent
    else:
        assert ask(gateway).data["verdict"] == "confirmed"


def test_budget_is_per_provider(tmp_path):
    spend(tmp_path, "typesafe", 9.0)
    gateway, claude_server, jev_server, _ = make(tmp_path, claude=[message('{"verdict": "confirmed", "confidence": 0.8}')])
    with pytest.raises(BudgetExceeded, match="typesafe"):
        ask_jev(gateway)
    assert not jev_server.requests
    ask(gateway)
    assert len(claude_server.requests) == 1


def test_budget_per_day_counts_only_today(tmp_path):
    today = datetime.now(UTC).strftime("%Y-%m-%dT00:00:01Z")
    lines = [{"timestamp": "2020-01-01T00:00:00Z", "provider": "anthropic", "cost_usd": 5.0},
             {"timestamp": today, "provider": "anthropic", "cost_usd": 0.4}]
    (tmp_path / "usage.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    answer = message('{"verdict": "confirmed", "confidence": 0.8}')
    gateway, server, _, _ = make(tmp_path, claude=[answer], per_day_usd={"anthropic": 1.0})
    assert ask(gateway).data["verdict"] == "confirmed"  # 5 USD of an earlier day do not count
    report = "\n".join(usage_report(gateway.log))
    assert "USD of 1.00 USD per day" in report

    (tmp_path / "usage.jsonl").write_text(json.dumps({**lines[1], "cost_usd": 1.0}) + "\n")
    with pytest.raises(BudgetExceeded, match="limit per day is 1.00 USD"):
        ask(gateway)
    assert len(server.requests) == 1  # the second request was not sent


def test_budget_per_day_comes_from_the_environment():
    assert budgets_per_day({"CHECKY_BUDGET_ANTHROPIC_PER_DAY_USD": "6"}) == {"anthropic": 6.0}
    assert budgets_per_day({}) == {}


def test_a_request_whose_worst_case_crosses_the_limit_is_refused(tmp_path):
    spend(tmp_path, "anthropic", 44.9)
    gateway, server, _, _ = make(tmp_path)
    with pytest.raises(BudgetExceeded, match="could cost up to"):
        ask(gateway, model="claude-opus-5-5", max_tokens=10_000)  # 10,000 output tokens are 0.20 USD
    assert not server.requests
    assert len(read_entries(tmp_path / "usage.jsonl")) == 1


def test_open_reservations_count_as_spent(tmp_path):
    (tmp_path / "usage.jsonl.open").write_text(json.dumps({"id": "x", "provider": "anthropic", "cost_usd": 45.0}) + "\n")
    gateway, server, _, _ = make(tmp_path)
    with pytest.raises(BudgetExceeded):
        ask(gateway)
    assert not server.requests


def test_parallel_reservations_cannot_cross_the_limit(tmp_path):
    log = UsageLog(tmp_path / "usage.jsonl", {"anthropic": 1.0, "typesafe": 1.0})
    outcomes: list[str] = []

    def reserve():
        try:
            log.reserve("anthropic", "claude-haiku-5-5", "test", 0.25)
            outcomes.append("reserved")
        except BudgetExceeded:
            outcomes.append("refused")

    threads = [threading.Thread(target=reserve) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("reserved") == 3  # 0.75 USD, a fourth would cross 0.90 USD
    assert log.spent("anthropic") == pytest.approx(0.75)


def test_refusal(tmp_path):
    gateway, _, _, _ = make(tmp_path, claude=[message("", stop_reason="refusal", output_tokens=4)])
    with pytest.raises(ModelRefused, match="refused"):
        ask(gateway)
    entry = read_entries(tmp_path / "usage.jsonl")[0]
    assert entry["status"] == "refusal" and entry["cost_usd"] > 0  # a refused call is still logged


def test_max_tokens(tmp_path):
    gateway, server, _, _ = make(tmp_path, claude=[message('{"verdict": "conf', stop_reason="max_tokens", output_tokens=2000)])
    with pytest.raises(ModelRefused, match="max_tokens"):
        ask(gateway)
    assert len(server.requests) == 1  # no retry
    assert read_entries(tmp_path / "usage.jsonl")[0]["output_tokens"] == 2000


def test_invalid_json_then_retry(tmp_path):
    gateway, server, _, _ = make(tmp_path, claude=[message("I think it is confirmed."),
                                                   message('{"verdict": "confirmed", "confidence": 0.8}')])
    result = ask(gateway)
    assert result.data["verdict"] == "confirmed"
    assert (result.input_tokens, result.output_tokens) == (240, 60)  # both attempts are paid
    assert result.cost_usd == pytest.approx(2 * (120 * 0.10 + 30 * 0.50) / 1_000_000)
    assert "previous answer was not accepted" in server.body(1)["messages"][0]["content"]
    assert len(read_entries(tmp_path / "usage.jsonl")) == 2


def test_answer_against_the_schema_twice_is_refused(tmp_path):
    gateway, server, _, _ = make(tmp_path, claude=[message('{"verdict": "maybe", "confidence": 0.8}'),
                                                   message('{"verdict": "confirmed", "confidence": 3}')])
    with pytest.raises(ModelRefused, match="after one retry.*confidence is above 1"):
        ask(gateway)
    assert len(server.requests) == 2
    assert "verdict must be one of" in server.body(1)["messages"][0]["content"]


def test_missing_key(tmp_path):
    gateway, claude_server, jev_server, _ = make(tmp_path, anthropic_key="", typesafe_key="")
    with pytest.raises(ModelUnavailable, match="ANTHROPIC_API_KEY"):
        ask(gateway)
    with pytest.raises(ModelUnavailable, match="TYPESAFE_API_KEY"):
        ask_jev(gateway)
    assert not claude_server.requests and not jev_server.requests
    assert not (tmp_path / "usage.jsonl").exists()


def test_endpoint_that_rejects_output_config_gets_the_schema_in_the_prompt(tmp_path):
    gateway, server, _, _ = make(tmp_path, claude=[claude_error(400, "output_config: Extra inputs are not permitted"),
                                                   message('```json\n{"verdict": "disputed", "confidence": 0.4}\n```')])
    assert ask(gateway, effort="low").data == {"verdict": "disputed", "confidence": 0.4}
    second = server.body(1)
    assert "output_config" not in second
    assert '"enum": ["confirmed", "disputed"]' in second["messages"][0]["content"]
    assert len(read_entries(tmp_path / "usage.jsonl")) == 1  # the rejected request cost nothing


def test_other_bad_request_is_refused_without_retry(tmp_path):
    gateway, server, _, _ = make(tmp_path, claude=[claude_error(400, "prompt is too long")])
    with pytest.raises(ModelRefused, match="HTTP 400"):
        ask(gateway)
    assert len(server.requests) == 1
    entry = read_entries(tmp_path / "usage.jsonl")[0]
    assert (entry["status"], entry["cost_usd"]) == ("http_400", 0.0)


def test_proxy_needs_only_other_settings(tmp_path):
    gateway, server, _, _ = make(tmp_path, claude=[message('{"verdict": "confirmed", "confidence": 0.8}')],
                                 anthropic_bearer=True,
                                 anthropic_base_url="https://llm.hackatum.check24.de/api/v1/proxy/anthropic/auto")
    ask(gateway)
    request = server.requests[0]
    assert str(request.url) == "https://llm.hackatum.check24.de/api/v1/proxy/anthropic/auto/v1/messages"
    assert request.headers["authorization"] == f"Bearer {CLAUDE_KEY}"
    assert "x-api-key" not in request.headers


def test_errors_do_not_contain_the_key(tmp_path):
    gateway, _, _, _ = make(tmp_path, claude=[claude_error(401, f"invalid key {CLAUDE_KEY}")],
                            jev=[httpx.Response(401, json={"detail": f"bad token {JEV_KEY}"})])
    with pytest.raises(ModelUnavailable, match="HTTP 401") as claude_err:
        ask(gateway)
    with pytest.raises(ModelUnavailable, match="HTTP 401") as jev_err:
        ask_jev(gateway)
    for err in (claude_err.value, jev_err.value):
        assert CLAUDE_KEY not in str(err) and JEV_KEY not in str(err) and "***" in str(err)
        assert err.__cause__ is None and (err.__context__ is None or err.__suppress_context__)
    text = (tmp_path / "usage.jsonl").read_text()
    assert CLAUDE_KEY not in text and JEV_KEY not in text


# ---- Jev ----

def jev_ok(input_tokens: int = 150, answers: dict | None = None) -> httpx.Response:
    return httpx.Response(200, json={"model": "jev-1.14.0", "answers": ANSWERS if answers is None else answers,
                                     "usage": {"input_tokens": input_tokens, "output_tokens": 9}})


def test_jev_happy_path(tmp_path):
    gateway, _, server, _ = make(tmp_path, jev=[jev_ok()])
    result = ask_jev(gateway)
    assert result.data["plausible"]["noul"] == 0.91
    assert (result.data["area"]["choice"], result.data["area"]["confidence"]) == ("structure", 0.8)
    assert (result.data["severity"]["score"], result.data["severity"]["confidence"]) == (1.4, 0.6)
    assert (result.model, result.provider) == ("jev-1.14.0", "typesafe")
    assert (result.input_tokens, result.output_tokens) == (150, 9)
    assert result.cost_usd == pytest.approx(150 * 0.042 / 1_000_000)  # output tokens are free
    request = server.requests[0]
    assert str(request.url) == "https://api.typesafe.ai/v1/systemone"
    assert request.headers["authorization"] == f"Bearer {JEV_KEY}"
    assert server.body() == {"model": "jev-latest", "state": {"finding": "a cycle, SECRET-STATE"}, "questions": QUESTIONS}
    text = (tmp_path / "usage.jsonl").read_text()
    entry = json.loads(text)
    assert (entry["provider"], entry["model"], entry["purpose"], entry["status"]) == (
        "typesafe", "jev-latest", "triage.finding", "ok")
    assert (entry["input_tokens"], entry["output_tokens"]) == (150, 9)
    assert "SECRET-STATE" not in text and JEV_KEY not in text


def test_jev_rate_limit_is_tried_again(tmp_path):
    gateway, _, server, sleeps = make(tmp_path, jev=[httpx.Response(429, headers={"retry-after": "3"}),
                                                     httpx.Response(529), jev_ok()])
    assert ask_jev(gateway).data["plausible"]["noul"] == 0.91
    assert len(server.requests) == 3 and sleeps == [3.0, 2.0]
    assert len(read_entries(tmp_path / "usage.jsonl")) == 1


def test_jev_errors(tmp_path):
    gateway, _, _, _ = make(tmp_path, jev=[httpx.Response(422, json={"detail": [{"msg": "Field required"}]}),
                                           httpx.Response(503), httpx.Response(503), httpx.Response(503),
                                           jev_ok(answers={"plausible": ANSWERS["plausible"]}),
                                           jev_ok(answers={**ANSWERS, "area": {"choice": "other", "confidence": 0.9}})])
    with pytest.raises(ModelRefused, match="HTTP 422"):
        ask_jev(gateway)
    with pytest.raises(ModelUnavailable, match="HTTP 503"):
        ask_jev(gateway)
    with pytest.raises(ModelRefused, match="no answer for area"):
        ask_jev(gateway)
    with pytest.raises(ModelRefused, match="area.choice is not one of the options"):
        ask_jev(gateway)
    statuses = [(e["status"], e["cost_usd"] > 0) for e in read_entries(tmp_path / "usage.jsonl")]
    assert statuses == [("http_422", False), ("http_503", False), ("ok", True), ("ok", True)]


@pytest.mark.parametrize(("answers", "reason"), [
    ({**ANSWERS, "plausible": {"noul": 1.1}}, "plausible.noul is 1.1, outside the range 0 to 1"),
    ({**ANSWERS, "plausible": {"noul": -0.2}}, "plausible.noul is -0.2, outside the range 0 to 1"),
    ({**ANSWERS, "severity": {"score": 1, "confidence": 1.2}}, "severity.confidence is 1.2, outside the range 0 to 1"),
    ({**ANSWERS, "severity": {"score": 3, "confidence": 0.5}}, "severity.score is 3, outside the range 0 to 2"),
    ({**ANSWERS, "area": {"choice": "structure", "confidence": 7}}, "area.confidence is 7, outside the range 0 to 1"),
])
def test_jev_values_outside_their_range_are_refused(tmp_path, answers, reason):
    gateway, _, _, _ = make(tmp_path, jev=[jev_ok(answers=answers)])
    with pytest.raises(ModelRefused) as refused:
        ask_jev(gateway)
    assert reason in str(refused.value)
    assert refused.value.result.cost_usd > 0  # the answer was billed all the same


def test_check_answers_wants_finite_numbers():
    for value in (float("nan"), float("inf"), "0.5", None, True):
        assert check_answers(QUESTIONS, {**ANSWERS, "plausible": {"noul": value}}) == "plausible.noul is not a number"
    assert check_answers(QUESTIONS, {**ANSWERS, "severity": {"score": 2, "confidence": 1}}) is None  # the top level
    assert check_answers(QUESTIONS, ANSWERS) is None


def test_a_lost_connection_counts_the_worst_case(tmp_path):
    gateway, _, _, _ = make(tmp_path, jev=[httpx.ReadTimeout("timed out"), httpx.ConnectError("refused")])
    results = []
    for _ in range(2):
        with pytest.raises(ModelUnavailable, match="could not be reached") as caught:
            ask_jev(gateway)
        results.append(caught.value.result)
    lost, never_sent = read_entries(tmp_path / "usage.jsonl")
    assert lost["status"] == "unknown" and lost["cost_usd"] > 0  # the request may have been processed
    assert (never_sent["status"], never_sent["cost_usd"]) == ("no_connection", 0.0)
    assert results[0].cost_usd == lost["cost_usd"] and results[1] is None  # the run counts the lost request too
    assert not (tmp_path / "usage.jsonl.open").exists()


def count_reservations(gateway) -> list[float]:
    reserved, reserve = [], gateway.log.reserve

    def counting(provider, model, purpose, worst):
        reserved.append(worst)
        return reserve(provider, model, purpose, worst)

    gateway.log.reserve = counting
    return reserved


def test_a_read_timeout_then_an_answer_are_two_requests_with_two_reservations(tmp_path):
    # the client as production builds it: the SDK must not send the request again by itself
    gateway, server, _, sleeps = make(tmp_path, claude=[httpx2.ReadTimeout("timed out"),
                                                        message('{"verdict": "confirmed", "confidence": 0.8}')])
    reserved = count_reservations(gateway)
    assert gateway._anthropic_client().max_retries == 0
    result = ask(gateway)
    assert result.data["verdict"] == "confirmed" and len(server.requests) == 2 and sleeps == [1.0]
    lost, answered = read_entries(tmp_path / "usage.jsonl")
    assert len(reserved) == 2 and lost["cost_usd"] == reserved[0]  # the first request keeps its worst case
    assert lost["status"] == "unknown" and lost["cost_usd"] > 2000 * 0.50 / 1_000_000
    assert answered["status"] == "end_turn" and answered["cost_usd"] == pytest.approx(0.000027)
    # the log and the result both hold the lost request and the answer: spending cannot pass what is counted
    assert (result.input_tokens, result.output_tokens) == (120, 30)
    assert result.cost_usd == pytest.approx(lost["cost_usd"] + answered["cost_usd"])
    assert gateway.log.spent("anthropic") == pytest.approx(result.cost_usd)
    assert not (tmp_path / "usage.jsonl.open").exists()


def test_a_lost_claude_connection_counts_the_worst_case_of_every_try(tmp_path):
    gateway, server, _, sleeps = make(tmp_path, claude=[httpx2.ReadTimeout("timed out")] * 3
                                      + [httpx2.ConnectError("refused")] * 3)
    with pytest.raises(ModelUnavailable, match="could not be reached") as lost:
        ask(gateway)
    entries = read_entries(tmp_path / "usage.jsonl")
    assert [e["status"] for e in entries] == ["unknown"] * 3 and len(server.requests) == 3
    assert all(e["cost_usd"] > 2000 * 0.50 / 1_000_000 for e in entries)  # at least max_tokens at the output price
    assert lost.value.result.cost_usd == pytest.approx(sum(e["cost_usd"] for e in entries))
    assert lost.value.result.cost_usd == pytest.approx(gateway.log.spent("anthropic"))
    with pytest.raises(ModelUnavailable, match="could not be reached") as never_sent:
        ask(gateway)
    assert [(e["status"], e["cost_usd"]) for e in read_entries(tmp_path / "usage.jsonl")[3:]] == [("no_connection", 0.0)] * 3
    assert never_sent.value.result is None and sleeps == [1.0, 2.0, 1.0, 2.0]
    assert not (tmp_path / "usage.jsonl.open").exists()


def test_claude_error_answers_are_tried_again_explicitly(tmp_path):
    busy = httpx2.Response(429, headers={"retry-after": "3"}, json={"type": "error", "error": {
        "type": "rate_limit_error", "message": "slow down"}})
    gateway, server, _, sleeps = make(tmp_path, claude=[claude_error(529, "overloaded"), busy,
                                                        message('{"verdict": "confirmed", "confidence": 0.8}'),
                                                        *[claude_error(503, "down")] * 3])
    reserved = count_reservations(gateway)
    assert ask(gateway).data["verdict"] == "confirmed"
    assert len(server.requests) == 3 and sleeps == [1.0, 3.0] and len(reserved) == 3
    entries = read_entries(tmp_path / "usage.jsonl")
    assert [(e["status"], e["cost_usd"] > 0) for e in entries] == [("http_529", False), ("http_429", False), ("end_turn", True)]
    with pytest.raises(ModelUnavailable, match="HTTP 503") as down:
        ask(gateway)
    assert len(server.requests) == 6 and down.value.result is None  # three tries, nothing billed


def test_an_answer_without_readable_usage_keeps_its_worst_case(tmp_path):
    def answer(usage):
        body = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
                "content": [{"type": "text", "text": '{"verdict": "confirmed", "confidence": 0.8}'}],
                "stop_reason": "end_turn", "stop_sequence": None}
        return httpx2.Response(200, json=body if usage is None else {**body, "usage": usage})

    cases = [None, {"input_tokens": "many", "output_tokens": 30}, {"input_tokens": 120, "output_tokens": -1}]
    gateway, _, _, _ = make(tmp_path, claude=[answer(usage) for usage in cases])
    reserved = count_reservations(gateway)
    for index in range(len(cases)):
        with pytest.raises(ModelRefused, match="without readable usage") as refused:
            ask(gateway)
        entry = read_entries(tmp_path / "usage.jsonl")[index]
        # the answer was billed, and nobody knows for how much: the reserved amount stays charged
        assert entry["status"] == "usage_unreadable" and entry["cost_usd"] == reserved[index] > 0.001
        assert refused.value.result.cost_usd == entry["cost_usd"]
    assert gateway.log.spent("anthropic") == pytest.approx(sum(reserved))
    assert not (tmp_path / "usage.jsonl.open").exists()


def test_a_limit_before_the_retry_keeps_what_the_first_attempt_cost(shop_config, tmp_path):
    # The first answer is no JSON and costs more than the limit leaves, so the retry is not sent.
    budgets = {"anthropic": 1.0, "typesafe": 1.0}
    gateway, server, _, _ = make(tmp_path / "one", claude=[message("not json", input_tokens=4_000_000)], budgets_usd=budgets)
    with pytest.raises(BudgetExceeded, match="limit is 0.90 USD") as stopped:
        ask(gateway)
    [entry] = read_entries(tmp_path / "one" / "usage.jsonl")
    paid = stopped.value.result
    assert len(server.requests) == 1 and entry["cost_usd"] > 0.9
    assert (paid.input_tokens, paid.output_tokens, paid.cost_usd) == (4_000_000, 30, entry["cost_usd"])
    # the run on the board counts the paid attempt once
    gateway = make(tmp_path / "two", claude=[message("not json", input_tokens=4_000_000)], budgets_usd=budgets)[0]
    line = run_ask(shop_config, tmp_path / "a.sqlite", gateway)
    assert line["status"] == "skipped" and line["error"].startswith("stopped early: anthropic")
    assert (line["input_tokens"], line["output_tokens"]) == (4_000_000, 30)
    assert line["cost_usd"] == pytest.approx(entry["cost_usd"], abs=1e-6)


# ---- through the runner ----

class AskModels(Thinker):
    id, type, level, stage, frame, produces = "t.ask", "llm", 3, 2, "repo", ("judgment",)

    def run(self, ctx):
        ctx.models.claude(system="You judge findings.", user="Finding: a cycle.", schema=SCHEMA, fake=fail_fake)
        ctx.models.jev(state="a cycle", questions=QUESTIONS, fake=fail_fake)


def run_ask(shop_config, board_file, gateway) -> dict:
    board = Board(board_file)
    report = Runner(shop_config, board, gateway=gateway, thinkers=[AskModels()], log=lambda _m: None).run()
    board.close()
    return report[0]


def test_runner_counts_live_usage_and_stops_at_the_limit(shop_config, tmp_path):
    gateway, _, _, _ = make(tmp_path, claude=[message('{"verdict": "confirmed", "confidence": 0.8}')], jev=[jev_ok()])
    line = run_ask(shop_config, tmp_path / "a.sqlite", gateway)
    assert (line["status"], line["input_tokens"], line["output_tokens"]) == ("done", 270, 39)
    assert line["cost_usd"] == pytest.approx(0.000027 + 150 * 0.042 / 1_000_000, abs=1e-6)
    assert [e["purpose"] for e in read_entries(tmp_path / "usage.jsonl")] == ["t.ask", "t.ask"]

    spend(tmp_path, "anthropic", 45.0)
    line = run_ask(shop_config, tmp_path / "b.sqlite", make(tmp_path)[0])
    # the limit stops the run before anything was written: skipped, so it is tried again later
    assert line["status"] == "skipped" and line["error"].startswith("stopped early: anthropic")

    line = run_ask(shop_config, tmp_path / "c.sqlite", make(tmp_path, anthropic_key="")[0])
    assert line["status"] == "skipped" and "ANTHROPIC_API_KEY" in line["error"]


class AskAndGoOn(Thinker):
    """Catches a refusal per call, as the model thinkers do, and goes on."""

    id, type, level, stage, frame, produces = "t.ask", "llm", 3, 2, "repo", ("judgment",)

    def run(self, ctx):
        for call in (
            lambda: ctx.models.claude(system="You judge findings.", user="Finding: a cycle.", schema=SCHEMA, fake=fail_fake),
            lambda: ctx.models.claude(system="You judge findings.", user="Finding: a hub.", schema=SCHEMA, fake=fail_fake),
            lambda: ctx.models.jev(state="a cycle", questions=QUESTIONS, fake=fail_fake),
            lambda: ctx.models.jev(state="a hub", questions=QUESTIONS, fake=fail_fake),
        ):
            try:
                call()
            except ModelRefused as err:
                ctx.reject("answer", str(err))


def test_a_refused_call_carries_what_it_cost(tmp_path):
    gateway, _, _, _ = make(tmp_path, claude=[
        message("", stop_reason="refusal", output_tokens=4),
        message('{"verdict": "conf', stop_reason="max_tokens", output_tokens=2000),
        message("not json"), message('{"verdict": "maybe", "confidence": 0.8}'),
        claude_error(400, "messages: text content blocks must be non-empty"),
        message("not json"), claude_error(413, "the request is too large"),
    ], jev=[jev_ok(answers={"plausible": ANSWERS["plausible"]}), httpx.Response(200, json={"answers": ANSWERS}),
            httpx.Response(422, json={"detail": "bad"})])

    def logged():
        return [e["cost_usd"] for e in read_entries(tmp_path / "usage.jsonl")]

    def refused(call):
        with pytest.raises(ModelRefused) as caught:
            call(gateway)
        return caught.value.result

    refusal = refused(ask)
    assert (refusal.model, refusal.provider, refusal.data) == ("claude-haiku-5-5", "anthropic", {})
    assert (refusal.input_tokens, refusal.output_tokens) == (120, 4) and refusal.cost_usd == pytest.approx(logged()[0])
    cut = refused(ask)
    assert (cut.input_tokens, cut.output_tokens) == (120, 2000) and cut.cost_usd == pytest.approx(logged()[1])
    twice = refused(ask)  # no valid JSON in two attempts: both were paid
    assert (twice.input_tokens, twice.output_tokens) == (240, 60) and twice.cost_usd == pytest.approx(sum(logged()[2:4]))
    assert refused(ask) is None  # an error answer is not billed
    paid_then_error = refused(ask)  # the retry ends in an error answer, the first attempt was paid
    assert (paid_then_error.input_tokens, paid_then_error.output_tokens) == (120, 30)
    assert paid_then_error.cost_usd == pytest.approx(logged()[5]) and logged()[6] == 0

    before_jev = len(logged())
    incomplete = refused(ask_jev)  # answered and billed, but one question has no answer
    assert (incomplete.model, incomplete.input_tokens, incomplete.output_tokens) == ("jev-1.14.0", 150, 9)
    assert incomplete.cost_usd == pytest.approx(logged()[before_jev]) and incomplete.cost_usd > 0
    no_usage = refused(ask_jev)  # the usage is unreadable: the worst case counts, as in the usage log
    assert (no_usage.input_tokens, no_usage.output_tokens) == (0, 0)
    assert no_usage.cost_usd == pytest.approx(logged()[before_jev + 1]) and no_usage.cost_usd > 0
    assert refused(ask_jev) is None


def test_runner_counts_the_usage_of_refused_calls(shop_config, tmp_path):
    gateway, _, _, _ = make(tmp_path, claude=[message("", stop_reason="refusal", output_tokens=4),
                                              message('{"verdict": "confirmed", "confidence": 0.8}')],
                            jev=[jev_ok(answers={"plausible": ANSWERS["plausible"]}), jev_ok()])
    board = Board(tmp_path / "a.sqlite")
    [line] = Runner(shop_config, board, gateway=gateway, thinkers=[AskAndGoOn()], log=lambda _m: None).run()
    [run] = board.runs()
    board.close()
    entries = read_entries(tmp_path / "usage.jsonl")
    assert [e["status"] for e in entries] == ["refusal", "end_turn", "ok", "ok"]
    assert (line["status"], line["rejected"]) == ("partial", 2)  # two answers are missing: not finished
    # the sums of the run are the sums of the usage log, with the two refused calls
    assert line["input_tokens"] == sum(e["input_tokens"] for e in entries) == 120 + 120 + 150 + 150
    assert line["output_tokens"] == sum(e["output_tokens"] for e in entries) == 4 + 30 + 9 + 9
    assert line["cost_usd"] == pytest.approx(sum(e["cost_usd"] for e in entries), abs=1e-6)
    assert (run["input_tokens"], run["output_tokens"], run["model"]) == (540, 52, "claude-haiku-5-5,jev-1.14.0")


def test_a_refused_call_counts_against_the_token_budget_of_the_thinker(shop_config, tmp_path, monkeypatch):
    monkeypatch.setattr(AskAndGoOn, "budget_tokens", 100)
    gateway, claude_server, _, _ = make(tmp_path, claude=[message("", stop_reason="refusal", output_tokens=4)])
    board = Board(tmp_path / "a.sqlite")
    [line] = Runner(shop_config, board, gateway=gateway, thinkers=[AskAndGoOn()], log=lambda _m: None).run()
    board.close()
    assert len(claude_server.requests) == 1 and line["input_tokens"] == 120
    assert line["status"] == "skipped" and line["error"].startswith("stopped early: token budget of t.ask")


def test_identity_names_the_mode_and_the_models(tmp_path):
    assert make(tmp_path)[0].identity() == "live:claude-haiku-5-5:default:jev-latest"
    other = make(tmp_path, claude_model="claude-sonnet-5-5", claude_effort="low", jev_model="jev-1.14")[0]
    assert other.identity() == "live:claude-sonnet-5-5:low:jev-1.14"
    assert build_gateway("fake").identity() == "fake" and build_gateway("off").identity() == "off"


def test_a_thinker_gets_the_claude_model_the_settings_name_for_it(tmp_path):
    ok = message('{"verdict": "confirmed", "confidence": 0.8}')
    gateway, server, _, _ = make(tmp_path, claude=[ok, ok, ok], claude_models={"judge.finding": "claude-sonnet-5-5"})
    judged = ask(gateway)  # the purpose of ``ask`` is judge.finding
    other = gateway.claude(purpose="adr.retro", system="", user="u", schema=SCHEMA, fake=fail_fake)
    named = gateway.claude(purpose="adr.retro", system="", user="u", schema=SCHEMA, fake=fail_fake, model="claude-opus-5-5")
    assert [server.body(i)["model"] for i in range(3)] == ["claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"]
    assert (judged.model, other.model, named.model) == ("claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5")
    assert judged.cost_usd == pytest.approx((120 * 2.00 + 30 * 10.00) / 1_000_000)  # at the price of its model
    assert [e["model"] for e in read_entries(tmp_path / "usage.jsonl")] == [
        "claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5"]
    # the identity of a thinker names the model it gets, and not the model of another thinker
    assert gateway.identity_for("judge.finding") == "live:claude-sonnet-5-5:default:jev-latest"
    assert gateway.identity_for("adr.retro") == "live:claude-haiku-5-5:default:jev-latest"
    assert gateway.identity() == "live:claude-haiku-5-5:default:jev-latest:judge.finding=claude-sonnet-5-5"


def test_the_model_per_thinker_comes_from_the_config_and_the_environment_overrides_it(tmp_path, monkeypatch):
    from checky.config import config_dir, load_yaml

    models = load_yaml(config_dir() / "models.yaml")
    assert models["claude_models"]["default"] == "claude-haiku-5-5"  # the file in the repository
    models["claude_models"] = {"default": "claude-sonnet-5-5", "judge.finding": "claude-opus-5-5", "adr.retro": None}
    (tmp_path / "models.yaml").write_text(json.dumps(models))  # JSON is YAML
    monkeypatch.setenv("CHECKY_CONFIG", str(tmp_path))
    settings = LiveSettings.from_env({})
    assert settings.claude_model == "claude-sonnet-5-5" and settings.claude_models == {"judge.finding": "claude-opus-5-5"}
    assert settings.claude_model_for("judge.finding") == "claude-opus-5-5"
    assert settings.claude_model_for("adr.retro") == settings.claude_model_for("unknown") == "claude-sonnet-5-5"
    forced = LiveSettings.from_env({"CHECKY_CLAUDE_MODEL": "claude-haiku-5-5"})
    assert forced.claude_model == "claude-haiku-5-5" and forced.claude_models == {}
    assert forced.claude_model_for("judge.finding") == "claude-haiku-5-5"


class AskClaude(Thinker):
    id, type, level, stage, frame, produces = "t.ask", "llm", 3, 2, "repo", ("judgment",)

    def run(self, ctx):
        ctx.models.claude(system="You judge findings.", user="Finding: a cycle.", schema=SCHEMA, fake=fail_fake)


class AskClaudeToo(AskClaude):
    id = "t.other"


def test_another_model_for_one_thinker_runs_only_that_thinker_again(shop_config, tmp_path):
    board = Board(tmp_path / "a.sqlite")

    def run(**overrides):
        ok = message('{"verdict": "confirmed", "confidence": 0.8}')
        gateway, server, _, _ = make(tmp_path, claude=[ok, ok], **overrides)
        report = Runner(shop_config, board, gateway=gateway, thinkers=[AskClaude(), AskClaudeToo()],
                        log=lambda _m: None).run()
        return [line["thinker"] for line in report], [server.body(i)["model"] for i in range(len(server.requests))]

    assert run() == (["t.ask", "t.other"], ["claude-haiku-5-5", "claude-haiku-5-5"])
    assert run(claude_models={"t.ask": "claude-sonnet-5-5"}) == (["t.ask"], ["claude-sonnet-5-5"])
    assert run(claude_models={"t.ask": "claude-sonnet-5-5"}) == ([], [])
    assert run(claude_models={"t.ask": "claude-sonnet-5-5", "t.other": "claude-opus-5-5"}) == (["t.other"], ["claude-opus-5-5"])
    assert [r["models"] for r in board.runs() if r["thinker"] == "t.ask"] == [
        "live:claude-haiku-5-5:default:jev-latest", "live:claude-sonnet-5-5:default:jev-latest"]
    assert run() == ([], [])  # back to the first models: their runs are selected again, nothing is asked
    current = {r["id"]: r["models"] for r in board.runs()}[board.current_run("t.ask", "repo")["id"]]
    assert current == "live:claude-haiku-5-5:default:jev-latest"
    board.close()


def test_other_models_are_a_new_input_set_for_a_model_thinker(shop_config, tmp_path):
    board = Board(tmp_path / "a.sqlite")

    def run(**overrides):
        gateway, claude_server, _, _ = make(tmp_path, claude=[message('{"verdict": "confirmed", "confidence": 0.8}')],
                                            jev=[jev_ok()], **overrides)
        report = Runner(shop_config, board, gateway=gateway, thinkers=[AskModels()], log=lambda _m: None).run()
        return len(report), len(claude_server.requests)

    assert run() == (1, 1)
    assert run() == (0, 0)  # the same models and the same input: no run
    assert run(claude_model="claude-sonnet-5-5") == (1, 1)  # another model: the thinker runs again
    assert run(jev_model="jev-1.14") == (1, 1)
    assert run() == (0, 0)  # back to the first models: their run is selected again, nothing is asked
    board.close()


# ---- settings, command, schema check ----

def test_settings_from_env(tmp_path, monkeypatch):
    env = {"ANTHROPIC_API_KEY": CLAUDE_KEY, "TYPESAFE_API_KEY": JEV_KEY, "CHECKY_USAGE_LOG": str(tmp_path / "u.jsonl")}
    settings = LiveSettings.from_env(env)
    assert (settings.claude_model, settings.jev_model, settings.jev_path) == ("claude-haiku-5-5", "jev-latest", "/v1/systemone")
    assert settings.budgets_usd == {"anthropic": 50.0, "typesafe": 10.0} and not settings.anthropic_bearer
    proxy = LiveSettings.from_env({
        **env, "CHECKY_ANTHROPIC_AUTH": "bearer", "CHECKY_CLAUDE_MODEL": "claude-sonnet-5-5", "CHECKY_CLAUDE_EFFORT": "low",
        "TYPESAFE_BASE_URL": "https://llm.hackatum.check24.de", "CHECKY_JEV_PATH": "/api/v1/proxy/typesafe/auto/decisions",
        "CHECKY_JEV_MODEL": "jev-1.14", "CHECKY_BUDGET_ANTHROPIC_USD": "5", "CHECKY_PRICES": "check24"})
    assert proxy.anthropic_bearer and (proxy.claude_model, proxy.claude_effort) == ("claude-sonnet-5-5", "low")
    assert proxy.budgets_usd["anthropic"] == 5.0 and proxy.prices["typesafe"]["jev"].input == 0.05
    gateway = LiveGateway(proxy, jev_transport=httpx.MockTransport(server := Server(httpx.Response, jev_ok())))
    ask_jev(gateway)
    assert str(server.requests[0].url) == "https://llm.hackatum.check24.de/api/v1/proxy/typesafe/auto/decisions"
    assert server.body()["model"] == "jev-1.14"
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert isinstance(build_gateway("live"), LiveGateway)


def test_usage_command(tmp_path, monkeypatch):
    gateway, _, _, _ = make(tmp_path, claude=[message('{"verdict": "confirmed", "confidence": 0.8}')] * 2, jev=[jev_ok()])
    ask(gateway)
    ask(gateway)
    ask_jev(gateway)
    lines = usage_report(gateway.log)
    assert "anthropic: 2 calls, tokens in 240 out 60, cost 0.000054 USD" in lines
    assert any("limit 45.00 USD (90%)" in line and "left until the limit 44.999946 USD" in line for line in lines)
    assert any(line.split() == ["anthropic", "claude-haiku-5-5", "judge.finding", "2", "240", "60", "0.000054"] for line in lines)
    assert any(line.split()[:4] == ["typesafe", "jev-latest", "triage.finding", "1"] for line in lines)

    from checky.cli import app

    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))
    monkeypatch.setenv("CHECKY_BUDGET_TYPESAFE_USD", "2")
    result = CliRunner().invoke(app, ["usage", "--log", str(tmp_path / "usage.jsonl")])
    assert result.exit_code == 0
    assert "typesafe: 1 calls" in result.output and "budget 2.00 USD, limit 1.80 USD" in result.output
    # the file in the repository: Haiku by default, Sonnet for the judgments, the drafts of decisions and the
    # topics (docs/adr/0196, 0232) and for the briefing of the day (docs/adr/0253), Opus for Checky's box lines and
    # quick answers (docs/adr/0305, 0310)
    assert ("claude model of the next run (config/models.yaml): claude-haiku-5-5, adr.retro: claude-sonnet-5-5, "
            "box.explain: claude-opus-5-5, briefing.today: claude-sonnet-5-5, chat.quick: claude-opus-5-5, "
            "judge.finding: claude-sonnet-5-5, topic.cluster: claude-sonnet-5-5\n" in result.output)
    assert "A retry is a new call with a new reservation." in result.output


def test_usage_command_names_worst_case_calls_and_the_model_per_thinker(tmp_path, monkeypatch):
    gateway, _, _, _ = make(tmp_path, claude=[httpx2.ReadTimeout("timed out"), claude_error(529, "overloaded"),
                                              message('{"verdict": "confirmed", "confidence": 0.8}')])
    ask(gateway)
    lost = read_entries(tmp_path / "usage.jsonl")[0]["cost_usd"]
    lines = usage_report(gateway.log)
    assert f"anthropic: 3 calls, tokens in 120 out 30, cost {lost + 0.000027:.6f} USD" in lines
    assert f"  1 calls without an answer or without readable usage count with their worst case: {lost:.6f} USD" in lines
    assert "  1 calls were not billed (error answer or no connection)" in lines
    assert not any("worst case" in line for line in lines if line.startswith("typesafe") or "typesafe" in line)

    from checky.commands.usage import model_lines
    from checky.config import config_dir, load_yaml

    models = load_yaml(config_dir() / "models.yaml")
    models["claude_models"] = {"default": "claude-haiku-5-5", "judge.finding": "claude-sonnet-5-5",
                               "adr.retro": "claude-haiku-5-5"}
    (tmp_path / "models.yaml").write_text(json.dumps(models))
    monkeypatch.setenv("CHECKY_CONFIG", str(tmp_path))
    assert model_lines({})[0] == ("claude model of the next run (config/models.yaml): claude-haiku-5-5, "
                                  "judge.finding: claude-sonnet-5-5")
    assert model_lines({"CHECKY_CLAUDE_MODEL": "claude-opus-5-5"})[0] == (
        "claude model of the next run (CHECKY_CLAUDE_MODEL): claude-opus-5-5")


def test_schema_check():
    assert validate({"verdict": "confirmed", "confidence": 1}, SCHEMA) is None
    assert validate({"verdict": "confirmed"}, SCHEMA) == "$.confidence is missing"
    assert validate({"verdict": "confirmed", "confidence": "high"}, SCHEMA) == "$.confidence must be of type number"
    assert validate({"verdict": "confirmed", "confidence": True}, SCHEMA) == "$.confidence must be of type number"
    assert validate([], SCHEMA) == "$ must be of type object"
    nested = {"type": "object", "additionalProperties": False, "$defs": {"id": {"type": "string", "minLength": 3}},
              "properties": {"evidence": {"type": "array", "minItems": 1, "items": {"$ref": "#/$defs/id"}},
                             "quote": {"anyOf": [{"type": "string"}, {"type": "null"}]}}}
    assert validate({"evidence": ["n_123"], "quote": None}, nested) is None
    assert validate({"evidence": []}, nested) == "$.evidence has fewer than 1 items"
    assert validate({"evidence": ["n_123", "x"]}, nested) == "$.evidence[1] is shorter than 3 characters"
    assert validate({"evidence": ["n_123"], "quote": 5}, nested) == "$.quote matches none of the allowed forms"
    assert validate({"evidence": ["n_123"], "extra": 1}, nested) == "$.extra is not allowed"


@pytest.mark.parametrize("tokens", [-1000, 0.5, True, "150", None])
def test_a_jev_answer_with_a_wrong_token_count_keeps_its_worst_case(tmp_path, tokens):
    answer = httpx.Response(200, json={"model": "jev-1.14.0", "answers": ANSWERS,
                                       "usage": {"input_tokens": tokens, "output_tokens": 9}})
    gateway, _, _, _ = make(tmp_path, jev=[answer])
    with pytest.raises(ModelRefused, match="without readable usage") as caught:
        ask_jev(gateway)
    [line] = [json.loads(text) for text in (tmp_path / "usage.jsonl").read_text().splitlines() if '"reserved"' not in text]
    # never a credit and never zero: the reserved worst case stays spent
    assert line["status"] == "usage_unreadable" and line["cost_usd"] > 0
    assert caught.value.result.cost_usd == line["cost_usd"]


def test_an_effort_per_thinker_wins_over_the_call_and_changes_only_its_identity(tmp_path):
    ok = message('{"verdict": "confirmed", "confidence": 0.8}')
    gateway, server, _, _ = make(tmp_path, claude=[ok, ok], claude_models={"judge.finding": "claude-opus-5-5"},
                                 claude_efforts={"judge.finding": "xhigh"})
    ask(gateway, effort="low", max_tokens=4000)  # judge.finding names low in its call: the config wins
    gateway.claude(purpose="adr.retro", system="", user="u", schema=SCHEMA, fake=fail_fake, effort="low")
    judged, other = server.body(0), server.body(1)
    assert (judged["model"], judged["output_config"]["effort"], judged["max_tokens"]) == ("claude-opus-5-5", "xhigh", 32000)
    assert (other["model"], other["output_config"]["effort"], other["max_tokens"]) == ("claude-haiku-5-5", "low", 2000)
    assert gateway.identity_for("judge.finding") == "live:claude-opus-5-5:xhigh:jev-latest"
    assert gateway.identity_for("triage.finding") == "live:claude-haiku-5-5:default:jev-latest"
    assert gateway.identity() == "live:claude-haiku-5-5:default:jev-latest:judge.finding=claude-opus-5-5/xhigh"
    # the answer is priced with the model of the thinker
    assert read_entries(tmp_path / "usage.jsonl")[0]["cost_usd"] == pytest.approx((120 * 4.00 + 30 * 20.00) / 1_000_000)


def test_the_effort_per_thinker_comes_from_the_config(tmp_path, monkeypatch):
    from checky.config import config_dir, load_yaml

    models = load_yaml(config_dir() / "models.yaml")
    # the file in the repository: the box line and the quick chat answer wait for no one (docs/adr/0305, 0310)
    assert models["claude_efforts"] == {"box.explain": "low", "chat.quick": "low"}
    models["claude_efforts"] = {"judge.finding": "xhigh", "adr.retro": None}
    (tmp_path / "models.yaml").write_text(json.dumps(models))
    monkeypatch.setenv("CHECKY_CONFIG", str(tmp_path))
    settings = LiveSettings.from_env({"CHECKY_CLAUDE_EFFORT": "low"})
    assert settings.claude_efforts == {"judge.finding": "xhigh"}
    assert settings.claude_effort_for("judge.finding", "low") == "xhigh"
    assert settings.claude_effort_for("adr.retro", "medium") == "medium" and settings.claude_effort_for("adr.retro") == "low"


def test_an_abandoned_reservation_becomes_a_line_of_its_own_day(tmp_path):
    # a process stopped while its request was open left this reservation behind, yesterday
    yesterday = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    fresh = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    (tmp_path / "usage.jsonl.open").write_text(
        json.dumps({"id": "old", "timestamp": yesterday, "provider": "anthropic", "model": "m", "purpose": "p",
                    "cost_usd": 0.7}) + "\n"
        + json.dumps({"id": "new", "timestamp": fresh, "provider": "anthropic", "model": "m", "purpose": "p",
                      "cost_usd": 0.1}) + "\n")
    log = UsageLog(tmp_path / "usage.jsonl", {"anthropic": 50.0, "typesafe": 10.0}, {"anthropic": 0.5})
    log.reserve("anthropic", "m", "p", 0.3)  # today: 0.1 open + 0.3 fit under 0.5; yesterday's 0.7 does not count
    lines = read_entries(tmp_path / "usage.jsonl")
    assert lines == [{"timestamp": yesterday, "provider": "anthropic", "model": "m", "purpose": "p", "cost_usd": 0.7,
                      "status": "abandoned", "reservation": "old"}]
    assert "old" not in {r["id"] for r in log.open_reservations()} and len(log.open_reservations()) == 2
    assert log.spent("anthropic") == pytest.approx(1.1)  # the overall limit still counts its worst case
    assert log.spent_today("anthropic") == pytest.approx(0.4)


def test_sigterm_lets_an_open_request_settle(tmp_path):
    # the dashboard stops a slow question with SIGTERM: the finally of the open request must still run
    script = tmp_path / "stop.py"
    script.write_text(
        "import sys, time\n"
        "from checky.cli import _main\n"
        "_main()\n"
        "try:\n"
        "    print('ready', flush=True)\n"
        "    time.sleep(30)\n"
        "finally:\n"
        f"    open({str(tmp_path / 'settled')!r}, 'w').write('yes')\n")
    proc = subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, text=True,
                            env={**os.environ, "CHECKY_ENV_FILE": "/nonexistent"})
    assert proc.stdout.readline().strip() == "ready"
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=10) == 128 + signal.SIGTERM
    assert (tmp_path / "settled").read_text() == "yes"


def test_a_reservation_is_counted_once_also_after_a_stop_or_a_late_answer(tmp_path):
    old = (datetime.now(UTC) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    reservation = {"id": "r1", "timestamp": old, "provider": "anthropic", "model": "m", "purpose": "p", "cost_usd": 0.7}
    log_path = tmp_path / "usage.jsonl"
    # a stop came after the abandoned line was written and before the reservation was dropped
    log_path.write_text(json.dumps({**{k: v for k, v in reservation.items() if k != "id"}, "status": "abandoned",
                                    "reservation": "r1"}) + "\n")
    (tmp_path / "usage.jsonl.open").write_text(json.dumps(reservation) + "\n")
    log = UsageLog(log_path, {"anthropic": 50.0, "typesafe": 10.0})
    assert log.spent("anthropic") == pytest.approx(0.7)
    log.reserve("anthropic", "m", "p", 0.1)
    assert len(read_entries(log_path)) == 1 and log.spent("anthropic") == pytest.approx(0.8)
    # the request was not dead: it answers late and settles with its real cost, which replaces the worst case
    log.settle("r1", {"timestamp": old, "provider": "anthropic", "model": "m", "purpose": "p", "cost_usd": 0.05,
                      "status": "end_turn"})
    assert [e["status"] for e in read_entries(log_path)] == ["end_turn"]
    assert log.spent("anthropic") == pytest.approx(0.15)


def test_jev_waits_no_longer_than_the_cap_whatever_the_service_asks(tmp_path):
    from checky.llm.live import MAX_WAIT_SECONDS
    slept: list[float] = []
    calls = iter([httpx.Response(429, headers={"retry-after": "3601"}), httpx.Response(429, headers={"retry-after": "3601"})])
    settings = LiveSettings(typesafe_key="k", usage_log=tmp_path / "usage.jsonl", budgets_usd={"anthropic": 1.0, "typesafe": 1.0})
    gateway = LiveGateway(settings, jev_transport=httpx.MockTransport(lambda request: next(calls, httpx.Response(500))),
                          sleep=slept.append)
    gateway._jev_send(b"{}")
    assert slept and max(slept) <= MAX_WAIT_SECONDS


# ---- requests to the decision model sent ahead ----

class _Run:
    """What BoundModels needs of a run: the thinker, the counters and the hook for an answer that came in."""

    def __init__(self, budget: int = 0):
        self.thinker = type("T", (), {"id": "triage.finding", "token_budget": lambda self, ctx: budget})()
        self.input_tokens = self.output_tokens = 0
        self.cost_usd = 0.0
        self.calls: list[tuple[str, float]] = []
        self.on_call = lambda kind, result, seconds: self.calls.append((kind, seconds))

    def add_usage(self, result):
        self.input_tokens += result.input_tokens
        self.output_tokens += result.output_tokens
        self.cost_usd += result.cost_usd


class _SlowServer:
    """Answers every request after a pause and counts how many are open at the same time."""

    def __init__(self, refuse: str = ""):
        self.lock, self.open, self.most, self.requests, self.refuse = threading.Lock(), 0, 0, 0, refuse

    def __call__(self, request):
        with self.lock:
            self.requests += 1
            self.open += 1
            self.most = max(self.most, self.open)
        time.sleep(0.05)
        with self.lock:
            self.open -= 1
        if self.refuse and self.refuse in request.content.decode():
            return httpx.Response(422, text="no")
        return jev_ok()


def _bound(tmp_path, server, budget: int = 0):
    settings = LiveSettings(anthropic_key=CLAUDE_KEY, typesafe_key=JEV_KEY, usage_log=tmp_path / "usage.jsonl",
                            budgets_usd={"anthropic": 50.0, "typesafe": 10.0}, prices=load_prices({}))
    run = _Run(budget)
    return BoundModels(LiveGateway(settings, jev_transport=httpx.MockTransport(server)), run), run


def test_requests_sent_ahead_are_open_at_the_same_time_and_answered_in_the_order_of_the_calls(tmp_path):
    server = _SlowServer()
    models, run = _bound(tmp_path, server)
    states = [{"finding": f"finding {i}"} for i in range(12)]
    models.jev_ahead([(state, QUESTIONS) for state in states])
    assert server.requests == 12 and 1 < server.most <= JEV_PARALLEL
    assert run.input_tokens == 0  # nothing counts before the thinker asks
    for i, state in enumerate(states, start=1):
        assert models.jev(state=state, questions=QUESTIONS, fake=fail_fake).data == ANSWERS
        assert run.input_tokens == 150 * i
    assert server.requests == 12  # no request went out twice
    assert len(run.calls) == 12 and all(kind == "decision_model" and seconds >= 0.05 for kind, seconds in run.calls)
    lines = [json.loads(line) for line in (tmp_path / "usage.jsonl").read_text().splitlines()]
    assert len(lines) == 12 and not (tmp_path / "usage.jsonl.open").exists()  # every reservation is settled


def test_a_request_sent_ahead_fails_where_the_thinker_asks_for_it(tmp_path):
    models, _ = _bound(tmp_path, _SlowServer(refuse="finding 1"))
    states = [{"finding": f"finding {i}"} for i in range(3)]
    models.jev_ahead([(state, QUESTIONS) for state in states])
    assert models.jev(state=states[0], questions=QUESTIONS, fake=fail_fake).data == ANSWERS
    with pytest.raises(ModelRefused):
        models.jev(state=states[1], questions=QUESTIONS, fake=fail_fake)
    assert models.jev(state=states[2], questions=QUESTIONS, fake=fail_fake).data == ANSWERS  # the others are not lost


def test_the_token_budget_still_stops_the_run_at_the_same_call(tmp_path):
    server = _SlowServer()
    models, _ = _bound(tmp_path, server, budget=300)
    states = [{"finding": f"finding {i}"} for i in range(4)]
    models.jev_ahead([(state, QUESTIONS) for state in states])
    models.jev(state=states[0], questions=QUESTIONS, fake=fail_fake)
    models.jev(state=states[1], questions=QUESTIONS, fake=fail_fake)
    with pytest.raises(BudgetExceeded):  # 300 tokens are used, as when the requests go out one by one
        models.jev(state=states[2], questions=QUESTIONS, fake=fail_fake)


def test_the_number_of_open_requests_is_a_setting(tmp_path, monkeypatch):
    states = [{"finding": f"finding {i}"} for i in range(12)]
    monkeypatch.setenv("CHECKY_JEV_PARALLEL", "3")
    server = _SlowServer()
    _bound(tmp_path / "narrow", server)[0].jev_ahead([(state, QUESTIONS) for state in states])
    assert server.requests == 12 and 1 < server.most <= 3
    monkeypatch.setenv("CHECKY_JEV_PARALLEL", "1")  # one after the other: nothing goes out ahead
    server = _SlowServer()
    _bound(tmp_path / "one", server)[0].jev_ahead([(state, QUESTIONS) for state in states])
    assert server.requests == 0
    monkeypatch.setenv("CHECKY_JEV_PARALLEL", "many")
    with pytest.raises(ValueError, match="CHECKY_JEV_PARALLEL"):
        _bound(tmp_path / "bad", _SlowServer())[0].jev_ahead([(state, QUESTIONS) for state in states])


def test_nothing_is_sent_ahead_without_live_models():
    run = _Run()
    models = BoundModels(FakeGateway(), run)
    models.jev_ahead([({"finding": "a"}, QUESTIONS), ({"finding": "b"}, QUESTIONS)])
    assert models._ahead == {}
