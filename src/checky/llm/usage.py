"""Prices, the usage log and the spending limits of the live model gateway.

The usage log is the only memory of what was spent. It has one JSON line per call and
nothing from a prompt. Several processes share it through a file lock.

A request first reserves its worst-case cost, then writes its line with the real cost. Open
reservations live in a small file next to the log (``<log>.open``) and count as spent, so
requests that run at the same time cannot cross the limit together. One reservation covers one
request that is sent once: a retry is a new request with a new reservation and a new line.
A reservation that is still open after ``OPEN_FOR_SECONDS`` belongs to a process that was stopped while its
request was open. It becomes a line of its own with the worst case as cost (status "abandoned"), so it counts
on the day it was made and not on every later day.
"""

from __future__ import annotations

import fcntl
import json
import os
import uuid
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

from checky.config import config_dir, data_dir, load_yaml
from checky.llm.gateway import BudgetExceeded, ModelUnavailable

PROVIDERS = ("anthropic", "typesafe")
DEFAULT_CLAUDE_MODEL = "claude-haiku-5-5"
DEFAULT_BUDGET_USD = {"anthropic": 50.0, "typesafe": 10.0}
LIMIT_SHARE = 0.9  # calls stop when this share of the budget is spent or reserved
# No request stays open this long: the longest wait for one answer is 15 minutes (live.DEEP_TIMEOUT_SECONDS)
OPEN_FOR_SECONDS = 3600


def usage_log_path(env: Mapping[str, str] = os.environ) -> Path:
    return Path(env.get("CHECKY_USAGE_LOG") or data_dir() / "llm-usage.jsonl").expanduser()


def budgets(env: Mapping[str, str] = os.environ) -> dict[str, float]:
    """The budget per provider in USD, from CHECKY_BUDGET_ANTHROPIC_USD and CHECKY_BUDGET_TYPESAFE_USD."""
    return {p: float(env.get(f"CHECKY_BUDGET_{p.upper()}_USD") or DEFAULT_BUDGET_USD[p]) for p in PROVIDERS}


def budgets_per_day(env: Mapping[str, str] = os.environ) -> dict[str, float]:
    """The budget per provider and UTC day in USD, from CHECKY_BUDGET_ANTHROPIC_PER_DAY_USD and
    CHECKY_BUDGET_TYPESAFE_PER_DAY_USD. A provider without the variable has no limit per day."""
    found = {p: env.get(f"CHECKY_BUDGET_{p.upper()}_PER_DAY_USD") for p in PROVIDERS}
    return {p: float(value) for p, value in found.items() if value}


def now_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Price:
    """USD per 1M tokens. ``long_*`` apply when the prompt has more than ``long_from`` tokens."""

    input: float
    output: float
    long_from: int = 0
    long_input: float = 0.0
    long_output: float = 0.0
    cache_read_factor: float = 0.1
    cache_write_factor: float = 1.25

    def cost(self, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0) -> float:
        """Cost of one call. ``input_tokens`` are the tokens that were neither read from nor written to the cache."""
        prompt = input_tokens + cache_read + cache_write
        long = bool(self.long_from) and prompt > self.long_from
        per_in, per_out = (self.long_input, self.long_output) if long else (self.input, self.output)
        weighted_in = input_tokens + cache_read * self.cache_read_factor + cache_write * self.cache_write_factor
        return round((weighted_in * per_in + output_tokens * per_out) / 1_000_000, 8)


def load_prices(env: Mapping[str, str] = os.environ) -> dict[str, dict[str, Price]]:
    """The price set named by CHECKY_PRICES (default ``direct``) from config/models.yaml."""
    data = load_yaml(config_dir() / "models.yaml")
    name = env.get("CHECKY_PRICES") or "direct"
    if name not in data.get("price_sets", {}):
        raise ModelUnavailable(f"config/models.yaml has no price set {name!r}")
    factors = {"cache_read_factor": float(data.get("cache_read_factor", 0.1)),
               "cache_write_factor": float(data.get("cache_write_factor", 1.25))}
    return {provider: {model: Price(**row, **factors) for model, row in models.items()}
            for provider, models in data["price_sets"][name].items()}


def claude_models(env: Mapping[str, str] = os.environ) -> tuple[str, dict[str, str]]:
    """The Claude model for thinkers without a line of their own, and the model per thinker id.

    Both come from the section ``claude_models`` of config/models.yaml ("default" and one line per
    thinker). CHECKY_CLAUDE_MODEL overrides the whole section: one model for every thinker.
    """
    forced = env.get("CHECKY_CLAUDE_MODEL", "")
    if forced:
        return forced, {}
    section = load_yaml(config_dir() / "models.yaml").get("claude_models") or {}
    models = {str(thinker): str(model) for thinker, model in section.items() if model}
    default = models.pop("default", DEFAULT_CLAUDE_MODEL)
    return default, {thinker: model for thinker, model in models.items() if model != default}


def claude_efforts() -> dict[str, str]:
    """The effort per thinker id, from the section ``claude_efforts`` of config/models.yaml.

    A line here wins over the effort a thinker names in its own call. A thinker without a line keeps
    its own effort, else CHECKY_CLAUDE_EFFORT, else the effort of the model (docs/adr/0226).
    """
    section = load_yaml(config_dir() / "models.yaml").get("claude_efforts") or {}
    return {str(thinker): str(effort) for thinker, effort in section.items() if effort}


def price_for(prices: Mapping[str, Mapping[str, Price]], provider: str, model: str) -> Price:
    """The price of the longest key the model id starts with. A model without a price must not be called."""
    keys = [key for key in prices.get(provider, {}) if model.startswith(key)]
    if not keys:
        raise ModelUnavailable(f"no price for {provider} model {model!r} in config/models.yaml, so it is not called")
    return prices[provider][max(keys, key=len)]


def read_entries(path: Path) -> list[dict[str, Any]]:
    """The JSON lines of a log file. A line that is not a JSON object is skipped."""
    if not path.exists():
        return []
    return _parse_lines(path.read_text(encoding="utf-8"))


def _parse_lines(text: str) -> list[dict[str, Any]]:
    """The JSON objects of the lines. Of several lines for one reservation only one counts: the line of the
    settled request, else the abandoned one. A request that settles after it was taken for abandoned, or a
    stop between writing an abandoned line and dropping the reservation, so costs nothing twice."""
    entries: list[dict[str, Any]] = []
    settled: dict[str, int] = {}
    for line in text.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        key = entry.get("reservation")
        if isinstance(key, str) and key in settled:
            if entry.get("status") != "abandoned":
                entries[settled[key]] = entry
            continue
        if isinstance(key, str):
            settled[key] = len(entries)
        entries.append(entry)
    return entries


def budget_state(log: UsageLog | None = None) -> dict[str, dict[str, Any]]:
    """Per provider: the budget, the limit per day if one is set, and what is spent or reserved in all and
    today (UTC). One usage log serves every board of a machine, so this is not the spend of one repo."""
    log = log or UsageLog(usage_log_path(), budgets(), budgets_per_day())
    entries = log.entries()
    reserved = log.open_beside(entries)
    return {p: {"budget_usd": log.budgets[p], "limit_usd": round(log.limit(p), 6), "per_day_usd": log.per_day.get(p),
                "spent_usd": round(_cost(entries, p) + _cost(reserved, p), 6),
                "spent_today_usd": round(log.spent_today(p, entries), 6)} for p in PROVIDERS}


def _cost(entries: list[dict[str, Any]], provider: str) -> float:
    return sum(float(e.get("cost_usd") or 0.0) for e in entries if e.get("provider") == provider)


class _Tally:
    """The sums of a log, read up to ``offset``: per provider in all and per UTC day, and the line that counts
    for each reservation (by the rule of ``_parse_lines``). Every request checks the limit with the log
    locked: reading the whole log each time made the requests of all processes wait for each other, and the
    wait grew with the log. A tally reads only the lines that came since (docs/adr/0336)."""

    def __init__(self) -> None:
        self.offset = 0
        self.total: dict[str, float] = {}
        self.by_day: dict[tuple[str, str], float] = {}
        self.counted: dict[str, tuple[str, str, float]] = {}  # reservation -> provider, day, cost of its line

    def _add(self, provider: str, day: str, cost: float) -> None:
        self.total[provider] = self.total.get(provider, 0.0) + cost
        self.by_day[(day, provider)] = self.by_day.get((day, provider), 0.0) + cost

    def take(self, entry: dict[str, Any]) -> None:
        provider, day = str(entry.get("provider")), str(entry.get("timestamp", ""))[:10]
        cost = float(entry.get("cost_usd") or 0.0)
        key = entry.get("reservation")
        if isinstance(key, str) and key in self.counted:
            if entry.get("status") == "abandoned":
                return
            old_provider, old_day, old_cost = self.counted[key]
            self._add(old_provider, old_day, -old_cost)
        if isinstance(key, str):
            self.counted[key] = (provider, day, cost)
        self._add(provider, day, cost)

    def read(self, path: Path) -> _Tally:
        """Take the complete lines written since the last read. A log that got shorter is read again from the start."""
        try:
            with open(path, "rb") as fh:
                size = fh.seek(0, os.SEEK_END)
                if size < self.offset:
                    self.__init__()
                fh.seek(self.offset)
                data = fh.read()
        except FileNotFoundError:
            self.__init__()
            return self
        end = data.rfind(b"\n") + 1  # a line without its end is still being written: it is read next time
        for line in data[:end].decode("utf-8", errors="replace").splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                self.take(entry)
        self.offset += end
        return self


_TALLIES: dict[str, _Tally] = {}


class UsageLog:
    """The log file, the open reservations next to it, and the limit per provider."""

    def __init__(self, path: Path, budgets_usd: Mapping[str, float], per_day_usd: Mapping[str, float] | None = None):
        self.path = path
        self.open_path = path.with_name(path.name + ".open")
        self.budgets = dict(budgets_usd)
        self.per_day = dict(per_day_usd or {})

    def limit(self, provider: str) -> float:
        return self.budgets[provider] * LIMIT_SHARE

    def entries(self) -> list[dict[str, Any]]:
        return read_entries(self.path)

    def open_reservations(self) -> list[dict[str, Any]]:
        return read_entries(self.open_path)

    def open_beside(self, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The open reservations that have no line in the log yet."""
        done = {e.get("reservation") for e in entries}
        return [r for r in self.open_reservations() if r.get("id") not in done]

    def spent(self, provider: str) -> float:
        """Logged cost plus open reservations."""
        entries = self.entries()
        return _cost(entries, provider) + _cost(self.open_beside(entries), provider)

    def spent_today(self, provider: str, entries: list[dict[str, Any]] | None = None) -> float:
        """Logged cost of the current UTC day plus every open reservation."""
        today = now_iso()[:10]
        entries = self.entries() if entries is None else entries
        return (_cost([e for e in entries if str(e.get("timestamp", "")).startswith(today)], provider)
                + _cost(self.open_beside(entries), provider))

    def reserve(self, provider: str, model: str, purpose: str, worst_case_usd: float) -> str:
        """Check the limit and reserve the worst case of one call. Returns the reservation id.

        Raises BudgetExceeded when the limit is reached, or when this call could cross it.
        """
        with self._locked() as fh:
            tally = self._tally()
            reservations = self._close_abandoned(fh, tally.counted.keys())
            tally = self._tally()  # the abandoned lines it wrote
            spent = tally.total.get(provider, 0.0) + _cost(reservations, provider)
            limit, budget = self.limit(provider), self.budgets[provider]
            if spent >= limit:
                raise BudgetExceeded(f"{provider}: {spent:.4f} USD are spent or reserved, the limit is "
                                     f"{limit:.2f} USD ({LIMIT_SHARE:.0%} of {budget:.2f} USD)")
            if spent + worst_case_usd > limit:
                raise BudgetExceeded(f"{provider}: this request could cost up to {worst_case_usd:.4f} USD, with "
                                     f"{spent:.4f} USD spent or reserved it would cross the limit of {limit:.2f} USD")
            if provider in self.per_day:
                today = tally.by_day.get((now_iso()[:10], provider), 0.0) + _cost(reservations, provider)
                if today + worst_case_usd > self.per_day[provider]:
                    raise BudgetExceeded(f"{provider}: {today:.4f} USD are spent or reserved today, this request could "
                                         f"cost up to {worst_case_usd:.4f} USD, the limit per day is "
                                         f"{self.per_day[provider]:.2f} USD")
            reservation = {"id": uuid.uuid4().hex, "timestamp": now_iso(), "provider": provider, "model": model,
                           "purpose": purpose, "cost_usd": worst_case_usd}
            self._write_open(reservations + [reservation])
            return reservation["id"]

    def settle(self, reservation_id: str, entry: dict[str, Any]) -> None:
        """Append the line of a finished call and drop its reservation."""
        with self._locked() as fh:
            fh.write(json.dumps({**entry, "reservation": reservation_id}) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
            self._write_open([r for r in self.open_reservations() if r.get("id") != reservation_id])

    def _tally(self) -> _Tally:
        """The sums of the log, with the lines since the last call. Call it with the lock held."""
        return _TALLIES.setdefault(str(self.path.resolve()), _Tally()).read(self.path)

    def _close_abandoned(self, fh: TextIO, done: Collection[str]) -> list[dict[str, Any]]:
        """Write the reservations older than OPEN_FOR_SECONDS as lines with their worst case. Returns the rest.
        Call it with the lock held. ``done``: the reservations that have a line, also when a stop came before
        the drop."""
        now, still_open, closed = datetime.now(UTC), [], []
        for reservation in self.open_reservations():
            if reservation.get("id") in done:
                continue
            try:
                age = (now - datetime.fromisoformat(str(reservation.get("timestamp", "")).replace("Z", "+00:00")))
                old = age.total_seconds() > OPEN_FOR_SECONDS
            except ValueError:
                old = True  # a reservation without a readable time cannot be told from an abandoned one
            (closed if old else still_open).append(reservation)
        if closed or len(still_open) != len(self.open_reservations()):
            for reservation in closed:
                line = {k: v for k, v in reservation.items() if k != "id"} | {"status": "abandoned",
                                                                                 "reservation": reservation.get("id")}
                fh.write(json.dumps(line) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
            self._write_open(still_open)
        return still_open

    @contextmanager
    def _locked(self) -> Iterator[TextIO]:
        """The log file, opened for reading and appending, under an exclusive lock."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a+", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield fh
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def _write_open(self, reservations: list[dict[str, Any]]) -> None:
        if not reservations:
            self.open_path.unlink(missing_ok=True)
            return
        tmp = self.open_path.with_name(self.open_path.name + ".tmp")
        tmp.write_text("".join(json.dumps(r) + "\n" for r in reservations), encoding="utf-8")
        os.replace(tmp, self.open_path)
