"""The live model gateway: Claude through the Anthropic SDK, Jev through HTTP, both under a spending limit.

Every request reserves its worst-case cost in the usage log before it is sent and writes one
line with the real cost afterwards (see ``usage.py``). A request is never sent twice under one
reservation: the SDK client makes no retries of its own, and every retry here is a new request
with a new reservation. A request whose outcome nobody knows (a timeout, an answer without
readable usage) keeps its worst case as spent. Keys come from the environment and never reach
a log line or an exception text.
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

from checky.llm.gateway import (
    ModelError,
    ModelGateway,
    ModelRefused,
    ModelResult,
    ModelUnavailable,
    check_answers,
)
from checky.llm.schema import validate
from checky.llm.usage import (
    DEFAULT_CLAUDE_MODEL,
    Price,
    UsageLog,
    budgets,
    budgets_per_day,
    claude_efforts,
    claude_models,
    load_prices,
    now_iso,
    price_for,
    usage_log_path,
)

DEFAULT_JEV_MODEL = "jev-latest"
DEFAULT_JEV_PATH = "/v1/systemone"
REQUEST_TIMEOUT_SECONDS = 120.0
FRAMING_TOKENS = 1000  # allowance for what the service adds around a prompt
JEV_ATTEMPTS = 3  # tries when Jev answers 429, 529 or 5xx
CLAUDE_ATTEMPTS = 3  # tries of one Claude request when the service does not answer it
REFUSED_STATUS = (400, 413, 422)  # this request is not usable. Every other error means the service is not usable
RETRY_STATUS = (408, 409, 429)  # and every 5xx: the service may answer the same request a moment later
MAX_WAIT_SECONDS = 60.0
# At these efforts the model thinks long, and thinking counts as output. A request gets this much room
# for its output and this much time, whatever the thinker asked for (docs/adr/0226).
DEEP_EFFORTS = frozenset(("xhigh", "max"))
DEEP_MAX_TOKENS = 32000
DEEP_TIMEOUT_SECONDS = 900.0


class _TryAgain(ModelUnavailable):
    """The service did not answer this request. ``wait`` is what it asked for in ``retry-after``, if anything."""

    def __init__(self, message: str, wait: float | None = None):
        super().__init__(message)
        self.wait = wait


@dataclass
class LiveSettings:
    anthropic_key: str = ""
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_bearer: bool = False  # send the key as auth token, for a proxy
    claude_model: str = DEFAULT_CLAUDE_MODEL  # for every thinker without an entry in claude_models
    claude_models: dict[str, str] = field(default_factory=dict)  # thinker id -> Claude model
    claude_effort: str = ""
    claude_efforts: dict[str, str] = field(default_factory=dict)  # thinker id -> effort, wins over the call
    typesafe_key: str = ""
    typesafe_base_url: str = "https://api.typesafe.ai"
    jev_path: str = DEFAULT_JEV_PATH
    jev_model: str = DEFAULT_JEV_MODEL
    usage_log: Path = Path("llm-usage.jsonl")
    budgets_usd: dict[str, float] = field(default_factory=dict)
    per_day_usd: dict[str, float] = field(default_factory=dict)
    prices: dict[str, dict[str, Price]] = field(default_factory=dict)

    def claude_model_for(self, purpose: str) -> str:
        """The Claude model of one thinker (``purpose`` is its id)."""
        return self.claude_models.get(purpose) or self.claude_model

    def claude_effort_for(self, purpose: str, own: str | None = None) -> str:
        """The effort of one thinker: its line in ``claude_efforts``, else the effort of its call, else the default."""
        return self.claude_efforts.get(purpose) or own or self.claude_effort

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> LiveSettings:
        default_model, per_thinker = claude_models(env)
        return cls(
            anthropic_key=env.get("ANTHROPIC_API_KEY", ""),
            anthropic_base_url=env.get("ANTHROPIC_BASE_URL") or "https://api.anthropic.com",
            anthropic_bearer=env.get("CHECKY_ANTHROPIC_AUTH", "").lower() == "bearer",
            claude_model=default_model,
            claude_models=per_thinker,
            claude_effort=env.get("CHECKY_CLAUDE_EFFORT", ""),
            claude_efforts=claude_efforts(),
            typesafe_key=env.get("TYPESAFE_API_KEY", ""),
            typesafe_base_url=env.get("TYPESAFE_BASE_URL") or "https://api.typesafe.ai",
            jev_path=env.get("CHECKY_JEV_PATH") or DEFAULT_JEV_PATH,
            jev_model=env.get("CHECKY_JEV_MODEL") or DEFAULT_JEV_MODEL,
            usage_log=usage_log_path(env),
            budgets_usd=budgets(env),
            per_day_usd=budgets_per_day(env),
            prices=load_prices(env),
        )


class LiveGateway(ModelGateway):
    mode = "live"

    def __init__(self, settings: LiveSettings, *, anthropic_http_client: httpx2.Client | None = None,
                 jev_transport: httpx.BaseTransport | None = None, sleep: Callable[[float], None] = time.sleep):
        self.settings = settings
        self.log = UsageLog(settings.usage_log, settings.budgets_usd, settings.per_day_usd)
        self._anthropic_http_client, self._jev_transport, self._sleep = anthropic_http_client, jev_transport, sleep
        self._anthropic: anthropic.Anthropic | None = None
        self._jev: httpx.Client | None = None

    def identity(self) -> str:
        """The mode, the default Claude model with its effort, and the Jev model, for example
        "live:claude-haiku-5-5:low:jev-latest". "default" stands for an effort that is not sent.
        A thinker with another Claude model than the default is added: ":judge.finding=claude-sonnet-5-5",
        and with an effort of its own: ":judge.finding=claude-opus-5-5/xhigh".
        Runs and notes use ``identity_for``. This text describes the whole gateway."""
        s = self.settings
        others = sorted(t for t in {*s.claude_models, *s.claude_efforts}
                        if s.claude_model_for(t) != s.claude_model or s.claude_efforts.get(t))
        return self._identity(s.claude_model, s.claude_effort) + "".join(
            f":{t}={s.claude_model_for(t)}" + (f"/{s.claude_efforts[t]}" if s.claude_efforts.get(t) else "") for t in others)

    def identity_for(self, purpose: str) -> str:
        """The same with the Claude model of one thinker, and without the models of the others."""
        s = self.settings
        return self._identity(s.claude_model_for(purpose), s.claude_effort_for(purpose))

    def _identity(self, claude_model: str, effort: str) -> str:
        return f"{self.mode}:{claude_model}:{effort or 'default'}:{self.settings.jev_model}"

    # ---- Claude ----

    def claude(self, *, purpose, system, user, schema, fake, model=None, max_tokens=2000, effort=None):  # noqa: ARG002
        s = self.settings
        if not s.anthropic_key:
            raise ModelUnavailable("ANTHROPIC_API_KEY is not set")
        model = model or s.claude_model_for(purpose)
        effort = s.claude_effort_for(purpose, effort)
        if effort in DEEP_EFFORTS:
            max_tokens = max(max_tokens, DEEP_MAX_TOKENS)
        price = price_for(s.prices, "anthropic", model)
        output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)}}
        if effort:
            output_config["effort"] = effort
        result = ModelResult({}, model=model, provider="anthropic")
        try:
            return self._claude_attempts(purpose, system, user, schema, max_tokens, output_config, price, result)
        except ModelError as err:
            # Whatever ended the call (a refusal, a spending limit before a retry, a service error on a
            # retry): what the attempts so far have cost goes with the exception, so the run counts it.
            if result.input_tokens or result.output_tokens or result.cost_usd:
                err.result = result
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
        """One request, sent again when the service did not answer it. Every try is reserved and logged by itself."""
        for attempt in range(CLAUDE_ATTEMPTS):
            try:
                return self._claude_try(purpose, request, output_config, schema, price, result)
            except _TryAgain as err:
                if attempt + 1 == CLAUDE_ATTEMPTS:
                    raise ModelUnavailable(str(err)) from None
                self._sleep(min(err.wait if err.wait is not None else 2.0**attempt, MAX_WAIT_SECONDS))
        raise AssertionError("not reached")

    def _claude_try(self, purpose: str, request: dict[str, Any], output_config: dict[str, Any],
                    schema: dict[str, Any], price: Price, result: ModelResult) -> anthropic.types.Message:
        """One paid request: reserve, send once, log. Adds tokens and cost to ``result``."""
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
            # Answered, so billed. The reserved amount stays charged until the usage is read and valid.
            entry["cost_usd"] = worst
            usage = _claude_usage(message)
            if usage is None:
                entry["status"] = "usage_unreadable"
                result.cost_usd += worst
                raise ModelRefused("anthropic answered without readable usage")
            tokens_in, tokens_out, cache_read, cache_write = usage
            entry.update(input_tokens=tokens_in + cache_read + cache_write, output_tokens=tokens_out,
                         cost_usd=price.cost(tokens_in, tokens_out, cache_read, cache_write),
                         cache_read_tokens=cache_read, cache_write_tokens=cache_write,
                         status=message.stop_reason or "no_stop_reason")  # "unknown" means: counted with the worst case
            result.input_tokens += entry["input_tokens"]
            result.output_tokens += entry["output_tokens"]
            result.cost_usd += entry["cost_usd"]
            return message
        except anthropic.APIStatusError as err:  # answered with an error: not billed
            entry["status"] = f"http_{err.status_code}"
            text = self._scrub(f"anthropic answered HTTP {err.status_code}: {err.message}")[:400]
            if err.status_code in REFUSED_STATUS:
                raise ModelRefused(text) from None
            if err.status_code in RETRY_STATUS or err.status_code >= 500:
                retry_after = err.response.headers.get("retry-after", "")
                raise _TryAgain(text, float(retry_after) if retry_after.isdigit() else None) from None
            raise ModelUnavailable(text) from None
        except anthropic.APIConnectionError as err:
            if not isinstance(err.__cause__, httpx2.ConnectError | httpx2.ConnectTimeout):
                # The request went out and no answer came back. It may have been processed: its worst case
                # stays spent, in the log and in the run. A retry is a new request with a new reservation.
                entry["cost_usd"] = worst
                result.cost_usd += worst
            entry["status"] = "no_connection" if entry["cost_usd"] == 0 else "unknown"
            raise _TryAgain(f"anthropic could not be reached: {type(err).__name__}") from None
        except ModelError:
            raise
        except BaseException:
            entry["cost_usd"] = worst  # interrupted while the request was open: count the worst case
            raise
        finally:
            entry["seconds"] = round(time.monotonic() - started, 3)
            self.log.settle(reservation, entry)

    def _anthropic_client(self) -> anthropic.Anthropic:
        if self._anthropic is None:
            s = self.settings
            credential = {"auth_token": s.anthropic_key} if s.anthropic_bearer else {"api_key": s.anthropic_key}
            # max_retries=0: the SDK must not send a request again by itself. After a read timeout the first
            # request may have been processed, and a silent second one would be paid for without a reservation.
            self._anthropic = anthropic.Anthropic(**credential, base_url=s.anthropic_base_url,
                                                  timeout=REQUEST_TIMEOUT_SECONDS, max_retries=0,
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
                tokens_in, tokens_out = usage["input_tokens"], usage["output_tokens"]
                # a count is a whole number of zero or more: "-1000" would be a credit against the limit
                if any(isinstance(c, bool) or not isinstance(c, int) or c < 0 for c in (tokens_in, tokens_out)):
                    raise ValueError("token counts are no whole numbers of zero or more")
            except (ValueError, KeyError, TypeError):
                entry["cost_usd"] = worst  # answered, but the usage is unreadable: count the worst case
                entry["status"] = "usage_unreadable"
                raise ModelRefused("typesafe answered without readable usage",
                                   ModelResult({}, model=s.jev_model, cost_usd=worst, provider="typesafe")) from None
            entry.update(input_tokens=tokens_in, output_tokens=tokens_out, cost_usd=price.cost(tokens_in, tokens_out),
                         status="ok")
        except httpx.TransportError as err:
            lost = None
            if not isinstance(err, httpx.ConnectError | httpx.ConnectTimeout):
                entry["cost_usd"] = worst  # the request may have been processed: count the worst case
                lost = ModelResult({}, model=s.jev_model, cost_usd=worst, provider="typesafe")
            entry["status"] = "no_connection" if entry["cost_usd"] == 0 else "unknown"
            raise ModelUnavailable(f"typesafe could not be reached: {type(err).__name__}", lost) from None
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
        if problem := check_answers(questions, answers):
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
                # capped like the Claude path, so one reservation never stays open near OPEN_FOR_SECONDS
                self._sleep(min(float(retry_after) if retry_after.isdigit() else 2.0**attempt, MAX_WAIT_SECONDS))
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
    # The client waits REQUEST_TIMEOUT_SECONDS. A deep effort gets more time for this one request.
    more = {"timeout": DEEP_TIMEOUT_SECONDS} if output_config.get("effort") in DEEP_EFFORTS else {}
    try:
        return client.messages.create(**request, output_config=output_config, **more)
    except anthropic.BadRequestError as err:
        if "output_config" not in str(err):
            raise
    user = request["messages"][0]["content"]
    in_prompt = (f"{user}\n\nAnswer with one JSON object and no other text. It must match this JSON schema:\n"
                 f"{json.dumps(schema, sort_keys=True)}")
    return client.messages.create(**{**request, "messages": [{"role": "user", "content": in_prompt}]}, **more)


def _claude_usage(message: Any) -> tuple[int, int, int, int] | None:
    """Input, output, cache-read and cache-write tokens of an answer, or None when they cannot be trusted."""
    usage = getattr(message, "usage", None)
    counts = [getattr(usage, name, None) for name in ("input_tokens", "output_tokens")]
    counts += [getattr(usage, name, None) or 0 for name in ("cache_read_input_tokens", "cache_creation_input_tokens")]
    if any(isinstance(c, bool) or not isinstance(c, int) or c < 0 for c in counts):
        return None
    return counts[0], counts[1], counts[2], counts[3]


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


def build_live() -> LiveGateway:
    return LiveGateway(LiveSettings.from_env())
