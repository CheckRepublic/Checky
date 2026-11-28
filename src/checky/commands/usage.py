"""``checky usage``: what the paid models have cost so far and what is left until the limits."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

import typer

from checky.llm.usage import (
    LIMIT_SHARE,
    PROVIDERS,
    UsageLog,
    budgets,
    budgets_per_day,
    claude_models,
    usage_log_path,
)

WORST_CASE_STATUS = ("unknown", "usage_unreadable", "abandoned")  # sent, and nobody knows what it cost


def usage_report(log: UsageLog) -> list[str]:
    """The report as lines: one block per provider, then one row per provider, model and purpose.

    A call is one request that was sent once. A request that the gateway sent again is a call of its own."""
    entries = log.entries()
    reservations = log.open_beside(entries)
    lines = [f"usage log {log.path}"]
    for provider in PROVIDERS:
        mine = [e for e in entries if e.get("provider") == provider]
        logged = sum(e.get("cost_usd") or 0.0 for e in mine)
        reserved = sum(r.get("cost_usd") or 0.0 for r in reservations if r.get("provider") == provider)
        limit = log.limit(provider)
        lines.append(f"{provider}: {len(mine)} calls, tokens in {sum(e.get('input_tokens') or 0 for e in mine)} "
                     f"out {sum(e.get('output_tokens') or 0 for e in mine)}, cost {logged:.6f} USD")
        worst = [e for e in mine if e.get("status") in WORST_CASE_STATUS and e.get("cost_usd")]
        if worst:
            lines.append(f"  {len(worst)} calls without an answer or without readable usage count with their worst case: "
                         f"{sum(e['cost_usd'] for e in worst):.6f} USD")
        free = sum(1 for e in mine if not e.get("cost_usd"))
        if free:
            lines.append(f"  {free} calls were not billed (error answer or no connection)")
        lines.append(f"  budget {log.budgets[provider]:.2f} USD, limit {limit:.2f} USD ({LIMIT_SHARE:.0%}), "
                     f"open reservations {reserved:.6f} USD, left until the limit {max(limit - logged - reserved, 0.0):.6f} USD")
        if provider in log.per_day:
            lines.append(f"  today {log.spent_today(provider, entries):.6f} USD of {log.per_day[provider]:.2f} USD per day")
    rows: dict[tuple[str, str, str], list[float]] = {}
    for e in entries:
        row = rows.setdefault((str(e.get("provider")), str(e.get("model")), str(e.get("purpose"))), [0, 0, 0, 0.0])
        row[0] += 1
        row[1] += e.get("input_tokens") or 0
        row[2] += e.get("output_tokens") or 0
        row[3] += e.get("cost_usd") or 0.0
    if rows:
        lines.append(f"{'provider':10} {'model':20} {'purpose':24} {'calls':>6} {'tokens in':>10} {'tokens out':>10} {'USD':>12}")
    for (provider, model, purpose), (calls, tokens_in, tokens_out, cost) in sorted(rows.items()):
        lines.append(f"{provider:10} {model:20} {purpose:24} {calls:6} {tokens_in:10} {tokens_out:10} {cost:12.6f}")
    return lines


def model_lines(env: Mapping[str, str] = os.environ) -> list[str]:
    """Which Claude model the next live run uses, per thinker, and how a request counts against the limit."""
    default, per_thinker = claude_models(env)
    source = "CHECKY_CLAUDE_MODEL" if env.get("CHECKY_CLAUDE_MODEL") else "config/models.yaml"
    others = "".join(f", {thinker}: {model}" for thinker, model in sorted(per_thinker.items()))
    return [f"claude model of the next run ({source}): {default}{others}",
            "every request reserves its worst case first. A retry is a new call with a new reservation."]


def register(app: typer.Typer) -> None:
    @app.command()
    def usage(log: Path | None = typer.Option(None, help="Usage log. Default: CHECKY_USAGE_LOG, else <data dir>/llm-usage.jsonl")) -> None:
        """Totals of the model calls per provider, model and purpose, and what is left until the limits."""
        for line in usage_report(UsageLog(log or usage_log_path(), budgets(), budgets_per_day())) + model_lines():
            typer.echo(line)
