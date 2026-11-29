"""BoundModels.together: live requests of one run overlap, their outcomes come back in order, usage adds up."""

import threading
import time

import pytest

from checky.llm.gateway import ModelRefused, ModelResult
from checky.runner.manifest import BoundModels


class Thinker:
    id = "judge.finding"

    def token_budget(self, ctx):
        return None


class Ctx:
    def __init__(self):
        self.thinker = Thinker()
        self.input_tokens = self.output_tokens = 0
        self.cost_usd = 0.0
        self.models_used = set()
        self.calls = []
        self.on_call = lambda kind, result, seconds: self.calls.append(kind)

    def add_usage(self, result):
        self.input_tokens += result.input_tokens
        self.output_tokens += result.output_tokens
        self.cost_usd += result.cost_usd


class Gateway:
    mode = "live"

    def __init__(self):
        self.open = self.most = 0
        self.lock = threading.Lock()

    def identity_for(self, thinker_id):
        return {"mode": "live"}

    def claude(self, *, purpose, system, user, schema, fake, model=None, max_tokens=2000, effort=None):
        with self.lock:
            self.open += 1
            self.most = max(self.most, self.open)
        time.sleep(0.05)
        with self.lock:
            self.open -= 1
        if user == "refuse":
            raise ModelRefused("no")
        return ModelResult({"echo": user}, model="m", provider="anthropic", input_tokens=10, output_tokens=1,
                           cost_usd=0.5)


def test_live_requests_overlap_and_come_back_in_order(monkeypatch):
    monkeypatch.setenv("CHECKY_LLM_CACHE", "off")
    monkeypatch.setenv("CHECKY_CLAUDE_PARALLEL", "4")
    gateway, ctx = Gateway(), Ctx()
    models = BoundModels(gateway, ctx)
    users = ["a", "b", "refuse", "c", "d", "e"]
    asks = [lambda u=u: models.claude(system="s", user=u, schema={}, fake=dict) for u in users]
    started = time.monotonic()
    out = []
    for answered in models.together(asks):
        try:
            out.append(answered().data["echo"])
        except ModelRefused:
            out.append("refused")
    assert out == ["a", "b", "refused", "c", "d", "e"]
    assert gateway.most == 4
    assert time.monotonic() - started < 0.05 * len(users)  # one after the other would take 0.30 s
    assert ctx.input_tokens == 50 and ctx.cost_usd == pytest.approx(2.5) and len(ctx.calls) == 5


def test_without_live_models_the_asks_run_when_read(monkeypatch):
    monkeypatch.setenv("CHECKY_LLM_CACHE", "off")
    gateway, ctx = Gateway(), Ctx()
    gateway.mode = "fake"
    models = BoundModels(gateway, ctx)
    seen = []
    asks = [lambda n=n: seen.append(n) or n for n in range(3)]
    for n, answered in enumerate(models.together(asks)):
        assert seen == list(range(n))
        assert answered() == n
