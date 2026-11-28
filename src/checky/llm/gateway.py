"""The one door to paid models. Thinkers call ``ctx.models``, never an SDK.

Three modes (env CHECKY_LLM_MODE): ``off`` raises ModelUnavailable, ``fake`` returns the
deterministic answer the thinker supplies itself (tests, runs without a key), ``live``
calls the real services and enforces the budget.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


class ModelUnavailable(RuntimeError):
    """No model can be called: mode off, no key, or the service is down."""


class BudgetExceeded(RuntimeError):
    """A spending limit or the token budget of the thinker is reached."""


class ModelRefused(RuntimeError):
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
        """What answers depend on besides the input: the mode and the models. Part of the input-set
        hash of model thinkers, so a switch from fake to live, or to another model, causes a new run."""
        return self.mode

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

        ``questions`` maps a name to {"type": "noul"|"choice"|"score", "instructions": str, "criteria": {...}}.
        ``data`` of the result maps each name to its answer: {"noul": p} | {"choice", "confidence"} | {"score", "confidence"}.
        """
        raise ModelUnavailable("models are switched off (CHECKY_LLM_MODE=off)")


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
