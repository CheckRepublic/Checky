"""Calendar quarters in UTC, and the small helpers the per-quarter series of cohort.ai and team.harmony share."""

from datetime import UTC, datetime


def _date(value: str) -> datetime:
    date = datetime.fromisoformat(value)
    return date.replace(tzinfo=UTC) if date.tzinfo is None else date.astimezone(UTC)


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _iso(date: datetime) -> str:
    return date.isoformat().replace("+00:00", "Z")


def _quarter_start(date: datetime) -> datetime:
    return datetime(date.year, 3 * ((date.month - 1) // 3) + 1, 1, tzinfo=UTC)


def _next_quarter(start: datetime) -> datetime:
    return datetime(start.year + start.month // 10, (start.month + 2) % 12 + 1, 1, tzinfo=UTC)
