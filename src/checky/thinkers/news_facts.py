"""news.facts: what happened between a comparison snapshot and the newest snapshot, measured.

One note per key pair that ends at the newest snapshot, in the frame of that pair. Rules count, compare
and sort here. No model takes part: ``briefing.today`` reads this note, weighs it and writes the text.
The payload is the docstring of ``NewsFacts`` in ``checky.kinds.stage5``. See docs/adr/0252.

Two clocks:

- Facts about the code (rule breaks, structure, findings, endpoints) compare the two commits.
- Events (issues, pull requests, merged changes) carry their own time. An event is inside the window
  when ``events_from < t <= events_to``. ``events_from`` is the date of the earlier commit, ``events_to``
  the date of the later commit. This holds for every figure, candidate, series and "usual": an event
  after the later commit is not read at all. A bug report that comes after the commit shows with the
  next commit. Reason: the watcher fetches the GitHub cache every hour. A window up to the newest event
  would change this note with every new issue or pull request, and ``briefing.today`` would ask its
  model six times an hour without a new commit. No clock of the machine is read.
- GitHub stamps the merge of a pull request a second after the date of its commit. So the change that is
  the earlier commit counts at that commit, before the window, and the change that is the later commit
  counts at that commit, inside the window.

A sentence names the two ends as a reader does: the day of the earlier commit ("26 Nov 2026") and "now".
The window names both days with their weekday ("Thursday 26 Nov 2026"). The labels of the repo file
(``prev``, ``d30``, ``t0``, ``head``) are internal names. They stay in the fields ``compare``,
``window.from_label`` and ``window.to_label``.

"Usual" is the same count before the window. A window of two days or less is compared with single
days: the median per day of the 30 UTC days before it. A longer window is compared with the span of the
same length directly before it. Without 14 days of history, or with less history than the window is
long, there is no "usual" and nothing is called unusual.

What is left out on purpose:

- The number of references between modules. It counts file pairs and jumps when a file is split.
- Counts of findings as a state or a trend. They are capped per detector. Only single findings that are
  new or gone are named, and only for detectors below the cap at both snapshots. The cap is the one the
  detector ran with at that snapshot (``ctx.finding_caps``). detector.rules writes up to the cap per rule,
  so each rule counts on its own; its rule is read from the finding key.

Two more fields are data for two charts, the map of changes and the file chart: ``landed`` (per module its
lines of code, the merged changes of the window and the news that names it) and ``files`` (the most active
files with commits, functions plus decision points under the key ``complexity``, hotspot rank and whether a
change of the window touched them). They are measured like the rest. No sentence is built from them, and the
briefing does not send them to its model.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from math import ceil, floor
from statistics import median
from typing import Any

from checky.board.model import Frame, Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers._stats import Metrics, quantile, whole

SHORT_WINDOW = timedelta(days=2)  # up to here a window is "a day or two" and is compared with single days
USUAL_DAYS = 30  # single days before a short window: a month holds every weekday four times
MIN_HISTORY = timedelta(days=14)  # with less history one weekend decides what "usual" is
SHORT_PERCENTILE = 0.95  # a count of a short window is unusual when 19 of 20 days stayed below it
SHORT_MIN = 3  # and with at least three items: one or two are never a rate
LONG_FACTOR = 1.5  # a count of a long window is unusual at one and a half times the span before
LONG_MIN_MORE = 5  # and with at least five items more, so small numbers do not flip it
SHARE_MIN_ITEMS = 8  # with fewer items one item moves a share by more than ten points
SHARE_FACTOR = 2  # a share is unusual at twice the usual share
SHARE_MIN_POINTS = 10  # and at least ten percentage points above it, so 1% against 2% is no news
AI_MIN_AUTHORS = 3  # markers of one or two people are their habit, not a change in the team
LARGE_PERCENTILE = 0.99  # a change is large when 99 of 100 recent changes touched fewer files
LARGE_HISTORY = timedelta(days=90)  # "recent" is one quarter
LARGE_MIN_CHANGES = 30  # with fewer changes the 99th percentile is only the largest of them
LARGE_ENTRIES = 3  # the largest changes that are named
SERIES_DAYS = 14  # one point per day in the small line of a figure
LINE_SPAN = timedelta(days=15)  # daily snapshots this close to the newest commit are points of a line
MAX_ENTRIES = 8  # entries per candidate, as the schema states
FACT_ENTRIES = 4  # entries whose sentence is also a fact of the candidate
MAX_SOURCES = 49  # the note names fewer than 50 sources
CHART_FILES = 300  # files of the file chart: more dots than that cannot be told apart
CHART_NEWS = ("rule-break", "structure")  # candidate types that mark a module on the map of changes
# cycles are keyed by their member list, so one new member makes a "new" finding: structure covers them
LEFT_OUT_DETECTORS = ("cycle.file", "cycle.module")

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # no locale is read
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
ROLES = ("cto", "engineer")
ORDER = ("rule-break", "structure", "large-change", "ai-marker", "bug-reports", "review", "team", "decision",
         "findings", "endpoints", "hotspot-change")
LINE_METRICS = ("repo.module_edges", "repo.file_cycle_count", "repo.cycle_count", "repo.files")
API_TYPES = ("api_added", "api_removed", "api_changed")


def _time(value: Any) -> datetime | None:
    """An ISO date as a UTC time, or None when the value is empty or cannot be read."""
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _iso(time: datetime) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ")


def _day(time: datetime) -> str:
    """ "26 Nov 2026": a day as a sentence names it."""
    return f"{time.day} {MONTHS[time.month - 1]} {time.year}"


def _weekday(time: datetime) -> str:
    """ "Thursday 26 Nov 2026": an end of the window, so the briefing can write "since Thursday 26 Nov"."""
    return f"{WEEKDAYS[time.weekday()]} {_day(time)}"


def _cap_group(detector: str, key: str | None) -> tuple[str, str]:
    """What one cap covers: (detector, ""), and for detector.rules (detector, rule), since it writes up to the cap
    per rule. The rule is read from the finding key "rule_violation:<rule>|<source>|<target>"."""
    if detector == "rule_violation" and key and key.startswith("rule_violation:"):
        return detector, key[len("rule_violation:"):].split("|")[0]
    return detector, ""


def _num(number: float) -> str:
    """ "1,092", "0.5": a number as the page writes it, with the thousands grouped."""
    return f"{whole(number):,}"


def count(number: float, noun: str, plural: str | None = None) -> str:
    """ "1 commit", "1,092 commits"."""
    return f"{_num(number)} {noun if number == 1 else plural or noun + 's'}"


def _span(length: timedelta) -> str:
    """ "1.4 days", "30 days": one decimal place below ten days."""
    days = length.total_seconds() / 86400
    return count(round(days) if days >= 10 else round(days, 1), "day")


def _listing(names: list[str], limit: int = 3) -> str:
    """ "a", "a and b", "a, b and c", "a, b, c and 4 more"."""
    shown = names[:limit]
    if len(names) > limit:
        return f"{', '.join(shown)} and {len(names) - limit} more"
    return shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} and {shown[-1]}"


@dataclass(frozen=True)
class Window:
    """A time span that leaves its start out and holds its end."""

    start: datetime
    end: datetime

    @property
    def length(self) -> timedelta:
        return self.end - self.start

    def holds(self, time: datetime) -> bool:
        return self.start < time <= self.end

    def count(self, times: list[datetime]) -> int:
        return sum(self.holds(t) for t in times)


@dataclass(frozen=True)
class Reference:
    """What "usual" is measured on: single UTC days before a short window, one span before a long one."""

    days: tuple[date, ...] = ()
    span: Window | None = None

    def count(self, times: list[datetime]) -> int:
        if self.span is not None:
            return self.span.count(times)
        days = set(self.days)
        return sum(t.date() in days for t in times)

    @property
    def basis(self) -> str:
        return f"the {_span(self.span.length) if self.span else count(len(self.days), 'day')} before"


def reference(window: Window, history: datetime | None) -> Reference | None:
    """The span "usual" is read from, or None when the history before the window is too short.

    ``history`` is the time of the first event of the kind that is counted.
    """
    if history is None or window.start - history < max(MIN_HISTORY, window.length):
        return None
    if window.length > SHORT_WINDOW:
        return Reference(span=Window(window.start - window.length, window.start))
    last = window.start.date()
    first = max(last - timedelta(days=USUAL_DAYS), history.date())
    return Reference(days=tuple(first + timedelta(days=i) for i in range((last - first).days)))


def usual_count(events: list[datetime], window: Window, history: datetime | None) -> tuple[dict[str, Any] | None, bool]:
    """(the usual count for a window like this one, whether the count of the window is unusual)."""
    value, ref = window.count(events), reference(window, history)
    if ref is None:
        return None, False
    if ref.span is None:
        per_day = Counter(t.date() for t in events)
        daily = [per_day[day] for day in ref.days]
        usual = {"value": whole(median(daily)), "of": None,
                 "basis": f"median per day, {count(len(daily), 'day')} before"}
        return usual, value >= SHORT_MIN and value >= quantile(daily, SHORT_PERCENTILE)
    before = ref.count(events)
    return ({"value": before, "of": None, "basis": ref.basis},
            value >= LONG_FACTOR * before and value - before >= LONG_MIN_MORE)


def usual_share(marked: list[datetime], base: list[datetime], window: Window,
                history: datetime | None) -> tuple[dict[str, Any] | None, bool]:
    """(the usual share as a count of a base, whether the share of the window is unusual)."""
    value, of, ref = window.count(marked), window.count(base), reference(window, history)
    total = ref.count(base) if ref else 0
    if not total:
        return None, False
    part = ref.count(marked)
    # the shares value/of and part/total, compared in whole numbers
    unusual = (of >= SHARE_MIN_ITEMS and value * total >= SHARE_FACTOR * part * of
               and 100 * (value * total - part * of) >= SHARE_MIN_POINTS * of * total)
    return {"value": part, "of": total, "basis": ref.basis}, unusual


def series(times: list[datetime], end: datetime) -> list[dict[str, Any]]:
    """One point per UTC day for the 14 days up to ``end``, oldest first."""
    per_day = Counter(t.date() for t in times)
    last = end.date()
    days = [last - timedelta(days=back) for back in range(SERIES_DAYS - 1, -1, -1)]
    return [{"date": day.isoformat(), "value": per_day[day]} for day in days]


def _state(value: Any, usual: Any, unusual: bool) -> str:
    if value is None or usual is None:
        return "none"
    return "watch" if unusual else "same"


def _unit(plural: str, value: float | None, of: int | None) -> str:
    """The unit as it agrees with its number: the base of a share ("1 of 17 changes"), else the value
    ("1 change"). Every unit is a plural that ends in "s"."""
    number = of if of is not None else value
    return plural[:-1] if plural and number == 1 else plural


def _figure(id_: str, label: str, unit: str, hint: str, value: float | None = None, of: int | None = None,
            usual: dict[str, Any] | None = None, state: str = "none", points: Any = ()) -> dict[str, Any]:
    return {"id": id_, "label": label, "value": value, "of": of, "unit": _unit(unit, value, of), "usual": usual,
            "state": state, "series": list(points), "hint": hint}


def _entry(ref: str, note: Note | None = None, title: str = "", date: str = "", labels: Any = (),
           modules: Any = (), files: int | None = None, url: str = "", detail: str = "") -> dict[str, Any]:
    return {"ref": ref, "note": note.id if note else None, "title": title, "date": date or "",
            "labels": list(labels), "modules": list(modules), "files": files, "url": url or "", "detail": detail}


def _candidate(type_: str, tier: int, roles: Any, title: str, entries: list[dict[str, Any]], *, unusual: bool,
               direction: str = "neutral", value: float | None = None, of: int | None = None, unit: str = "",
               usual: dict[str, Any] | None = None, facts: Any = (), shown: int = MAX_ENTRIES) -> dict[str, Any]:
    return {"type": type_, "tier": tier, "unusual": unusual, "direction": direction, "roles": list(roles),
            "title": title, "value": value, "of": of, "unit": _unit(unit, value, of), "usual": usual,
            "facts": list(facts),
            "modules": sorted({m for e in entries for m in e["modules"]}), "entries": entries[:shown],
            "more": max(0, len(entries) - shown)}


def _is_news(ctx: RunContext) -> bool:
    """A key pair that ends at the commit of the newest snapshot."""
    return ctx.frame.key_frame and ctx.frame.commit == ctx.snapshot_frames()[-1].commit


def _line_frames(ctx: RunContext) -> list[Frame]:
    """The relative snapshots of the days before the newest commit and the newest snapshot, oldest first."""
    frames = ctx.snapshot_frames()
    newest = frames[-1]
    since = _time(newest.date) - LINE_SPAN
    out: dict[str, Frame] = {}
    for frame in frames:
        if frame.key == newest.key or (frame.relative and _time(frame.date) >= since):
            out.setdefault(frame.key, frame)
    return list(out.values())


def _line_notes(ctx: RunContext, frames: list[Frame]) -> dict[str, dict[str, Note]]:
    """frame key -> metric -> note. Notes of frames this pair does not see, so their ids are in the fingerprint."""
    out: dict[str, dict[str, Note]] = {}
    for note in ctx.board.notes("metric.value", frames=[f.key for f in frames], subject=("repo", ctx.repo.name)):
        if note.payload["scope"] == "repo" and note.payload["metric"] in LINE_METRICS:
            out.setdefault(note.frame, {})[note.payload["metric"]] = note
    return out


def _in_cycle(note: Note | None) -> int | None:
    """Modules in a dependency cycle, from the sizes of the module cycles."""
    sizes = note.payload["details"].get("sizes") if note else None
    return sum(sizes) if sizes is not None else None


class NewsFacts(Thinker):
    id = "news.facts"
    version = "1.6.0"  # 1.6.0: without a new rule break the first figure is the modules in a cycle (docs/adr/0346)
    type = "deterministic"
    level = 3
    stage = 5
    frame = "pair"
    consumes = needs("change") + optional(
        "github.issue", "github.pull_request", "change.ai_signal", "git.commit", "rule.check", "finding.candidate",
        "finding.ranked", "metric.value", "drift.item", "adr", "team.harmony")
    produces = ("news.facts",)

    def fingerprint(self, ctx: RunContext) -> Any:
        if not _is_news(ctx):
            return False
        frames = _line_frames(ctx)
        notes = _line_notes(ctx, frames)
        # the caps the detectors ran with: the same findings under another cap can be at the cap or below it
        sides = [f"snap:{ctx.frame.commit_from[:12]}", f"snap:{ctx.frame.commit[:12]}"]
        return {"labels": [ctx.frame.label_from, ctx.frame.label_to], "caps": ctx.finding_caps(sides),
                "lines": [[f.label, f.date, sorted(n.id for n in notes.get(f.key, {}).values())] for f in frames]}

    def run(self, ctx: RunContext) -> None:
        if _is_news(ctx):
            _Facts(ctx).write()


class _Facts:
    """One run: the inputs sorted once, then one method per part of the payload."""

    def __init__(self, ctx: RunContext):
        self.ctx = ctx
        frame = ctx.frame
        self.before, self.after = frame.label_from, frame.label_to
        start, end = _time(frame.date_from), _time(frame.date)
        self.then = _day(start)  # the earlier end as a sentence names it. The later end is "now"
        self.snap_from, self.snap_to = f"snap:{frame.commit_from[:12]}", f"snap:{frame.commit[:12]}"
        changes, pulls = ctx.inputs("change"), ctx.inputs("github.pull_request")
        # GitHub stamps the merge of a pull request a second after the date of its commit, so by its own time the
        # change that is a commit of the pair lies a second after that commit. It counts at the commit: the change
        # of the earlier commit before the window, the change of the later commit inside it. It is the change that
        # holds the commit, or the change of the pull request whose merge commit it is.
        at: dict[str, datetime] = {}  # note id -> the time it counts at
        for commit, time in ((frame.commit_from, start), (frame.commit, end)):
            merged_as = {n.payload["number"] for n in pulls if n.payload.get("merge_commit_sha") == commit}
            held = [n for n in changes if commit in n.payload["commits"] or n.payload["pr_number"] in merged_as]
            numbers = merged_as | {n.payload["pr_number"] for n in held}
            at |= {n.id: time for n in [*held, *(n for n in pulls if n.payload["number"] in numbers)]}
        self.changes = self._dated(changes, "merged_at", end, at)
        self.pulls = self._dated(pulls, "created_at", end)
        self.merged_pulls = self._dated(pulls, "merged_at", end, at)
        self.issues = self._dated(ctx.inputs("github.issue"), "created_at", end)
        self.window = Window(start, end)
        self.merged = [(t, n) for t, n in self.changes if self.window.holds(t)]
        self.change_of_pull = {n.payload["pr_number"]: n for _t, n in self.changes if n.payload["pr_number"]}
        self.pull_by_number = {n.payload["number"]: n for _t, n in self.pulls}
        self.hot = {s["ref"] for n in ctx.inputs("finding.ranked", frame=self.snap_to)
                    if n.payload["detector"] == "hotspot" for s in n.subject if s["type"] == "file"}
        self.metrics = {side: {n.payload["metric"]: n for n in ctx.inputs("metric.value", frame=side)
                               if n.payload["scope"] == "repo"} for side in (self.snap_from, self.snap_to)}
        self.rule_checks: list[Note] = []
        self.known: list[str] = []
        self.grown: set[str] = set()  # modules the map of changes marks for the structure
        self.reviews_fetched = False
        self._commit_paths: dict[str, list[str]] = {}
        self._commit_notes: dict[str, Note] | None = None

    @staticmethod
    def _dated(notes: list[Note], field: str, end: datetime,
               at: dict[str, datetime] | None = None) -> list[tuple[datetime, Note]]:
        """The notes with a time in ``field`` up to ``end``, oldest first. A note in ``at`` is a commit of the pair
        and counts at the time of that commit, if its own time is later. A note after ``end`` is left out: it
        counts with the next commit."""
        at = at or {}
        dated = [(min(time, at[n.id]) if n.id in at else time, n)
                 for n in notes if (time := _time(n.payload.get(field))) is not None]
        return sorted(((t, n) for t, n in dated if t <= end), key=lambda item: (item[0], item[1].id))

    def _paths(self, change: Note) -> set[str]:
        """The files of a change, from its commits."""
        if self._commit_notes is None:
            self._commit_notes = {n.payload["sha"]: n for n in self.ctx.inputs("git.commit")}
        paths: set[str] = set()
        for sha in change.payload["commits"]:
            if sha not in self._commit_paths and (note := self._commit_notes.get(sha)) is not None:
                files = [f["path"] for f in note.payload["files"]]
                if note.payload.get("n_files", 0) > len(files):  # the payload holds the first files only
                    rest = (self.ctx.attachment(note) or {}).get("remaining_files")
                    if rest is None:  # a commit stored before the rest was attached, as history.churn reads it
                        rest = self.ctx.git.commit_stats(sha)
                    files = sorted({*files, *(item[0] for item in rest)})  # items are (path, added, deleted)
                self._commit_paths[sha] = files
            paths.update(self._commit_paths.get(sha, ()))
        return paths

    def _change_entry(self, change: Note, detail: str) -> dict[str, Any]:
        p = change.payload
        pull = self.pull_by_number.get(p["pr_number"])
        return _entry(p["change_id"], change, p["title"], p["merged_at"], p["labels"], p["modules"], p["files"],
                      pull.payload["url"] if pull else "", detail)

    def _pull_entry(self, pull: Note, date: str, detail: str) -> dict[str, Any]:
        p = pull.payload
        change = self.change_of_pull.get(p["number"])
        return _entry(f"pr:{p['number']}", pull, p["title"], date, p["labels"],
                      change.payload["modules"] if change else (), change.payload["files"] if change else None,
                      p["url"], detail)

    # ---- the note ----

    def write(self) -> None:
        ctx, frame, window = self.ctx, self.ctx.frame, self.window
        figures: list[dict[str, Any]] = []
        candidates: list[dict[str, Any]] = []
        for part in (self._rules, self._merged, self._bugs, self._markers, self._reviews):
            figure, found = part()
            figures.append(figure)
            candidates.extend(found)
        candidates += (self._structure() + self._large() + self._team() + self._decisions() + self._findings()
                       + self._endpoints() + self._hotspots())
        candidates.sort(key=lambda c: (c["tier"], ORDER.index(c["type"])))
        breaks = figures[0]["value"]
        lines = self._lines()
        if not breaks:  # no new rule break: the first card shows the modules in a cycle (docs/adr/0346)
            figures[0] = self._cycles(lines["modules_in_cycle"]) or figures[0]
        payload = {
            "compare": self.before,
            "window": {"from_label": self.before, "to_label": self.after, "from_day": _weekday(window.start),
                       "to_day": _weekday(window.end), "from_commit": frame.commit_from,
                       "to_commit": frame.commit, "from_date": frame.date_from, "to_date": frame.date,
                       "events_from": _iso(window.start), "events_to": _iso(window.end),
                       "days": whole(round(window.length.total_seconds() / 86400, 1)), "changes": len(self.merged)},
            "figures": figures, "candidates": candidates, "lines": lines,
            "coverage": self._coverage(), "known": self._standing() + self.known,
            "landed": self._landed(candidates), "files": self._files(),
        }
        summary = (f"Facts between {self.before} and {self.after}: {count(len(self.merged), 'merged change')}, "
                   f"{count(breaks, 'new rule break') if breaks is not None else 'no written rules'}, "
                   f"{count(len(candidates), 'candidate')}.")
        # the rule checks, then the notes of the entries: the first entry of every candidate, then the second
        sources = [n.id for n in self.rule_checks]
        for position in range(MAX_ENTRIES):
            sources += [c["entries"][position]["note"] for c in candidates if position < len(c["entries"])]
        sources = list(dict.fromkeys(s for s in sources if s))[:MAX_SOURCES]
        if not sources:  # a quiet span of a repo without rules: the note still says what it rests on
            sources = [self.changes[-1][1].id if self.changes else ctx.inputs("change")[0].id]
        ctx.emit(ctx.note("news.facts", summary, [subject("repo", ctx.repo.name)], payload), sources=sources)

    # ---- key figures, each with its candidates ----

    def _rules(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        ctx, sides = self.ctx, (self.snap_from, self.snap_to)
        checks = [{n.payload["rule_id"]: n for n in ctx.inputs("rule.check", frame=side)} for side in sides]
        found = [{n.finding_key: n for n in ctx.inputs("finding.candidate", frame=side)
                  if n.payload["detector"] == "rule_violation" and n.finding_key} for side in sides]
        compared = sorted(set(checks[0]) & set(checks[1]))
        if not compared:
            return _figure("rule_breaks", "New rule breaks", "rule breaks", "No written rules found"), []
        self.rule_checks = [check[rule] for rule in compared for check in checks]
        new: list[tuple[dict[str, Any], int]] = []  # entry, rule breaks it stands for
        gone: list[tuple[dict[str, Any], int]] = []
        for rule in compared:
            was_check, now_check = checks[0][rule].payload, checks[1][rule].payload
            prefix = f"rule_violation:{rule}|"
            was, now = ({key: n for key, n in side.items() if key.startswith(prefix)} for side in found)

            def broken(key: str, note: Note, rule: str = rule, prefix: str = prefix) -> dict[str, Any]:
                modules = key[len(prefix):].split("|")
                imports = note.payload["measures"].get("edges")
                return _entry(f"rule:{rule}", note, note.payload["title"], modules=modules,
                              detail=f"{modules[0]} uses {modules[-1]} against the rule {rule}"
                                     + (f" with {count(imports, 'import')}" if imports else ""))

            if all(p["findings_written"] == p["module_pairs"] for p in (was_check, now_check)):
                # every module pair that breaks the rule is a finding at both snapshots: compare the pairs
                new += [(broken(key, now[key]), 1) for key in sorted(set(now) - set(was))]
                gone += [(broken(key, was[key]), 1) for key in sorted(set(was) - set(now))]
                kept = sorted(set(now) & set(was))
                imports = sum(now[key].payload["measures"].get("edges", 0) for key in kept)
                if kept:
                    self.known.append(f"{count(imports, 'import breaks', 'imports break')} the rule {rule}; "
                                      f"{'it is' if imports == 1 else 'they are'} not new")
                continue
            # the cap cut the findings on one side: only the true numbers of the rule can be compared
            before, after = was_check["violations"], now_check["violations"]
            moved = f"the rule {rule}: {_num(before)} on {self.then}, {_num(after)} now"
            if after > before:
                detail = f"{count(after - before, 'more import breaks', 'more imports break')} {moved}"
                new.append((_entry(f"rule:{rule}", checks[1][rule], detail, detail=detail), after - before))
            elif after < before:
                detail = f"{count(before - after, 'fewer import breaks', 'fewer imports break')} {moved}"
                gone.append((_entry(f"rule:{rule}", checks[1][rule], detail, detail=detail), before - after))
            if after and before:
                self.known.append(f"{count(after, 'import breaks', 'imports break')} the rule {rule} "
                                  f"({_num(before)} on {self.then})")
        value, left = sum(weight for _e, weight in new), sum(weight for _e, weight in gone)
        checked = f"{count(len(compared), 'rule')} checked"
        candidates = []
        if new:
            entries = [entry for entry, _w in new]
            candidates.append(_candidate(
                "rule-break", 1, ROLES, f"{count(value, 'new rule break')} since {self.then}", entries, unusual=True,
                direction="worse", value=value, unit="rule breaks",
                facts=[*(e["detail"] for e in entries[:FACT_ENTRIES]), checked]))
        if gone:
            entries = [entry for entry, _w in gone]
            candidates.append(_candidate(
                "rule-break", 2, ROLES,
                f"{count(left, 'rule break')} of {self.then} {'is' if left == 1 else 'are'} gone", entries,
                unusual=True, direction="better", value=left, unit="rule breaks",
                facts=[*(e["detail"] for e in entries[:FACT_ENTRIES]), checked]))
        state = "watch" if value else "better" if gone else "same"
        return _figure("rule_breaks", "New rule breaks", "rule breaks", checked, value, state=state), candidates

    def _cycles(self, line: list[dict[str, Any]]) -> dict[str, Any] | None:
        """The modules in a dependency cycle at the newer snapshot, of all modules, against the earlier one.
        ``line``: the same count at the snapshots of the last days. None when the newer snapshot has no count."""
        sides = []
        for side in (self.snap_to, self.snap_from):
            metrics = self.metrics[side]
            inside, modules = _in_cycle(metrics.get("repo.cycle_count")), metrics.get("repo.modules")
            sides.append((inside, whole(modules.payload["value"])) if inside is not None and modules else None)
        if sides[0] is None:
            return None
        (inside, modules), earlier = sides
        if earlier is None:
            hint, state = f"Not measured on {self.then}", "none"
        else:
            hint = f"{_num(earlier[0])} of {count(earlier[1], 'module')} on {self.then}"
            state = "watch" if inside > earlier[0] else "better" if inside < earlier[0] else "same"
        days = {point["date"]: point["value"] for point in line}  # two snapshots of one day: the later one
        points = [{"date": day, "value": value} for day, value in days.items()]
        return _figure("modules_in_cycle", "Modules in a dependency cycle", "modules", hint, inside, modules,
                       state=state, points=points)

    def _merged(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        times = [t for t, _n in self.changes]
        usual, _unusual = usual_count(times, self.window, times[0] if times else None)
        value = len(self.merged)
        # Many merged changes are no warning by themselves, so this figure is never marked
        return _figure("merged_changes", "Merged changes", "changes",
                       f"{count(value, 'change')} merged since {self.then}", value, usual=usual,
                       state=_state(value, usual, False), points=series(times, self.window.end)), []

    def _bugs(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        label = "New bug reports"
        if not self.issues:
            return _figure("bug_reports", label, "issues", "No issues on GitHub"), []
        bugs = [(t, n) for t, n in self.issues if any(name.lower() == "bug" for name in n.payload["labels"])]
        times = [t for t, _n in bugs]
        usual, unusual = usual_count(times, self.window, self.issues[0][0])
        inside = [n for t, n in reversed(bugs) if self.window.holds(t)]  # newest first
        value = len(inside)
        opened = f"{count(value, 'issue')} with the label bug opened since {self.then}"
        figure = _figure("bug_reports", label, "issues", opened, value, usual=usual,
                         state=_state(value, usual, unusual), points=series(times, self.window.end))
        if not inside:
            return figure, []
        facts = [opened]
        if usual and usual["basis"].startswith("median"):
            facts.append(f"{count(usual['value'], 'issue')} a day is usual ({usual['basis']})")
        elif usual:
            facts.append(f"{count(usual['value'], 'issue')} in {usual['basis']}")
        entries = [_entry(f"issue:{n.payload['number']}", n, n.payload["title"], n.payload["created_at"],
                          n.payload["labels"], url=n.payload["url"]) for n in inside]
        title = f"{count(value, 'new bug report')} since {self.then}"
        return figure, [_candidate("bug-reports", 3, ROLES, title, entries, unusual=unusual, value=value,
                                   unit="issues", usual=usual, facts=facts)]

    def _markers(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        label = "Pull requests opened with an AI marker"
        if not self.pulls:
            return _figure("ai_marker_prs", label, "pull requests", "No pull requests on GitHub"), []
        tools: dict[int, set[str]] = {}
        for signal in self.ctx.inputs("change.ai_signal"):
            kind, _, number = signal.payload["change_ref"].partition(":")
            if kind == "pr" and number.isdigit():
                tools.setdefault(int(number), set()).add(signal.payload["tool"])
        # counted by the day the pull request was opened. The date of a signal is the merge date for a merged one
        opened = [t for t, _n in self.pulls]
        marked = [(t, n) for t, n in self.pulls if n.payload["number"] in tools]
        times = [t for t, _n in marked]
        usual, unusual = usual_share(times, opened, self.window, opened[0])
        inside = [n for t, n in reversed(marked) if self.window.holds(t)]  # newest first
        value, of = len(inside), self.window.count(opened)
        authors = {n.payload["author"] for n in inside if n.payload["author"]}
        unusual = unusual and len(authors) >= AI_MIN_AUTHORS
        share = (f"{_num(value)} of {count(of, 'pull request')} opened since {self.then} "
                 f"{'carries' if 1 in (value, of) else 'carry'} an AI marker")
        figure = _figure("ai_marker_prs", label, "pull requests", share, value, of, usual,
                         _state(value, usual, unusual), series(times, self.window.end))
        if not inside:
            return figure, []
        merged_ids = {n.id for _t, n in self.merged_pulls}  # merged up to the later commit
        merged = sum(n.id in merged_ids for n in inside)
        facts = [share, f"{count(len(authors), 'author')} opened the marked pull request{'' if value == 1 else 's'}",
                 f"{_num(merged)} of the {count(value, 'marked pull request')} {'is' if 1 in (merged, value) else 'are'} "
                 "merged"]
        if usual:
            facts.append(f"In {usual['basis']}, {_num(usual['value'])} of {count(usual['of'], 'pull request')} "
                         "carried a marker")
        entries = [self._pull_entry(n, n.payload["created_at"],
                                    f"AI marker: {', '.join(sorted(tools[n.payload['number']]))}") for n in inside]
        title = f"{_num(value)} of {count(of, 'pull request')} opened with an AI marker"
        return figure, [_candidate("ai-marker", 3, ("cto",), title, entries, unusual=unusual, value=value, of=of,
                                   unit="pull requests", usual=usual, facts=facts)]

    def _reviews(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        label = "Merged without an approval"
        judged = [(t, n) for t, n in self.merged_pulls if n.payload.get("approved") is not None]
        self.reviews_fetched = bool(judged)
        if not judged:
            return _figure("unapproved_merges", label, "pull requests", "Reviews are not fetched"), []
        merged = [t for t, _n in judged]
        without = [(t, n) for t, n in judged if n.payload["approved"] is False]
        times = [t for t, _n in without]
        usual, unusual = usual_share(times, merged, self.window, merged[0])

        def files(pull: Note) -> int:
            change = self.change_of_pull.get(pull.payload["number"])
            return change.payload["files"] if change else 0

        inside = sorted((n for t, n in without if self.window.holds(t)),
                        key=lambda n: (-files(n), n.payload["number"]))  # largest change first
        value, of = len(inside), self.window.count(merged)
        # the fetch reads approvals for the last weeks only: the sentence names the days that were judged
        since = _day(max(self.window.start, merged[0]))
        share = (f"{_num(value)} of {count(of, 'pull request')} merged since {since} had no approval before the "
                 "merge")
        figure = _figure("unapproved_merges", label, "pull requests", share, value, of, usual,
                         _state(value, usual, unusual), series(times, self.window.end))
        if not inside:
            return figure, []
        facts = [share]
        if usual:
            facts.append(f"In {usual['basis']}, {_num(usual['value'])} of {count(usual['of'], 'pull request')} "
                         "had none")
        entries = [self._pull_entry(n, n.payload["merged_at"], "Merged without an approval"
                                    + (f"; {count(files(n), 'file path')} changed" if files(n) else ""))
                   for n in inside]
        title = f"{_num(value)} of {count(of, 'pull request')} merged without an approval"
        return figure, [_candidate("review", 3, ("cto",), title, entries, unusual=unusual, value=value, of=of,
                                   unit="pull requests", usual=usual, facts=facts)]

    # ---- candidates without a key figure ----

    def _structure(self) -> list[dict[str, Any]]:
        """New dependencies and cycles between modules, and what is gone. Never the number of references."""
        worse: list[tuple[int, Note, dict[str, Any]]] = []
        better: list[tuple[int, Note, dict[str, Any]]] = []
        counts: Counter[str] = Counter()
        for item in self.ctx.inputs("drift.item", frame=self.ctx.frame.key):
            p = item.payload
            measures, modules = p["measures"], p["modules"]
            src, dst = measures.get("src"), measures.get("dst")
            joined, left = measures.get("joined") or [], measures.get("left") or []
            size = count(len(modules), "module")

            def entry(detail: str, ref: str, item: Note = item) -> dict[str, Any]:
                return _entry(f"module:{ref}", item, item.payload["title"], modules=item.payload["modules"],
                              detail=detail)

            # The map of changes marks where the structure got worse: the modules that are new in a cycle and the
            # module that uses another one newly. The other members of a cycle that grew were in it before.
            if p["type"] == "cycle_merged":
                cycles = len(measures.get("modules_before") or [])
                counts["merges"] += 1
                self.grown.update(joined or modules)
                worse.append((0, item, entry(f"{cycles} dependency cycles merged into one of {size}", modules[0])))
            elif p["type"] == "cycle_added" and not joined:
                counts["cycles"] += 1
                self.grown.update(modules)
                worse.append((1, item, entry(f"New dependency cycle between {size}: {_listing(modules)}", modules[0])))
            elif p["type"] == "cycle_added":
                counts["joined"] += len(joined)
                self.grown.update(joined)
                worse.append((2, item, entry(f"{_listing(joined)} joined a dependency cycle that now has {size}",
                                             joined[0])))
            elif p["type"] == "new_usage":
                counts["usages"] += 1
                self.grown.add(src)
                worse.append((3, item, entry(f"{src} uses {dst} now; it did not on {self.then}", src)))
            elif p["type"] == "cycle_removed" and not left:
                counts["cycles_gone"] += 1
                better.append((0, item, entry(f"The dependency cycle between {_listing(modules)} is gone", modules[0])))
            elif p["type"] == "cycle_removed":
                counts["left"] += len(left)
                better.append((1, item, entry(f"{_listing(left)} left a dependency cycle", left[0])))
            elif p["type"] == "cycle_split":
                cycles = len(measures.get("modules_after") or [])
                counts["splits"] += 1
                better.append((2, item, entry(f"A dependency cycle of {size} split into {cycles} cycles", modules[0])))
            elif p["type"] == "edge_removed":
                counts["usages_gone"] += 1
                better.append((3, item, entry(f"{src} no longer uses {dst}", src)))

        def part(key: str, noun: str, plural: str) -> list[str]:
            return [count(counts[key], noun, plural)] if counts[key] else []

        def candidate(found: list[tuple[int, Note, dict[str, Any]]], parts: list[str], tier: int,
                      direction: str) -> list[dict[str, Any]]:
            if not found:
                return []
            found.sort(key=lambda f: (f[0], -f[1].payload["magnitude"], f[1].payload["title"], f[1].id))
            entries = [entry for _order, _item, entry in found]
            # no value: the title counts dependencies and modules, and one number for all of them would be a third
            return [_candidate("structure", tier, ROLES, f"Since {self.then}: {_listing(parts, len(parts))}", entries,
                               unusual=tier == 1, direction=direction,
                               facts=[e["detail"] for e in entries[:FACT_ENTRIES]])]

        return (candidate(worse, part("usages", "new dependency between modules", "new dependencies between modules")
                          + part("cycles", "new dependency cycle", "new dependency cycles")
                          + part("joined", "module joined a dependency cycle", "modules joined a dependency cycle")
                          + part("merges", "merge of dependency cycles", "merges of dependency cycles"), 1, "worse")
                + candidate(better, part("usages_gone", "dependency between modules is gone",
                                         "dependencies between modules are gone")
                            + part("cycles_gone", "dependency cycle is gone", "dependency cycles are gone")
                            + part("left", "module left a dependency cycle", "modules left a dependency cycle")
                            + part("splits", "dependency cycle split", "dependency cycles split"), 4, "better"))

    def _large(self) -> list[dict[str, Any]]:
        end = self.window.end
        recent = [n.payload["files"] for t, n in self.changes if end - LARGE_HISTORY < t <= end]
        if len(recent) < LARGE_MIN_CHANGES:
            return []
        cut = ceil(quantile(recent, LARGE_PERCENTILE))
        large = sorted((n for _t, n in self.merged if n.payload["files"] >= cut),
                       key=lambda n: (-n.payload["files"], n.payload["change_id"]))
        if not large:
            return []

        def size(change: Note) -> str:
            p = change.payload
            text = f"{count(p['files'], 'file path')} in {count(len(p['modules']), 'module')}"
            if self.hot:
                text += (f"; touched {_num(len(self._paths(change) & self.hot))} of the "
                         f"{count(len(self.hot), 'ranked hotspot file')}")
            return text

        def name(change: Note) -> str:
            p = change.payload
            return f"Pull request #{p['pr_number']}" if p["pr_number"] else f"Commit {p['change_id'].partition(':')[2]}"

        entries = [self._change_entry(n, size(n)) for n in large]
        title = (f"{count(len(large), 'merged change')} touched {count(cut, 'file path')} or more; "
                 f"{round(LARGE_PERCENTILE * 100)} of 100 changes of the last {LARGE_HISTORY.days} days touched fewer")
        # the size of a change counts paths without rename detection, so it can be above the number GitHub shows
        # One change is the unit of the Engineer. The CTO meets a large change when it went in without an approval:
        # the candidate "review" lists such merges, the largest first (docs/adr/0333)
        return [_candidate("large-change", 2, ("engineer",), title, entries, unusual=True, value=len(large),
                           unit="changes",
                           facts=[*(f"{name(n)} changed {size(n)}" for n in large[:LARGE_ENTRIES]),
                                  "A renamed file counts as two file paths"],
                           shown=LARGE_ENTRIES)]

    def _decisions(self) -> list[dict[str, Any]]:
        drafts = [n for n in self.ctx.inputs("adr")
                  if n.payload["adr_status"] == "proposed" and n.payload["origin"] == "derived"]
        if not drafts:
            return []
        # highest confidence first, then the newest date
        drafts.sort(key=lambda n: n.payload["date"] or "", reverse=True)
        drafts.sort(key=lambda n: -1.0 if n.confidence is None else n.confidence, reverse=True)
        entries = [_entry(f"adr:{n.payload['adr_id']}", n, n.payload["title"], n.payload["date"] or "") for n in drafts]
        title = (f"{count(len(drafts), 'decision was', 'decisions were')} derived from the changes and "
                 f"{'is' if len(drafts) == 1 else 'are'} not confirmed")
        return [_candidate("decision", 4, ROLES, title, entries, unusual=False, value=len(drafts), unit="drafts",
                           facts=[f"Draft{' of ' + e['date'][:10] if e['date'] else ''}: {e['title']}"
                                  for e in entries[:FACT_ENTRIES]])]

    def _team(self) -> list[dict[str, Any]]:
        """How the team reviews and talks, for the CTO, who asks what to raise with the team (docs/adr/0329).

        One entry per theme of ``team.harmony`` that carries a flag, in the words of that note: no sentence is
        written here. It is a standing item and no news: the themes compare calendar quarters, not the two ends of
        this window. It has no direction, since no signal behind it has an agreed good one, so it sets no mood.

        Only the flagged themes are read, and the note is named by no entry. That note changes with every merged
        pull request (it counts the running quarter too), and an entry that named it would make this note new
        each time, so ``briefing.today`` would ask its model again without anything to say.
        """
        harmony = next(iter(self.ctx.inputs("team.harmony")), None)
        if harmony is None:
            return []
        flagged = [t for t in harmony.payload.get("themes") or [] if t.get("flag") in ("look", "good")]
        quarter = next((s["latest"]["quarter"] for s in harmony.payload.get("signals") or []
                        if s["latest"].get("quarter")), None)
        if not flagged or not quarter:
            return []
        entries = [{**_entry(f"team:{t['id']}", None, f"{t['label']}: {t['reading']}", detail=t["sentence"]),
                    "flag": t["flag"], "question": t.get("question") or ""} for t in flagged]
        title = f"How the team worked together in {quarter}: {harmony.payload['headline']}"
        return [_candidate("team", 4, ("cto",), title, entries, unusual=False,
                           facts=[e["detail"] for e in entries])]

    def _findings(self) -> list[dict[str, Any]]:
        """Single findings that are new or gone. Never their number as a state: it is capped per detector.

        A key that is missing at one snapshot says something only when the thinker that wrote the finding also
        wrote findings at that snapshot (docs/adr/0189). The scanner import, for example, looks at the newest
        snapshot only, so none of its findings is new.

        A detector at its cap at one snapshot may have dropped there what looks new or gone, so it is left out. The
        cap is the one it ran with at that snapshot, and no recorded cap counts as the cap, as in rank.score.
        detector.rules writes up to the cap per rule, so a rule is left out on its own.
        """
        ctx = self.ctx
        names = (self.snap_from, self.snap_to)
        caps = ctx.finding_caps(list(names))
        sides = [[n for n in ctx.inputs("finding.ranked", frame=side) if n.payload["analysis_status"] == "analysed"]
                 for side in names]
        writer = {n.id: n.thinker for n in ctx.inputs("finding.candidate")}
        both = set.intersection(*({writer.get(n.payload["finding"]) for n in side} for side in sides))
        sides = [[n for n in side if writer.get(n.payload["finding"]) in both] for side in sides]
        # what each detector wrote, per cap: the candidates, as the cap counts them
        written = [Counter(_cap_group(n.payload["detector"], n.finding_key) for n in ctx.inputs("finding.candidate",
                                                                                                frame=side))
                   for side in names]

        def group(note: Note) -> tuple[str, str]:
            return _cap_group(note.payload["detector"], note.payload["finding_key"])

        def at_cap(found: tuple[str, str], side: int) -> bool:
            cap = caps.get(names[side], {}).get(found[0])
            return written[side][found] > 0 and (cap is None or written[side][found] >= cap)

        groups = {group(n) for side in sides for n in side}
        full = sorted(g for g in groups if at_cap(g, 0) or at_cap(g, 1))
        compared = sorted(g for g in groups - set(full) if g[0] not in LEFT_OUT_DETECTORS)
        was, now = ({n.payload["finding_key"]: n for n in side if group(n) in compared} for side in sides)

        def entries(keys: set[str], notes: dict[str, Note], detail: str) -> list[dict[str, Any]]:
            out = []
            for note in sorted((notes[key] for key in keys), key=lambda n: (n.payload["rank"], n.id)):
                about = next((s for s in note.subject if s["type"] in ("file", "module")), note.subject[0])
                out.append(_entry(f"{about['type']}:{about['ref']}", note, note.payload["title"],
                                  labels=[note.payload["detector"]],
                                  modules=[s["ref"] for s in note.subject if s["type"] == "module"],
                                  detail=detail.format(rank=note.payload["rank"])))
            return out

        new = entries(set(now) - set(was), now, "New; rank {rank} now")
        gone = entries(set(was) - set(now), was, "Gone; it was rank {rank} on " + self.then)
        if not new and not gone:
            return []
        detectors = sorted({detector for detector, _rule in compared})
        facts = [f"{count(len(detectors), 'detector')} compared: {', '.join(detectors)}"]
        if full:
            limits = {caps.get(side, {}).get(detector) for detector, _rule in full for side in names} - {None}
            limit = f" of {count(next(iter(limits)), 'finding')}" if len(limits) == 1 else ""
            per = "per detector and rule" if any(rule for _d, rule in full) else "per detector"
            facts.append(f"Not compared, at the limit{limit} {per}: "
                         + ", ".join(f"{detector} for the rule {rule}" if rule else detector for detector, rule in full))
        title = (f"{count(len(new), 'finding is', 'findings are')} new since {self.then}, "
                 f"{len(gone)} {'is' if len(gone) == 1 else 'are'} gone")
        return [_candidate("findings", 3, ("engineer",), title, new + gone, unusual=True, value=len(new),
                           unit="findings", facts=facts)]

    def _endpoints(self) -> list[dict[str, Any]]:
        items = sorted((n for n in self.ctx.inputs("drift.item", frame=self.ctx.frame.key)
                        if n.payload["type"] in API_TYPES),
                       key=lambda n: (API_TYPES.index(n.payload["type"]), n.payload["title"], n.id))
        if not items:
            return []
        entries = []
        for item in items:
            m = item.payload["measures"]
            entries.append(_entry(f"endpoint:{m['method']} {m['path']}", item, item.payload["title"],
                                  modules=item.payload["modules"],
                                  detail=f"Handler {m['handler']} in {m['file']}" if m.get("handler") else ""))
        added, removed, moved = (sum(n.payload["type"] == kind for n in items) for kind in API_TYPES)
        title = f"{count(added, 'endpoint')} added, {_num(removed)} removed and {_num(moved)} moved since {self.then}"
        return [_candidate("endpoints", 3, ("engineer",), title, entries, unusual=True, value=len(items),
                           unit="endpoints", facts=[e["title"] for e in entries[:FACT_ENTRIES]])]

    def _hotspots(self) -> list[dict[str, Any]]:
        touched = [(n, sorted(self._paths(n) & self.hot)) for _t, n in reversed(self.merged)] if self.hot else []
        touched = sorted(((n, paths) for n, paths in touched if paths), key=lambda item: -len(item[1]))
        if not touched:
            return []
        per_file = Counter(path for _n, paths in touched for path in paths)
        top = sorted(per_file, key=lambda path: (-per_file[path], path))[:FACT_ENTRIES]
        entries = [self._change_entry(n, f"Touched {count(len(paths), 'hotspot file')}: "
                                         f"{_listing([path.rsplit('/', 1)[-1] for path in paths])}")
                   for n, paths in touched]
        title = f"{_num(len(touched))} of {count(len(self.merged), 'merged change')} touched a hotspot file"
        # the ranking is cut per detector, so the number of its files is no state of the repository
        ranked = count(len(self.hot), "file of a ranked hotspot finding", "files of the ranked hotspot findings")
        return [_candidate("hotspot-change", 3, ("engineer",), title, entries, unusual=True, value=len(touched),
                           of=len(self.merged), unit="changes",
                           facts=[f"Hotspot files are the {ranked}",
                                  *(f"{count(per_file[path], 'change')} touched {path.rsplit('/', 1)[-1]}"
                                    for path in top)])]

    # ---- the rest of the payload ----

    def _lines(self) -> dict[str, list[dict[str, Any]]]:
        frames = _line_frames(self.ctx)
        notes = _line_notes(self.ctx, frames)
        lines: dict[str, list[dict[str, Any]]] = {
            "repo.module_edges": [], "repo.file_cycle_count": [], "modules_in_cycle": [], "repo.files": []}
        for frame in frames:
            found = notes.get(frame.key, {})
            values = {name: found[name].payload["value"] for name in lines if name in found}
            values["modules_in_cycle"] = _in_cycle(found.get("repo.cycle_count"))
            for name, value in values.items():
                if value is not None:
                    lines[name].append({"date": frame.date[:10], "label": frame.label, "value": whole(value)})
        return lines

    def _coverage(self) -> dict[str, list[str]]:
        compared = [count(len(self.merged), "merged change")]
        if self.rule_checks:
            compared.append(count(len(self.rule_checks) // 2, "rule"))
        rate = self.metrics[self.snap_to].get("repo.resolution_rate")
        if rate is not None and rate.payload["value"] is not None:
            compared.append(f"{floor(round(rate.payload['value'] * 100, 6))}% of imports resolved")
        return {"compared": compared,
                "not_covered": ["production", "CI results", *([] if self.reviews_fetched else ["reviews"])]}

    def _standing(self) -> list[str]:
        """How many modules sit in a dependency cycle: a state, no news."""
        sides = []
        for side in (self.snap_to, self.snap_from):
            metrics = self.metrics[side]
            inside, modules = _in_cycle(metrics.get("repo.cycle_count")), metrics.get("repo.modules")
            sides.append((inside, whole(modules.payload["value"])) if inside is not None and modules else None)
        if sides[0] is None:
            return []
        (inside, modules), earlier = sides[0], sides[1]
        then = f" ({_num(earlier[0])} of {_num(earlier[1])} on {self.then})" if earlier else ""
        return [f"{_num(inside)} of {count(modules, 'module')} {'sits' if 1 in (inside, modules) else 'sit'} in a "
                f"dependency cycle{then}"]

    # ---- data for two charts: never sent to a model, and no sentence is built from it ----

    def _landed(self, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Per module at the newer snapshot: its lines of code, the merged changes of the window that touched
        it, and the news that names it. A candidate that got better is no news for the map: it marks trouble.
        Of the structure the map marks ``self.grown`` only, not every member of a cycle that grew."""
        loc = Metrics(self.ctx, self.ctx.inputs("metric.value", frame=self.snap_to)).values("module.loc")
        changes = Counter(module for _t, n in self.merged for module in set(n.payload["modules"]))
        news: dict[str, set[str]] = {}
        for candidate in candidates:
            if candidate["type"] in CHART_NEWS and candidate["direction"] != "better":
                for module in self.grown if candidate["type"] == "structure" else candidate["modules"]:
                    news.setdefault(module, set()).add(candidate["type"])
        return [{"module": module, "loc": loc[module], "changes": changes[module],
                 "news": [type_ for type_ in CHART_NEWS if type_ in news.get(module, ())]} for module in sorted(loc)]

    def _files(self) -> list[dict[str, Any]]:
        """The files with the highest hotspot value at the newer snapshot and every file of a ranked hotspot
        finding there, each with its commits of twelve months, its functions plus decision points (the key
        ``complexity``), the rank of its hotspot finding and whether a merged change of the window touched it."""
        ctx = self.ctx
        metrics = Metrics(ctx, ctx.inputs("metric.value", frame=self.snap_to))
        hotspot = metrics.rows("file.hotspot")
        commits, complexity = metrics.rows("file.churn_12m"), metrics.rows("file.complexity")
        # a file has one hotspot finding at most. Without the file tables there is no chart
        ranks = {about["ref"]: note.payload["rank"] for note in ctx.inputs("finding.ranked", frame=self.snap_to)
                 if note.payload["detector"] == "hotspot"
                 for about in note.subject if about["type"] == "file" and about["ref"] in hotspot}
        chosen = {*sorted(hotspot, key=lambda path: (-hotspot[path], path))[:CHART_FILES], *ranks}
        touched = {path for _t, n in self.merged for path in self._paths(n)}
        return [{"path": path, "module": ctx.repo.module_of(path)[0], "commits": commits[path],
                 "complexity": complexity[path], "hotspot": ranks.get(path), "touched": path in touched}
                for path in sorted(chosen)]
