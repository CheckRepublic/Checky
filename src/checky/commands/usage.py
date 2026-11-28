"""``checky usage``: what the paid models have cost so far and what is left until the limits."""

from __future__ import annotations

from pathlib import Path

import typer

from checky.llm.usage import LIMIT_SHARE, PROVIDERS, UsageLog, budgets, usage_log_path


def usage_report(log: UsageLog) -> list[str]:
    """The report as lines: one block per provider, then one row per provider, model and purpose."""
    entries, reservations = log.entries(), log.open_reservations()
    lines = [f"usage log {log.path}"]
    for provider in PROVIDERS:
        mine = [e for e in entries if e.get("provider") == provider]
        logged = sum(e.get("cost_usd") or 0.0 for e in mine)
        reserved = sum(r.get("cost_usd") or 0.0 for r in reservations if r.get("provider") == provider)
        limit = log.limit(provider)
        lines.append(f"{provider}: {len(mine)} calls, tokens in {sum(e.get('input_tokens') or 0 for e in mine)} "
                     f"out {sum(e.get('output_tokens') or 0 for e in mine)}, cost {logged:.6f} USD")
        lines.append(f"  budget {log.budgets[provider]:.2f} USD, limit {limit:.2f} USD ({LIMIT_SHARE:.0%}), "
                     f"open reservations {reserved:.6f} USD, left until the limit {max(limit - logged - reserved, 0.0):.6f} USD")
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


def register(app: typer.Typer) -> None:
    @app.command()
    def usage(log: Path | None = typer.Option(None, help="Usage log. Default: CHECKY_USAGE_LOG, else <data dir>/llm-usage.jsonl")) -> None:
        """Totals of the model calls per provider, model and purpose, and what is left until the limits."""
        for line in usage_report(UsageLog(log or usage_log_path(), budgets())):
            typer.echo(line)
