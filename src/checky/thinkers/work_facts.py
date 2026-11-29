"""work.facts: the work of the whole history per month, measured (docs/adr/0337).

One note for the repository, in the repo frame. No model takes part. The export holds a change only when another
note points to it, so a view cannot count merges per month; this thinker sees every change and writes one note
that the export carries whole. The payload is the docstring of ``WorkFacts`` in ``checky.kinds.stage5``.

mix: what kind of work was merged per month.

- A merged change is a change with a ``merged_at``. Its month is the UTC month of that time.
- When at least half of the merged changes have a title that starts with a prefix of words and a colon
  (``Development: ...``, ``\\`Programming exercises\\`: ...``), a kind is such a prefix. Back-ticks are dropped,
  the case is folded and the most frequent spelling is shown. A prefix is one to four words of letters: a
  ticket key such as ``KAFKA-1234:`` has digits and is no prefix, and a sentence with a colon later is too long.
- Else, when at least half of the merged changes carry a label, the kind of a change is the one of its labels
  that most merged changes carry (a tie: the first by name), so every change has one kind.
- Else there is no reading and every change is "other".
- The ``NAMED`` most frequent kinds are named, everything else is "other", which is always last.

Bug fixes: a merged change is a bug fix when one of its labels is ``bugfix`` or ``bug`` (any case), or when it
names an issue (``issue_numbers``) whose github.issue note has the label ``bug``. Without such a label on any change
and without any issue note bugs are not measured, and every month states null.

ai: per month the merged changes with a visible AI marker (change.ai_signal). A marker joins its change by
``change_ref``: ``pr:<number>`` is the change id, ``commit:<sha12>`` one of its commits. A change counts once, under
the tool of its first marker; a marker without a merged change is not counted. null without any marker note.

bugs: per month the issues with the label ``bug`` that were opened and closed, the ones open at the end of the
month, and the median days to close of the bugs closed in the month (null with fewer than ``MIN_CLOSED``). null
without any issue note.

Privacy (docs/adr/0314): the note holds counts only, no name, login or key of a person.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime
from statistics import median
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional

NAMED = 6  # kinds with a name; the rest is "other": more series than that are no longer told apart in a chart
MIN_CLOSED = 5  # a median of fewer closed bugs moves with one issue
BUG_LABELS = {"bug", "bugfix"}
# one to four words of letters, maybe in back-ticks, then a colon and a space
PREFIX = re.compile(r"^\s*`?([A-Za-z][A-Za-z&/'-]*(?: [A-Za-z&/'-]+){0,3})`?:\s")


def _time(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def _iso(time: datetime) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ")


def _month(time: datetime) -> str:
    return f"{time.year}-{time.month:02d}"


def _months(first: str, last: str) -> list[str]:
    """ "2023-01" .. "2026-11", every month between the two, both included."""
    year, month = int(first[:4]), int(first[5:7])
    out = []
    while f"{year}-{month:02d}" <= last:
        out.append(f"{year}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return out


def _next_month(month: str) -> datetime:
    year, number = int(month[:4]), int(month[5:7])
    year, number = (year + 1, 1) if number == 12 else (year, number + 1)
    return datetime(year, number, 1, tzinfo=UTC)


def _prefix(title: str) -> str | None:
    match = PREFIX.match(title or "")
    return match.group(1).strip() if match else None


def _count(n: int, word: str) -> str:
    return f"{n:,} {word}" + ("" if n == 1 else "s")


class WorkFacts(Thinker):
    id = "work.facts"
    version = "1.0.0"
    type = "deterministic"
    level = 3
    stage = 5
    frame = "repo"
    consumes = needs("change") + optional("change.ai_signal", "github.issue")
    produces = ("work.facts",)

    def run(self, ctx: RunContext) -> None:
        merged = sorted(((t, n) for n in ctx.inputs("change") if (t := _time(n.payload.get("merged_at"))) is not None),
                        key=lambda item: (item[0], item[1].id))
        if not merged:
            ctx.log("no merged change on the board, no note")
            return
        months = _months(_month(merged[0][0]), _month(merged[-1][0]))
        issues = ctx.inputs("github.issue")
        bug_issues = [n for n in issues if any(label.casefold() == "bug" for label in n.payload.get("labels") or ())]
        mix = self._mix(merged, months, issues, bug_issues)
        ai, markers = self._ai(ctx, merged, months)
        bugs = self._bugs(bug_issues, months) if issues else None
        payload = {"window_from": _iso(merged[0][0]), "window_to": _iso(merged[-1][0]), "months": months,
                   "mix": mix, "ai": ai, "bugs": bugs}
        parts = [_count(len(merged), "merged change"),
                 f"{_count(len(mix['kinds']) - 1, 'named kind')} by {(mix['by'] or 'nothing').replace('_', ' ')}"]
        if ai is not None:
            parts.append(f"{_count(sum(r['changes'] for r in ai['rows']), 'change')} with an AI marker")
        if bugs is not None:
            parts.append(f"{bugs['open_now']:,} of {_count(bugs['total'], 'bug')} open")
        summary = f"Work over {_count(len(months), 'month')}: " + ", ".join(parts) + "."
        # few sources on purpose: a source is exported, and the counts rest on every change of the board
        sources = [merged[-1][1]]
        if markers:
            sources.append(markers[-1])
        if issues:
            sources.append(max(bug_issues or issues, key=lambda n: (n.payload.get("created_at") or "", n.id)))
        ctx.emit(ctx.note("work.facts", summary, [subject("repo", ctx.repo.name)], payload,
                          valid_from=payload["window_to"]), sources=sources)
        ctx.log(summary)

    # ---- the kinds of work ----

    @staticmethod
    def _mix(merged: list[tuple[datetime, Note]], months: list[str], issues: list[Note],
             bug_issues: list[Note]) -> dict[str, Any]:
        changes = [n for _t, n in merged]
        total = len(changes)
        prefixes = [_prefix(n.payload.get("title") or "") for n in changes]
        labelled = sum(bool(n.payload.get("labels")) for n in changes)
        kind_of: list[str | None]
        if 2 * sum(p is not None for p in prefixes) >= total:
            by = "title_prefix"
            spellings: dict[str, Counter[str]] = {}
            for p in prefixes:
                if p is not None:
                    spellings.setdefault(p.casefold(), Counter())[p] += 1
            shown = {key: min(c, key=lambda s: (-c[s], s)) for key, c in spellings.items()}
            kind_of = [shown[p.casefold()] if p is not None else None for p in prefixes]
            example = min(Counter(k for k in kind_of if k is not None).items(), key=lambda item: (-item[1], item[0]))[0]
            rule = (f"A kind is the words before the colon at the start of the title, such as \"{example}\"; "
                    f"{sum(p is not None for p in prefixes):,} of {total:,} merged changes have one.")
        elif 2 * labelled >= total:
            by = "label"
            carried = Counter(label for n in changes for label in set(n.payload.get("labels") or ()))
            kind_of = [min(labels, key=lambda label: (-carried[label], label)) if (labels := n.payload.get("labels"))
                       else None for n in changes]
            rule = ("A kind is the label of a change that most merged changes carry; "
                    f"{labelled:,} of {total:,} merged changes have a label.")
        else:
            by, kind_of = None, [None] * total
            rule = "Fewer than half of the merged changes have a title prefix or a label, so no kind is read."
        assigned = Counter(k for k in kind_of if k is not None)
        named = [k for k, _n in sorted(assigned.items(), key=lambda item: (-item[1], item[0]))[:NAMED]]
        if by is not None:
            rule += f" The {len(named)} most frequent are named, the rest is other."
        kinds = [*named, "other"]

        bug_numbers = {n.payload["number"] for n in bug_issues}
        labels_bug = any(label.casefold() in BUG_LABELS for n in changes for label in n.payload.get("labels") or ())
        measured = labels_bug or bool(issues)

        def is_fix(change: Note) -> bool:
            p = change.payload
            return (any(label.casefold() in BUG_LABELS for label in p.get("labels") or ())
                    or any(number in bug_numbers for number in p.get("issue_numbers") or ()))

        rows = {month: {"month": month, "changes": 0, "bug_fixes": 0 if measured else None,
                        "counts": dict.fromkeys(kinds, 0)} for month in months}
        for (time, change), kind in zip(merged, kind_of, strict=True):
            row = rows[_month(time)]
            row["changes"] += 1
            row["counts"][kind if kind in named else "other"] += 1
            if measured and is_fix(change):
                row["bug_fixes"] += 1
        return {"by": by, "kinds": kinds, "rows": list(rows.values()),
                "bug_rule": ("A merged change is a bug fix when it has the label bug or bugfix, or names an issue "
                             "with the label bug."),
                "bugs_measured": measured, "rule": rule}

    # ---- AI markers ----

    @staticmethod
    def _ai(ctx: RunContext, merged: list[tuple[datetime, Note]],
            months: list[str]) -> tuple[dict[str, Any] | None, list[Note]]:
        """The rows of the AI markers and the markers that were counted, oldest change first."""
        signals = ctx.inputs("change.ai_signal")
        if not signals:
            return None, []
        by_ref: dict[str, int] = {}  # change_ref -> index of the change in merged
        for index, (_t, change) in enumerate(merged):
            p = change.payload
            by_ref.setdefault(p["change_id"], index)
            for sha in p.get("commits") or ():
                by_ref.setdefault(f"commit:{sha[:12]}", index)
        first: dict[int, Note] = {}  # change -> its first marker
        for signal in sorted(signals, key=lambda n: (n.payload.get("date") or "9999", n.payload["tool"], n.id)):
            index = by_ref.get(signal.payload["change_ref"])
            if index is not None:
                first.setdefault(index, signal)
        tools = Counter(note.payload["tool"] for note in first.values())
        names = [tool for tool, _n in sorted(tools.items(), key=lambda item: (-item[1], item[0]))]
        of = Counter(_month(t) for t, _n in merged)
        rows = {month: {"month": month, "changes": 0, "of": of[month], "by_tool": dict.fromkeys(names, 0)}
                for month in months}
        for index in sorted(first):
            row = rows[_month(merged[index][0])]
            row["changes"] += 1
            row["by_tool"][first[index].payload["tool"]] += 1
        day = merged[min(first)][0].strftime("%Y-%m-%d") if first else None
        return {"tools": names, "first": day, "rows": list(rows.values())}, [first[i] for i in sorted(first)]

    # ---- the bug backlog ----

    @staticmethod
    def _bugs(bug_issues: list[Note], months: list[str]) -> dict[str, Any]:
        spans = []  # (opened, closed or None) of every bug with a known time of opening
        open_now = 0
        for note in bug_issues:
            p = note.payload
            opened, closed = _time(p.get("created_at")), _time(p.get("closed_at"))
            is_closed = closed is not None or (p.get("state") or "").lower() == "closed"
            open_now += not is_closed
            if opened is not None and not (is_closed and closed is None):  # closed at an unknown time: left out
                spans.append((opened, closed))
        rows = []
        for month in months:
            end = _next_month(month)
            opened = sum(_month(o) == month for o, _c in spans)
            closed_here = [(c - o).total_seconds() / 86400 for o, c in spans if c is not None and _month(c) == month]
            rows.append({"month": month, "opened": opened, "closed": len(closed_here),
                         "open_end": sum(o < end and (c is None or c >= end) for o, c in spans),
                         "median_days_to_close": round(median(closed_here), 1) if len(closed_here) >= MIN_CLOSED
                         else None})
        return {"label": "bug", "total": len(bug_issues), "open_now": open_now, "rows": rows}
