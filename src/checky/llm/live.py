"""The live model gateway: Claude through the Anthropic SDK, Jev through HTTP, both under a spending limit.

Every call reserves its worst-case cost in the usage log before it is sent and writes one
line with the real cost afterwards (see ``usage.py``). Keys come from the environment and
never reach a log line or an exception text.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import anthropic
import httpx
import httpx2

from checky.llm.gateway import ModelGateway, ModelRefused, ModelResult, ModelUnavailable
from checky.llm.schema import validate
from checky.llm.usage import Price, UsageLog, budgets, load_prices, now_iso, price_for, usage_log_path

DEFAULT_CLAUDE_MODEL = "claude-haiku-5-5"
DEFAULT_JEV_MODEL = "jev-latest"
DEFAULT_JEV_PATH = "/v1/systemone"
REQUEST_TIMEOUT_SECONDS = 120.0
FRAMING_TOKENS = 1000  # allowance for what the service adds around a prompt
JEV_ATTEMPTS = 3  # tries when Jev answers 429, 529 or 5xx
REFUSED_STATUS = (400, 413, 422)  # this request is not usable. Every other error means the service is not usable


@dataclass
class LiveSettings:
    anthropic_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_bearer: bool = False  # send the key as auth token, for a proxy
    claude_model: str = DEFAULT_CLAUDE_MODEL
    claude_effort: str = ""
    typesafe_key: str = ""
    typesafe_base_url: str = "https://api.typesafe.ai"
    jev_path: str = DEFAULT_JEV_PATH
    jev_model: str = DEFAULT_JEV_MODEL
    usage_log: Path = Path("llm-usage.jsonl")
    budgets_usd: dict[str, float] = field(default_factory=dict)
    prices: dict[str, dict[str, Price]] = field(default_factory=dict)

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> LiveSettings:
        return cls(
            anthropic_key=env.get("ANTHROPIC_API_KEY", ""),
            anthropic_base_url=env.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com",
            anthropic_bearer=env.get("CHECKY_ANTHROPIC_AUTH", "").lower() == "bearer",
            claude_model=env.get("CHECKY_CLAUDE_MODEL") or DEFAULT_CLAUDE_MODEL,
            claude_effort=env.get("CHECKY_CLAUDE_EFFORT", ""),
            typesafe_key=env.get("TYPESAFE_API_KEY", ""),
            typesafe_base_url=env.get("TYPESAFE_BASE_URL") or "https://api.typesafe.ai",
            jev_path=env.get("CHECKY_JEV_PATH") or DEFAULT_JEV_PATH,
            jev_model=env.get("CHECKY_JEV_MODEL") or DEFAULT_JEV_MODEL,
            usage_log=usage_log_path(env),
            budgets_usd=budgets(env),
            prices=load_prices(env),
        )


class LiveGateway(ModelGateway):
    mode = "live"

    def __init__(self, settings: LiveSettings, *, anthropic_http_client: httpx2.Client | None = None,
                 jev_transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep):
        self.settings = settings
        self.log = UsageLog(settings.usage_log, settings.budgets_usd)
        self._anthropic_http_client, self._jev_transport, self._sleep = anthropic_http_client, jev_transport, sleep
        self._anthropic: anthropic.Anthropic | None = None
        self._jev: httpx.Client | None = None

    def identity(self) -> str:
        """The mode, the Claude model with its effort, and the Jev model, for example
        "live:claude-haiku-5-5:low:jev-latest". "default" stands for an effort that is not sent."""
        s = self.settings
        return f"{self.mode}:{s.claude_model}:{s.claude_effort or 'default'}:{s.jev_model}"

    # ---- Claude ----

    def claude(self, *, purpose, system, user, schema, fake, model=None, max_tokens=2000, effort=None):  # noqa: ARG002
        s = self.settings
        if not s.anthropic_key:
            raise ModelUnavailable("ANTHROPIC_API_KEY is not set")
        model = model or s.claude_model
        effort = effort or s.claude_effort
        price = price_for(s.prices, "anthropic", model)
        output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)}}
        if effort:
            output_config["effort"] = effort
        result = ModelResult({}, model=model, provider="anthropic")
        try:
            return self._claude_attempts(purpose, system, user, schema, max_tokens, output_config, price, result)
        except ModelRefused as err:
            if result.input_tokens or result.output_tokens or result.cost_usd:
                err.result = result  # what the attempts so far have cost: the run counts it
            raise

    def _claude_attempts(self, purpose: str, system: str, user: str, schema: dict[str, Any], max_tokens: int,
                         output_config: dict[str, Any], price: Price, result: ModelResult) -> ModelResult:
        """The request and one retry when the answer is not valid JSON for the schema."""
        model, problem = result.model, ""
        for _attempt in range(2):
            prompt = user
            if problem:
                prompt += f"\n\nYour previous answer was not accepted: {problem}. Answer again with JSON that matches the schema."
            request: dict[str, Any] = {"model": model, "max_tokens": max_tokens,
                                       "messages": [{"role": "user", "content": prompt}]}
            if system:
                request["system"] = system
            message = self._claude_call(purpose, request, output_config, schema, price, result)
            if message.stop_reason == "refusal":
                category = getattr(getattr(message, "stop_details", None), "category", None)
                raise ModelRefused(f"{model} refused the request" + (f" (category {category})" if category else ""))
            if message.stop_reason == "max_tokens":
                raise ModelRefused(f"{model} stopped at max_tokens={max_tokens} before the answer was complete. "
                                   "Thinking counts as output: raise max_tokens or lower the effort")
            text = "".join(block.text for block in message.content if block.type == "text")
            data, problem = _parse_json(text)
            problem = problem or validate(data, schema) or ""
            if not problem:
                result.data = data
                return result
        raise ModelRefused(f"{model} gave no valid JSON for the schema after one retry: {problem}")

    def _claude_call(self, purpose: str, request: dict[str, Any], output_config: dict[str, Any],
                     schema: dict[str, Any], price: Price, result: ModelResult) -> anthropic.types.Message:
        """One paid request: reserve, send, log. Adds tokens and cost to ``result``."""
        client, model = self._anthropic_client(), request["model"]
        prompt_bytes = len(json.dumps([request, output_config]).encode())
        worst = price.cost(prompt_bytes + FRAMING_TOKENS, request["max_tokens"])  # a token is at least one byte
        reservation = self.log.reserve("anthropic", model, purpose, worst)
        entry = {"timestamp": now_iso(), "provider": "anthropic", "model": model, "purpose": purpose,
                 "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "cache_read_tokens": 0,
                 "cache_write_tokens": 0, "status": "unknown", "seconds": 0.0}
        started = time.monotonic()
        try:
            message = _claude_send(client, request, output_config, schema)
        except anthropic.APIStatusError as err:  # answered with an error: not billed
            entry["status"] = f"http_{err.status_code}"
            error = ModelRefused if err.status_code in REFUSED_STATUS else ModelUnavailable
            raise error(self._scrub(f"anthropic answered HTTP {err.status_code}: {err.message}")[:400]) from None
        except anthropic.APIConnectionError as err:
            if not isinstance(err.__cause__, httpx2.ConnectError | httpx2.ConnectTimeout):
                entry["cost_usd"] = worst  # the request may have been processed: count the worst case
            entry["status"] = "no_connection" if entry["cost_usd"] == 0 else "unknown"
            raise ModelUnavailable(f"anthropic could not be reached: {type(err).__name__}") from None
        except BaseException:
            entry["cost_usd"] = worst  # interrupted while the request was open: count the worst case
            raise
        else:
            usage = message.usage
            cache_read, cache_write = usage.cache_read_input_tokens or 0, usage.cache_creation_input_tokens or 0
            entry.update(input_tokens=usage.input_tokens + cache_read + cache_write, output_tokens=usage.output_tokens,
                         cost_usd=price.cost(usage.input_tokens, usage.output_tokens, cache_read, cache_write),
                         cache_read_tokens=cache_read, cache_write_tokens=cache_write,
                         status=message.stop_reason or "unknown")
            result.input_tokens += entry["input_tokens"]
            result.output_tokens += entry["output_tokens"]
            result.cost_usd += entry["cost_usd"]
            return message
        finally:
            entry["seconds"] = round(time.monotonic() - started, 3)
            self.log.settle(reservation, entry)

    def _anthropic_client(self) -> anthropic.Anthropic:
        if self._anthropic is None:
            s = self.settings
            credential = {"auth_token": s.anthropic_key} if s.anthropic_bearer else {"api_key": s.anthropic_key}
            self._anthropic = anthropic.Anthropic(**credential, base_url=s.anthropic_base_url,
                                                  timeout=REQUEST_TIMEOUT_SECONDS,
                                                  http_client=self._anthropic_http_client)
        return self._anthropic

    # ---- Jev ----

    def jev(self, *, purpose, state, questions, fake):  # noqa: ARG002
        s = self.settings
        if not s.typesafe_key:
            raise ModelUnavailable("TYPESAFE_API_KEY is not set")
        price = price_for(s.prices, "typesafe", s.jev_model)
        body = json.dumps({"model": s.jev_model, "state": state, "questions": questions}).encode()
        worst = price.cost(len(body) + FRAMING_TOKENS, 0)  # a token is at least one byte
        reservation = self.log.reserve("typesafe", s.jev_model, purpose, worst)
        entry = {"timestamp": now_iso(), "provider": "typesafe", "model": s.jev_model, "purpose": purpose,
                 "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "cache_read_tokens": 0,
                 "cache_write_tokens": 0, "status": "unknown", "seconds": 0.0}
        started = time.monotonic()
        try:
            response = self._jev_send(body)
            if response.status_code != 200:  # answered with an error: not billed
                entry["status"] = f"http_{response.status_code}"
                error = ModelRefused if response.status_code in REFUSED_STATUS else ModelUnavailable
                raise error(self._scrub(f"typesafe answered HTTP {response.status_code}: {response.text}")[:400])
            try:
                answer = response.json()
                usage = answer["usage"]
                tokens_in, tokens_out = int(usage["input_tokens"]), int(usage["output_tokens"])
            except (ValueError, KeyError, TypeError):
                entry["cost_usd"] = worst  # answered, but the usage is unreadable: count the worst case
                raise ModelRefused("typesafe answered without readable usage",
                                   ModelResult({}, model=s.jev_model, cost_usd=worst, provider="typesafe")) from None
            entry.update(input_tokens=tokens_in, output_tokens=tokens_out, cost_usd=price.cost(tokens_in, tokens_out),
                         status="ok")
        except httpx.TransportError as err:
            if not isinstance(err, httpx.ConnectError | httpx.ConnectTimeout):
                entry["cost_usd"] = worst  # the request may have been processed: count the worst case
            entry["status"] = "no_connection" if entry["cost_usd"] == 0 else "unknown"
            raise ModelUnavailable(f"typesafe could not be reached: {type(err).__name__}") from None
        except (ModelRefused, ModelUnavailable):
            raise
        except BaseException:
            entry["cost_usd"] = worst  # interrupted while the request was open: count the worst case
            raise
        finally:
            entry["seconds"] = round(time.monotonic() - started, 3)
            self.log.settle(reservation, entry)
        answers = answer.get("answers")
        result = ModelResult({}, model=str(answer.get("model") or s.jev_model), input_tokens=tokens_in,
                             output_tokens=tokens_out, cost_usd=entry["cost_usd"], provider="typesafe")
        if problem := _check_answers(questions, answers):
            raise ModelRefused(f"typesafe gave no usable answer: {problem}", result)  # billed all the same
        result.data = answers
        return result

    def _jev_send(self, body: bytes) -> httpx.Response:
        """POST the request. Rate limits and server errors are tried again, they are not billed."""
        s = self.settings
        if self._jev is None:
            self._jev = httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS, transport=self._jev_transport)
        url = s.typesafe_base_url.rstrip("/") + s.jev_path
        headers = {"Authorization": f"Bearer {s.typesafe_key}", "Content-Type": "application/json"}
        for attempt in range(JEV_ATTEMPTS):
            response = self._jev.post(url, content=body, headers=headers)
            if response.status_code != 429 and response.status_code < 500:
                break
            if attempt + 1 < JEV_ATTEMPTS:
                retry_after = response.headers.get("retry-after", "")
                self._sleep(float(retry_after) if retry_after.isdigit() else 2.0**attempt)
        return response

    def _scrub(self, text: str) -> str:
        """Remove the keys from a text, in case a service echoes one."""
        for key in (self.settings.anthropic_key, self.settings.typesafe_key):
            if key:
                text = text.replace(key, "***")
        return text


def _claude_send(client: anthropic.Anthropic, request: dict[str, Any], output_config: dict[str, Any],
                 schema: dict[str, Any]) -> anthropic.types.Message:
    """Send with the schema as output format. An endpoint that rejects ``output_config`` gets the schema in the prompt."""
    try:
        return client.messages.create(**request, output_config=output_config)
    except anthropic.BadRequestError as err:
        if "output_config" not in str(err):
            raise
    user = request["messages"][0]["content"]
    in_prompt = (f"{user}\n\nAnswer with one JSON object and no other text. It must match this JSON schema:\n"
                 f"{json.dumps(schema, sort_keys=True)}")
    return client.messages.create(**{**request, "messages": [{"role": "user", "content": in_prompt}]})


def _parse_json(text: str) -> tuple[Any, str]:
    """The JSON value in a model answer and a problem text. Tolerates text around one JSON object."""
    try:
        return json.loads(text), ""
    except ValueError:
        pass
    start, end = text.find("{"), text.rfind("}")
    if 0 <= start < end:
        try:
            return json.loads(text[start:end + 1]), ""
        except ValueError:
            pass
    return None, "the answer is not JSON"


def _check_answers(questions: dict[str, dict[str, Any]], answers: Any) -> str | None:
    """Every question needs an answer of its type: noul, or choice or score with a confidence."""
    if not isinstance(answers, dict):
        return "no answers"
    for name in sorted(questions):
        kind, answer = questions[name].get("type"), answers.get(name)
        if not isinstance(answer, dict):
            return f"no answer for {name}"
        needed = ("noul",) if kind == "noul" else (kind, "confidence")
        for key in needed:
            value = answer.get(key)
            if key == "choice":
                criteria = questions[name].get("criteria")
                if not isinstance(value, str) or (isinstance(criteria, dict) and value not in criteria):
                    return f"{name}.choice is not one of the options"
            elif isinstance(value, bool) or not isinstance(value, int | float):
                return f"{name}.{key} is not a number"
    return None


def build_live() -> LiveGateway:
    return LiveGateway(LiveSettings.from_env())
