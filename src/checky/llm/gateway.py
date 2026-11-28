"""The one door to paid models. Thinkers call ``ctx.models``, never an SDK.

Three modes (env CHECKY_LLM_MODE): ``off`` raises ModelUnavailable, ``fake`` returns the
deterministic answer the thinker supplies itself (tests, runs without a key), ``live``
calls the real services and enforces the budget.
"""

from __future__ import annotations

import math
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


class ModelError(RuntimeError):
    """A call that ended without an answer.

    ``result`` holds the model, the tokens and the cost of the attempts that were paid for, or that
    count with their worst case because nobody knows whether they were processed. It is None when
    nothing was billed. ``ctx.models`` adds it to the run before the exception goes on.
    """

    def __init__(self, message: str, result: ModelResult | None = None):
        super().__init__(message)
        self.result = result


class ModelUnavailable(ModelError):
    """No model can be called: mode off, no key, or the service is down."""


class BudgetExceeded(ModelError):
    """A spending limit or the token budget of the thinker is reached."""


class ModelRefused(ModelError):
    """The model declined or did not return usable output."""


@dataclass
class ModelResult:
    data: dict[str, Any]
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    provider: str = ""


class ModelGateway:
    """Interface. ``purpose`` is a short label for the usage log, for example "judge.finding"."""

    mode = "off"

    def identity(self) -> str:
        """What answers depend on besides the input: the mode and all models of the gateway."""
        return self.mode

    def identity_for(self, purpose: str) -> str:
        """The identity as far as it affects one thinker (``purpose`` is its id): the mode and the models
        this thinker would get. Part of the input-set hash of its runs and of the input key of its notes.
        So a switch from fake to live, or to another model for this thinker, causes a new run and new
        requests, and another model for another thinker does not."""
        return self.identity()

    def claude(
        self,
        *,
        purpose: str,
        system: str,
        user: str,
        schema: dict[str, Any],
        fake: Callable[[], dict[str, Any]],
        model: str | None = None,
        max_tokens: int = 2000,
        effort: str | None = None,
    ) -> ModelResult:
        """One request to a Claude model that must answer with JSON matching ``schema``."""
        raise ModelUnavailable("models are switched off (CHECKY_LLM_MODE=off)")

    def jev(
        self,
        *,
        purpose: str,
        state: Any,
        questions: dict[str, dict[str, Any]],
        fake: Callable[[], dict[str, dict[str, Any]]],
    ) -> ModelResult:
        """Typed questions to the decision model Jev (TypeSafe System One).

        ``questions`` maps a name to {"type": "noul"|"choice"|"score", "instructions": str, "criteria": ...}.
        ``criteria`` depends on the type and is sent as it is:
        noul: {"true": description, "false": description}.
        choice: {option: description}. The answer is one of the options.
        score: [description of level 0, description of level 1, ...], ordered from low to high.
        ``data`` of the result maps each name to its answer: {"noul": p} | {"choice", "confidence"} |
        {"score", "confidence"}. A score counts the levels from 0. ``check_answers`` states the valid values.
        """
        raise ModelUnavailable("models are switched off (CHECKY_LLM_MODE=off)")


def check_answers(questions: dict[str, dict[str, Any]], answers: Any) -> str | None:
    """Why the answers to typed questions cannot be used, or None.

    Every question needs an answer of its type. A ``noul`` and a ``confidence`` are finite numbers from
    0 to 1. A ``choice`` is one of the options. A ``score`` is a finite number on the scale its criteria
    define: from 0 to the number of levels minus 1.
    """
    if not isinstance(answers, dict):
        return "no answers"
    for name in sorted(questions):
        kind, criteria, answer = questions[name].get("type"), questions[name].get("criteria"), answers.get(name)
        if not isinstance(answer, dict):
            return f"no answer for {name}"
        for key in ("noul",) if kind == "noul" else (kind, "confidence"):
            value = answer.get(key)
            if key == "choice":
                if not isinstance(value, str) or (isinstance(criteria, dict) and value not in criteria):
                    return f"{name}.choice is not one of the options"
                continue
            if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
                return f"{name}.{key} is not a number"
            top = 1 if key != "score" else len(criteria) - 1 if isinstance(criteria, list) and criteria else None
            if value < 0 or (top is not None and value > top):
                return f"{name}.{key} is {value:g}, outside the range 0 to {top if top is not None else 'the top level'}"
    return None


class FakeGateway(ModelGateway):
    """Returns what the thinker's own ``fake`` function builds. Costs nothing, same answer every time."""

    mode = "fake"

    def claude(self, *, purpose, system, user, schema, fake, model=None, max_tokens=2000, effort=None):  # noqa: ARG002
        return ModelResult(fake(), model="fake-claude", provider="fake")

    def jev(self, *, purpose, state, questions, fake):  # noqa: ARG002
        return ModelResult(fake(), model="fake-jev", provider="fake")


def build_gateway(mode: str | None = None) -> ModelGateway:
    mode = (mode or os.environ.get("CHECKY_LLM_MODE") or "").lower()
    asked = bool(mode)
    if not mode:
        mode = "live" if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("TYPESAFE_API_KEY") else "off"
    if mode == "fake":
        return FakeGateway()
    if mode == "live":
        try:
            from checky.llm.live import build_live
        except ImportError as err:  # the live gateway arrives with build stage 2
            if not asked:  # live was only derived from a key in the environment: run without models
                return ModelGateway()
            raise ModelUnavailable(f"live models are not available: {err}") from err
        return build_live()
    return ModelGateway()
