"""flow.facts: each reviewed pull request as a point without identity, and the time from merge to release.

One note per repository, in the repo frame. No model takes part. The export holds a change and a review record
only when another note points to it, so a view can neither draw every reviewed pull request nor count the time a
change waited for its release. This thinker reads them all and writes one note that the export carries whole.
The payload is the docstring of ``FlowFacts`` in ``checky.kinds.stage4``. See docs/adr/0338.

reviews: the change.review records of people (``bot`` false) merged in the twelve calendar months up to the
newest of them. A point is one pull request: changed lines, review comments (the inline comments of people, as
review.depth counts them), thin, and minutes from opening to merge. The points carry no number, title, author or
time, so no point leads back to a pull request or a person.

release: the release events (deploy.event of type ``release``) and the merged changes. link.change names for
every change the first release published at or after its merge (``change.release``). A release is known by its
name, and its date is the earliest ``created_at`` of an event with that name. The lead time of a change is the
time from its merge to that date, in days. A change whose release name has no event is left out of the lead time,
and so is a change merged before the first release on the board: an earlier release that is not on the board may
hold it. A change with no release name is unreleased.

Privacy (docs/adr/0314, 0326): the records hold logins; they are read to count and never written. The note holds
counts, times and booleans, and its sources are not exported (``NO_SOURCES_EXPORTED`` in export.py).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers._stats import quantile

MONTHS = 12  # the review chart covers one year: long enough for a stable spread, short enough to be current
# merge time buckets: (label, upper limit in minutes, not included); the last bucket has no upper limit
BUCKETS = (("under 1 hour", 60), ("1 to 4 hours", 4 * 60), ("4 to 24 hours", 24 * 60),
           ("1 to 3 days", 3 * 24 * 60), ("3 to 7 days", 7 * 24 * 60), ("over 7 days", None))
SOURCE_LIMIT = 50  # as team.harmony: the newest notes the figures rest on, not one link per change


def _time(value: Any) -> datetime | None:
    """An ISO time as a UTC time, or None when the value is empty or cannot be read."""
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).astimezone(UTC)


def _iso(time: datetime) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ")


def _months_before(time: datetime, months: int) -> datetime:
    """The same day and time ``months`` calendar months earlier; the last day of a shorter month."""
    month = time.month - 1 - months
    year, month = time.year + month // 12, month % 12 + 1
    for day in range(time.day, 0, -1):
        try:
            return time.replace(year=year, month=month, day=day)
        except ValueError:
            continue
    raise AssertionError("unreachable")


def _quarter(time: datetime) -> str:
    return f"{time.year}-Q{(time.month - 1) // 3 + 1}"


def _round(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def bucket(minutes: int) -> str:
    """The label of the merge time bucket that holds ``minutes``."""
    return next(label for label, limit in BUCKETS if limit is None or minutes < limit)


class FlowFacts(Thinker):
    id = "flow.facts"
    version = "1.0.0"
    type = "deterministic"
    level = 3
    stage = 4
    frame = "repo"
    consumes = needs("change") + optional("change.review", "deploy.event")
    produces = ("flow.facts",)

    def run(self, ctx: RunContext) -> None:
        merged = sorted(((t, n) for n in ctx.inputs("change") if (t := _time(n.payload.get("merged_at")))),
                        key=lambda item: (item[0], item[1].payload["change_id"]))
        if not merged:
            ctx.log("no merged change on the board, no note")
            return
        start, end = merged[0][0], merged[-1][0]
        reviews, review_sources = self._reviews(ctx)
        release, release_sources = self._release(ctx, merged, end)
        payload = {"window_from": _iso(start), "window_to": _iso(end), "reviews": reviews, "release": release}
        parts = []
        if reviews is not None:
            parts.append(f"{reviews['prs']} reviewed pull requests in {MONTHS} months, {reviews['thin']} thinly")
        if release is not None:
            parts.append(f"{release['releases']} releases, {release['unreleased']} merged changes not released yet")
        summary = ("Review and release flow: " + "; ".join(parts) + "." if parts
                   else "Review and release flow: no review records and no releases on the board.")
        sources = [*release_sources, *review_sources, *(n for _t, n in reversed(merged))][:SOURCE_LIMIT]
        ctx.emit(ctx.note("flow.facts", summary, [subject("repo", ctx.repo.name)], payload, valid_from=_iso(end)),
                 sources=sources)
        ctx.log(summary)

    # ---- reviews ----

    def _reviews(self, ctx: RunContext) -> tuple[dict[str, Any] | None, list[Note]]:
        records = ctx.inputs("change.review")
        if not records:
            ctx.log("no change.review note, reviews is null")
            return None, []
        people = sorted(((t, n) for n in records if not n.payload.get("bot") and (t := _time(n.payload["merged_at"]))),
                        key=lambda item: (item[0], item[1].payload["change_id"]))
        if not people:
            return {"months": MONTHS, "from": None, "to": None, "prs": 0, "thin": 0, "points": [],
                    "merge_time": {"median_minutes": None, "p90_minutes": None,
                                   "buckets": [{"label": label, "prs": 0} for label, _limit in BUCKETS]}}, []
        to = people[-1][0]
        since = _months_before(to, MONTHS)
        inside = [n for t, n in people if since < t <= to]
        points = []
        for note in inside:
            p = note.payload
            minutes = p.get("minutes_to_merge")
            points.append({"lines": int(p.get("changed_lines") or 0), "comments": int(p.get("review_comments") or 0),
                           "thin": bool(p.get("thin")), "minutes": None if minutes is None else int(minutes)})
        points.sort(key=lambda q: (q["lines"], q["comments"], q["minutes"] is None, q["minutes"] or 0, q["thin"]))
        timed = [q["minutes"] for q in points if q["minutes"] is not None]
        counts = dict.fromkeys((label for label, _limit in BUCKETS), 0)
        for minutes in timed:
            counts[bucket(minutes)] += 1
        median, p90 = quantile(timed, 0.5), quantile(timed, 0.9)
        return ({"months": MONTHS, "from": _iso(since), "to": _iso(to), "prs": len(points),
                 "thin": sum(q["thin"] for q in points), "points": points,
                 "merge_time": {"median_minutes": None if median is None else round(median),
                                "p90_minutes": None if p90 is None else round(p90),
                                "buckets": [{"label": label, "prs": n} for label, n in counts.items()]}},
                inside[::-1])

    # ---- release ----

    def _release(self, ctx: RunContext, merged: list[tuple[datetime, Note]],
                 end: datetime) -> tuple[dict[str, Any] | None, list[Note]]:
        events = [n for n in ctx.inputs("deploy.event") if n.payload.get("type") == "release"]
        dated: dict[str, tuple[datetime, Note]] = {}  # release name -> (its earliest date, that event)
        for note in events:
            time, name = _time(note.payload.get("created_at")), note.payload.get("name") or ""
            if time is not None and name and (name not in dated or time < dated[name][0]):
                dated[name] = (time, note)
        if not dated:
            ctx.log("no release event on the board, release is null")
            return None, []
        first = min(time for time, _note in dated.values())
        last_name, (last_time, _last) = max(dated.items(), key=lambda item: (item[1][0], item[0]))
        by_quarter: dict[str, list[float]] = {}  # quarter -> days from merge to release
        quarters: list[str] = []
        unreleased = unknown = early = 0
        for time, change in merged:
            quarter = _quarter(time)
            if not quarters or quarters[-1] != quarter:
                quarters.append(quarter)
            days = by_quarter.setdefault(quarter, [])
            name = change.payload.get("release")
            if not name:
                unreleased += 1
            elif name not in dated:
                unknown += 1
            elif time < first:
                early += 1
            else:
                days.append(max(0.0, (dated[name][0] - time).total_seconds() / 86400))
        published: dict[str, int] = {}
        for time, _note in dated.values():
            published[_quarter(time)] = published.get(_quarter(time), 0) + 1
        current = _quarter(end)
        rows = [{"quarter": quarter, "changes": len(by_quarter[quarter]),
                 "median_days": _round(quantile(by_quarter[quarter], 0.5)),
                 "p90_days": _round(quantile(by_quarter[quarter], 0.9)),
                 "releases": published.get(quarter, 0), "partial": quarter == current}
                for quarter in quarters]
        ctx.log(f"{len(dated)} releases; left out of the lead time: {unknown} changes with an unknown release, "
                f"{early} merged before the first release on the board")
        newest = sorted(dated.values(), key=lambda item: (item[0], item[1].id), reverse=True)
        return ({"releases": len(dated), "last": {"name": last_name, "date": last_time.strftime("%Y-%m-%d")},
                 "unreleased": unreleased, "rows": rows},
                [note for _time_, note in newest])
