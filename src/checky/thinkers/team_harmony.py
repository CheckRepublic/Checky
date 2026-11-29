"""team.harmony: how the team reviews and talks in pull requests, per calendar quarter, at team level.

A ledger of signals, not a score (docs/adr/0314): a fast merge can be a rubber stamp and a change request can be
care, so no signal alone has an agreed good direction and any weighting would be made up. Each signal states its
value in the latest full quarter and its movement against the median of up to four full quarters before it. On top
of them four themes (review spread, review depth, flow, tone) read several signals together by fixed rules into a
short reading that may flag a concern or a positive, and a headline counts those flags. Only themes judge.

The base is the pull requests opened by people that have a review record (change.review), as on the bonus page.
Collaboration signals come from those records, and the ones about who reviews whom from the logins of github.review.
Tone signals come from github.discussion (reactions and emoji, counted) and comment.tone (the decision model, one
answer per sampled comment). No model takes part here. Without comment.tone notes (``--llm off``) the tone shares
are not measured and say so.

Logins are read to count people and pairs, and never written: the note holds no login, no name and no row per
person. A quarter with fewer than ``min_people`` active people states nothing, because in a very small team a
team figure points at a person.
"""

from __future__ import annotations

from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any

from checky.board.model import Note, subject
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers._quarters import _date, _iso, _next_quarter, _quarter_start, _ratio

BASELINE_QUARTERS = 4
SOURCE_LIMIT = 50  # DERIVED_EXPORT_LIMIT of export.py; the export follows none of these links anyway
SETTINGS = ("min_people", "min_pull_requests", "min_comments", "min_signs", "tone_min_confidence", "level_band",
            "tone_sample_per_quarter")
TONES = ("warm", "neutral", "tense")
# id, label, group, unit, threshold that decides whether the value is stated
SIGNALS = (
    ("reviewers_per_pr", "Reviewers per pull request", "collaboration", "per pull request", "pull_requests"),
    ("share_people_reviewing", "Share of active people who review others", "collaboration", "share", "pull_requests"),
    ("effective_reviewers", "Effective number of reviewers", "collaboration", "people", "pull_requests"),
    ("share_changes_requested", "Pull requests with a change request", "collaboration", "share", "pull_requests"),
    ("threads_per_pr", "Review threads per pull request", "collaboration", "per pull request", "pull_requests"),
    ("comments_per_100_lines", "Inline review comments per 100 changed lines", "collaboration", "per 100 lines",
     "pull_requests"),
    ("share_self_merged", "Merged by their author", "collaboration", "share", "pull_requests"),
    ("share_without_approval", "Merged without an approval", "collaboration", "share", "pull_requests"),
    ("share_thin", "Thinly reviewed", "collaboration", "share", "pull_requests"),
    ("median_minutes_to_merge", "Time from opening to merge, median", "collaboration", "minutes", "pull_requests"),
    ("share_positive_signs", "Positive among reactions and emoji", "tone", "share", "signs"),
    ("share_warm", "Comments read as warm", "tone", "share", "judged"),
    ("share_tense", "Comments read as tense", "tone", "share", "judged"),
    ("share_thanks", "Comments that thank or praise", "tone", "share", "judged"),
)


def movement(latest: float | None, baseline: float | None, band: float) -> str:
    """Up or down against the baseline, or level within ``band`` of it: relative, and absolute on a zero baseline."""
    if latest is None or baseline is None:
        return "not_enough_data"
    if baseline == 0:
        # A relative band around zero is no band: one tense comment in thirty would count as up. As an absolute
        # step it suits the shares; for counts and minutes 0.05 is so small that any real change still moves.
        return "level" if round(abs(latest), 9) <= band else "up" if latest > 0 else "down"
    # rounded, so a change of exactly the band is inside it despite the float error
    if round(abs(latest - baseline) / abs(baseline), 9) <= band:
        return "level"
    return "up" if latest > baseline else "down"


def effective_count(pairs: list[str]) -> float | None:
    """1 / sum of squared shares: how many reviewers the review work is spread over as if they shared it evenly."""
    if not pairs:
        return None
    counts = Counter(pairs).values()
    return 1 / sum((c / len(pairs)) ** 2 for c in counts)


def judged_tones(tones: list[dict], settings: dict) -> list[dict]:
    """The answers that count: a tone other than unclear, with at least ``tone_min_confidence``."""
    return [t for t in tones if t["tone"] in TONES and (t["confidence"] or 0) >= settings["tone_min_confidence"]]


def _label(start) -> str:
    return f"{start.year}-Q{(start.month - 1) // 3 + 1}"


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


class TeamHarmony(Thinker):
    id = "team.harmony"
    version = "1.0.0"
    type = "deterministic"
    level = 2
    stage = 5
    frame = "repo"
    consumes = needs("change.review") + optional("github.review", "github.discussion", "comment.tone")
    produces = ("team.harmony",)

    def fingerprint(self, ctx: RunContext) -> Any:
        settings = ctx.settings["ranking"]["harmony"]
        return {"history_since": ctx.repo.history_since, **{key: settings[key] for key in SETTINGS}}

    def run(self, ctx: RunContext) -> None:
        settings = ctx.settings["ranking"]["harmony"]
        start = _date(ctx.repo.history_since)
        records = sorted((n for n in ctx.inputs("change.review")
                          if not n.payload["bot"] and _date(n.payload["merged_at"]) >= start),
                         key=lambda n: (n.payload["merged_at"], n.payload["change_id"]))
        if not records:
            ctx.log("no pull request of a person with a review record since history_since, no note")
            return
        end = _date(records[-1].payload["merged_at"])
        reviews = {n.payload["number"]: n.payload for n in ctx.inputs("github.review")}
        discussions = {n.payload["number"]: n.payload for n in ctx.inputs("github.discussion")}
        base = {n.payload["pr_number"] for n in records}
        tones: dict[int, list[dict]] = {}
        for note in ctx.inputs("comment.tone"):
            if note.payload["number"] in base:
                tones.setdefault(note.payload["number"], []).append(note.payload)
        quarters, by_quarter = [], {}
        begin = _quarter_start(start)
        while begin <= end:
            stop = _next_quarter(begin)
            inside = [n for n in records if begin <= _date(n.payload["merged_at"]) < stop]
            quarter = self._quarter(settings, begin, stop, start, end, inside, reviews, discussions, tones)
            quarters.append(quarter)
            by_quarter[quarter["quarter"]] = inside
            begin = stop
        full = [q for q in quarters if not q["partial"]]
        latest = full[-1] if full else None
        signals = [self._signal(spec, latest, full, settings, bool(reviews), bool(tones)) for spec in SIGNALS]
        for quarter in quarters:
            del quarter["_bases"]  # only the reasons read it
        tone_notes = [p for notes in tones.values() for p in notes]
        models = Counter(p["model"] for p in tone_notes if p.get("model"))
        coverage = {
            "pull_requests": len(records),
            "with_discussion": sum(n in discussions for n in base),
            "comments": sum(discussions[n]["comments_people"] for n in base if n in discussions),
            "comments_judged": len(judged_tones(tone_notes, settings)),
            "bot_comments": sum(discussions[n]["comments_bots"] for n in base if n in discussions),
        }
        payload = {
            "window_from": ctx.repo.history_since, "window_to": _iso(end),
            "rule": _rule(settings),
            "thresholds": {**{key: settings[key] for key in SETTINGS}, "baseline_quarters": BASELINE_QUARTERS},
            "caveats": self._caveats(coverage, latest, settings, bool(tones)),
            "tone_model": min(models, key=lambda m: (-models[m], m)) if models else None,
            "coverage": coverage, "signals": signals, "quarters": quarters,
        }
        payload["themes"] = read_themes(signals)
        payload["headline"] = headline(payload["themes"])
        moved = [s for s in signals if s["movement"] in ("up", "down")]
        summary = (f"Team harmony in {latest['quarter']}: {len(moved)} of {len(signals)} signals moved against the "
                   "quarters before." if latest else
                   "Team harmony has no full quarter yet, so no signal states a value.")
        sources = sorted(by_quarter.get(latest["quarter"], []) if latest else records, key=lambda n: n.id)
        ctx.emit(ctx.note("team.harmony", summary, [subject("repo", ctx.repo.name)], payload,
                          valid_from=_iso(end)), sources=(sources or records)[:SOURCE_LIMIT])
        ctx.log(f"{len(quarters)} quarters, latest full {latest['quarter'] if latest else 'none'}, "
                f"{coverage['comments_judged']} judged comments")

    @staticmethod
    def _quarter(settings, begin, stop, start, end, inside: list[Note], reviews, discussions, tones) -> dict[str, Any]:
        people = [n.payload for n in inside]
        numbers = [p["pr_number"] for p in people]
        logins = [reviews[n] for n in numbers if n in reviews]
        authors = {p["author"] for p in people if p["author"]}
        reviewers = {r for row in logins for r in row["reviewers"] if r != row["author"]}
        active = authors | reviewers
        pairs = [r for row in logins for r in row["reviewers"] if r != row["author"]]
        lines = sum(p["changed_lines"] for p in people)
        minutes = [p["minutes_to_merge"] for p in people if p["minutes_to_merge"] is not None]
        found = [discussions[n] for n in numbers if n in discussions]
        positive = sum(d["reactions_positive"] + d["emoji_positive"] for d in found)
        negative = sum(d["reactions_negative"] + d["emoji_negative"] for d in found)
        judged = judged_tones([t for n in numbers for t in tones.get(n, [])], settings)
        n_prs = len(people)
        # every review record with logins: without them a share of people cannot be counted
        with_logins = len(logins) == n_prs and n_prs > 0
        values = {
            "reviewers_per_pr": _ratio(sum(p["reviewers"] for p in people), n_prs),
            "share_people_reviewing": _ratio(len(reviewers), len(active)) if with_logins else None,
            "effective_reviewers": effective_count(pairs) if with_logins else None,
            "share_changes_requested": _ratio(sum(p["changes_requested"] > 0 for p in people), n_prs),
            "threads_per_pr": _ratio(sum(p["review_threads"] for p in people), n_prs),
            "comments_per_100_lines": _ratio(sum(p["review_comments"] for p in people) * 100, lines),
            "share_self_merged": _ratio(sum(p["self_merge"] for p in people), n_prs),
            "share_without_approval": _ratio(sum(p["approvals"] == 0 for p in people), n_prs),
            "share_thin": _ratio(sum(p["thin"] for p in people), n_prs),
            "median_minutes_to_merge": median(minutes) if minutes else None,
            "share_positive_signs": _ratio(positive, positive + negative),
            "share_warm": _ratio(sum(t["tone"] == "warm" for t in judged), len(judged)),
            "share_tense": _ratio(sum(t["tone"] == "tense" for t in judged), len(judged)),
            "share_thanks": _ratio(sum((t["thanks"] or 0) >= 0.5 for t in judged), len(judged)),
        }
        bases = {"pull_requests": n_prs, "signs": positive + negative, "judged": len(judged)}
        n = {sid: bases[basis] for sid, *_rest, basis in SIGNALS}
        n["share_people_reviewing"] = len(active) if with_logins else 0
        n["effective_reviewers"] = len(pairs) if with_logins else 0
        enough = len(active) >= settings["min_people"]
        minimum = {"pull_requests": settings["min_pull_requests"], "signs": settings["min_signs"],
                   "judged": settings["min_comments"]}
        stated = {sid: _round(values[sid]) if enough and bases[basis] >= minimum[basis] else None
                  for sid, *_rest, basis in SIGNALS}
        # a quarter of too few people states no count either: the base of share_people_reviewing is the headcount,
        # and the number of pull requests and pairs would point at the few people there were
        return {"quarter": _label(begin), "from": _iso(max(begin, start)), "to": _iso(min(stop, end)),
                "partial": begin < start or end < stop, "enough_people": enough,
                "merged_pull_requests": n_prs if enough else 0, "values": stated, "n": n if enough else {},
                "_bases": bases}

    @staticmethod
    def _signal(spec, latest, full, settings, has_logins: bool, has_tone: bool) -> dict[str, Any]:
        sid, label, group, unit, basis = spec
        signal = {"id": sid, "label": label, "group": group, "unit": unit,
                  "latest": {"quarter": None, "value": None, "n": 0}, "baseline": None,
                  "movement": "not_enough_data", "reason": ""}
        if latest is None:
            signal["reason"] = "The window holds no full quarter yet."
            return signal
        value, n = latest["values"][sid], latest["n"].get(sid, 0)
        signal["latest"] = {"quarter": latest["quarter"], "value": value, "n": n}
        if value is None:
            signal["reason"] = _missing(sid, basis, latest, settings, has_logins, has_tone)
            return signal
        # the four quarters right before, not the last four with a value: a gap must not reach further back
        earlier = [q["values"][sid] for q in full[:-1][-BASELINE_QUARTERS:] if q["values"][sid] is not None]
        if not earlier:
            signal["reason"] = f"No full quarter before {latest['quarter']} states this value, so there is no baseline."
            return signal
        signal["baseline"] = _round(median(earlier))
        signal["movement"] = movement(value, signal["baseline"], settings["level_band"])
        return signal

    @staticmethod
    def _caveats(coverage, latest, settings, has_tone: bool) -> list[str]:
        caveats = [
            "These measures describe the review and comment activity GitHub recorded, not how the team feels.",
            "A tone is one model's reading of one comment, without the conversation around it.",
            "Talks, chat and pair work leave no trace here.",
            "Reactions include people outside the team who read the pull request.",
            f"Pull requests opened by bots are left out, and a quarter with fewer than {settings['min_people']} "
            "active people states no value.",
        ]
        if has_tone:
            caveats.insert(2, f"The tone was judged for {coverage['comments_judged']} of {coverage['comments']} "
                              f"comments, a sample of at most {settings['tone_sample_per_quarter']} per quarter.")
        else:
            caveats.insert(2, "The tone of comments was not measured: no decision model answer is on the board.")
        if latest is None:
            caveats.append("The window holds no full quarter yet.")
        return caveats


def _rule(settings: dict) -> str:
    band = f"{settings['level_band'] * 100:g}%"
    return (f"Calendar quarters by merge date, over the pull requests people opened that have a review record; a "
            f"quarter with fewer than {settings['min_people']} active people states nothing. A value needs "
            f"{settings['min_pull_requests']} pull requests, {settings['min_signs']} positive or negative reactions "
            f"and emoji, or {settings['min_comments']} judged comments (confidence at least "
            f"{settings['tone_min_confidence']:g}); the baseline is the median of up to {BASELINE_QUARTERS} full "
            f"quarters before the latest one, and a value within {band} of it is level (on a baseline of zero, a "
            f"value within {settings['level_band']:g} of it).")


def _missing(sid: str, basis: str, quarter: dict, settings: dict, has_logins: bool, has_tone: bool) -> str:
    name = quarter["quarter"]
    if not quarter["enough_people"]:
        return (f"Fewer than {settings['min_people']} people opened or reviewed a pull request in {name}, "
                "so the quarter states nothing.")
    bases = quarter["_bases"]
    if basis == "pull_requests":
        if bases["pull_requests"] < settings["min_pull_requests"]:
            return (f"Only {bases['pull_requests']} pull requests of people were merged in {name}, fewer than "
                    f"{settings['min_pull_requests']}.")
        if sid in ("share_people_reviewing", "effective_reviewers"):
            return (f"Not every pull request of {name} has a review record with its reviewers." if has_logins else
                    "No review record names the reviewers, so people cannot be counted.")
        return f"No pull request of {name} gives this value."
    if basis == "signs":
        return (f"Only {bases['signs']} positive or negative reactions and emoji in {name}, fewer than "
                f"{settings['min_signs']}.")
    if not has_tone:
        return "The tone of comments was not measured: no decision model answer is on the board."
    return f"Only {bases['judged']} judged comments in {name}, fewer than {settings['min_comments']}."




# ---------------------------------------------------------------------------------------------------------------
# Themes: a reading of several signals together, by fixed rules (docs/adr/0314)
#
# The signals stay neutral; only a theme carries a judgement, and only by the rules below. Each rule reads the
# movements of its signals ({signal id: movement}) and, for its sentence, the baseline and latest value of each
# ({signal id: (baseline, latest)}). A signal without enough data gives no sign. No model takes part, and no text
# here can hold a login: every sentence is a fixed template filled with signal names and numbers.
# dashboard/scripts/harmonyThemes.mjs is a port for the sample; tests/fixtures/harmony_themes_cases.json holds the
# cases both must answer alike, so a change here goes there too.
# ---------------------------------------------------------------------------------------------------------------

# id, label, signals listed with the theme. The dashboard test reads this block by regex.
THEMES = (
    ("spread", "Review spread", ("reviewers_per_pr", "share_people_reviewing", "effective_reviewers")),
    ("depth", "Review depth", ("comments_per_100_lines", "threads_per_pr", "share_thin", "share_without_approval",
                               "share_self_merged", "share_changes_requested")),
    ("flow", "Flow", ("median_minutes_to_merge",)),
    ("tone", "Tone", ("share_warm", "share_tense", "share_thanks", "share_positive_signs")),
)
DISCUSSION = ("comments_per_100_lines", "threads_per_pr")
# merging around review: more of these is a shallow sign that fewer comments alone cannot give
BYPASS = ("share_thin", "share_without_approval", "share_self_merged")
# reactions and emoji are no reading of what people wrote, so only these decide a tone
COMMENT = ("share_warm", "share_tense", "share_thanks")
KIND = ("share_warm", "share_thanks")
NOT_ENOUGH, NOT_MEASURED, FIRST_READING = "Not enough data", "Not measured", "First reading"
UNREADABLE = (NOT_ENOUGH, NOT_MEASURED, FIRST_READING)
SHALLOWER, DEEPER = "Getting shallower", "Getting deeper"
QUESTIONS = {
    "spread": "Is review work resting on fewer people than before?",
    "depth": "Is review getting lighter than the team would choose, for example through more merges without an "
             "approval?",
    "flow": "What holds pull requests up on their way to merge?",
    "tone": "Has something made review discussions harder lately?",
}
NOUNS = {
    "reviewers_per_pr": "reviewers per pull request",
    "share_people_reviewing": "the share of active people who review others",
    "effective_reviewers": "the effective number of reviewers",
    "share_changes_requested": "the share with a change request",
    "threads_per_pr": "review threads per pull request",
    "comments_per_100_lines": "inline comments per 100 changed lines",
    "share_self_merged": "the share merged by their author",
    "share_without_approval": "the share merged without an approval",
    "share_thin": "the share thinly reviewed",
    "median_minutes_to_merge": "the median time to merge",
    "share_positive_signs": "the positive share of reactions and emoji",
    "share_warm": "the share of comments read as warm",
    "share_tense": "the share of comments read as tense",
    "share_thanks": "the share of comments that thank or praise",
}
# the depth theme lists the change requests too, so its sentences say which five signals the rule reads
USES = {"depth": " (comments, threads, thin reviews, merges without an approval and merges by their author)"}
UNITS = {sid: unit for sid, _label, _group, unit, _basis in SIGNALS}
NUMBER_WORDS = ("no", "one", "two", "three", "four", "five", "six")
ND = "not_enough_data"

Moves = dict[str, str]
Figures = dict[str, tuple[float | None, float | None]]


def _fixed(value: float, digits: int) -> str:
    """JavaScript's toFixed: half away from zero on the exact binary value, so the port writes the same digits."""
    return str(Decimal(value).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def _minutes(value: float) -> str:
    # the unit follows the rounded figure, so 59.6 minutes reads "1.0 h" and not "60 min"
    if float(_fixed(value, 0)) < 60:
        return f"{_fixed(value, 0)} min"
    if float(_fixed(value / 60, 1)) < 48:
        return f"{_fixed(value / 60, 1)} h"
    return f"{_fixed(value / 1440, 1)} d"


def format_pair(sid: str, *values: float) -> list[str]:
    """Values of one signal for one sentence, at one precision: "0.4%" and "1.2%", "2.00" and "2.40"."""
    unit = UNITS.get(sid, "")
    if unit == "share":
        digits = 1 if any(0 < abs(v) * 100 < 1 for v in values) else 0
        return [f"{_fixed(v * 100, digits)}%" for v in values]
    if unit == "minutes":
        return [_minutes(v) for v in values]
    if all(float(v).is_integer() for v in values):
        return [str(int(v)) for v in values]
    digits = 2 if max(abs(v) for v in values) < 10 else 1
    return [_fixed(v, digits) for v in values]


def format_value(sid: str, value: float) -> str:
    return format_pair(sid, value)[0]


def _word(n: int) -> str:
    return NUMBER_WORDS[n] if n < len(NUMBER_WORDS) else str(n)


def _count(n: int, one: str, many: str) -> str:
    return f"{_word(n)} {one if n == 1 else many}"


def _join(parts: list[str]) -> str:
    if len(parts) <= 2:
        return ", and ".join(parts)
    return f"{', '.join(parts[:-1])}, and {parts[-1]}"


def _signed(ids, moves: Moves) -> list[str]:
    return [sid for sid in ids if moves.get(sid, ND) != ND]


def _of(ids, moves: Moves, way: str) -> list[str]:
    return [sid for sid in ids if moves.get(sid) == way]


def _step(sid: str, moves: Moves, figures: Figures) -> str:
    """ "the median time to merge fell from 19.0 h to 10.7 h" """
    before, now = figures.get(sid, (None, None))
    way = moves.get(sid, ND)
    verb = {"up": "rose", "down": "fell", "level": "held level"}.get(way, "has no comparison")
    if way in ("up", "down") and before is not None and now is not None:
        start, end = format_pair(sid, before, now)
        return f"{NOUNS[sid]} {verb} from {start} to {end}"
    if way == "level" and now is not None:
        return f"{NOUNS[sid]} held level at {format_value(sid, now)}"
    return f"{NOUNS[sid]} {verb}"


def _also(n: int, what: str) -> str:
    return f"{_count(n, 'more signal', 'more signals')} also {'points' if n == 1 else 'point'} to {what}"


def _steps(ids: list[str], moves: Moves, figures: Figures, also: str = "", limit: int = 2) -> str:
    """The first ``limit`` steps with their figures, the rest counted by what they point to."""
    parts = [_step(sid, moves, figures) for sid in ids[:limit]]
    if len(ids) > limit:
        parts.append(_also(len(ids) - limit, also))
    return _join(parts)


def _rest(ids, moved, moves: Moves) -> str:
    """What the signals that did not move did: level only where they are level, and plainly when they cannot say."""
    level = [sid for sid in ids if sid not in moved and moves.get(sid) == "level"]
    open_ = [sid for sid in ids if sid not in moved and moves.get(sid, ND) == ND]
    parts = [f"{_count(len(level), 'other signal', 'other signals')} held level"] if level else []
    if open_:
        has = "has" if len(open_) == 1 else "have"
        parts.append(f"{_word(len(open_))} {has} no comparison yet" if level else
                     f"{_count(len(open_), 'other signal', 'other signals')} {has} no comparison yet")
    return " and ".join(parts)


def _held(ids, moves: Moves, what: str) -> str:
    level, open_ = len(_of(ids, moves, "level")), len(ids) - len(_signed(ids, moves))
    if not open_:
        return f"Each of the {_word(len(ids))} {what} held level with the quarters before"
    has = "has" if open_ == 1 else "have"
    return (f"{_word(level).capitalize()} of the {_word(len(ids))} {what} held level with the quarters before, and "
            f"{_word(open_)} {has} no comparison yet")


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


def _theme(tid: str, reading: str, flag: str, sentence: str, ask: bool = True) -> dict[str, Any]:
    label, signals = next((label, list(ids)) for theme, label, ids in THEMES if theme == tid)
    return {"id": tid, "label": label, "reading": reading, "flag": flag, "sentence": _sentence(sentence),
            "question": QUESTIONS[tid] if flag == "look" and ask else "", "signals": signals}


def _too_few(tid: str, ids, moves: Moves) -> dict[str, Any]:
    signed = len(_signed(ids, moves))
    found = "None" if signed == 0 else f"Only {_word(signed)}"
    return _theme(tid, NOT_ENOUGH, "none", f"{found} of the {_word(len(ids))} signals the reading uses"
                                           f"{USES.get(tid, '')} can be compared with earlier quarters, and it needs two")


def read_spread(moves: Moves, figures: Figures) -> dict[str, Any]:
    ids = THEMES[0][2]
    if len(_signed(ids, moves)) < 2:
        return _too_few("spread", ids, moves)
    up, down = _of(ids, moves, "up"), _of(ids, moves, "down")
    rest = _rest(ids, up + down, moves)
    tail = f", while {rest}" if rest else ""
    if len(up) >= 2 and not down:
        return _theme("spread", "Broadening", "good", _steps(up, moves, figures, limit=3) + tail)
    if len(down) >= 2 and not up:
        return _theme("spread", "Narrowing", "look", _steps(down, moves, figures, limit=3) + tail)
    if not up and not down:
        return _theme("spread", "Steady", "none", _held(ids, moves, "signals the reading uses"))
    if up and down:
        text = (f"{_steps(up, moves, figures, limit=3)}, while {_steps(down, moves, figures, limit=3)}"
                + (f", and {rest}" if rest else ""))
        return _theme("spread", "Mixed", "none", text)
    return _theme("spread", "Mixed", "none", _steps(up or down, moves, figures, limit=3) + tail)


def read_depth(moves: Moves, figures: Figures) -> dict[str, Any]:
    ids = DISCUSSION + BYPASS
    if len(_signed(ids, moves)) < 2:
        return _too_few("depth", ids, moves)
    # bypass signals first: they are what the readings hinge on, so the sentence names them before the comments
    shallow = _of(BYPASS, moves, "up") + _of(DISCUSSION, moves, "down")
    deep = _of(BYPASS, moves, "down") + _of(DISCUSSION, moves, "up")
    if len(shallow) >= 2 and len(shallow) > len(deep) and set(shallow) & set(BYPASS):
        return _theme("depth", SHALLOWER, "look", _steps(shallow, moves, figures, "shallower review"))
    if len(deep) >= 2 and len(deep) > len(shallow) and set(deep) & set(BYPASS):
        return _theme("depth", DEEPER, "good", _steps(deep, moves, figures, "deeper review"))
    if not shallow and not deep:
        return _theme("depth", "Steady", "none", _held(ids, moves, f"signals the reading uses{USES['depth']}"))
    if shallow and deep:
        text = f"{_step(shallow[0], moves, figures)}, while {_step(deep[0], moves, figures)}"
        more, fewer = len(shallow) - 1, len(deep) - 1
        if more and fewer:
            text += f", and {_also(more, 'shallower review')} and {_word(fewer)} more to deeper review"
        elif more or fewer:
            text += f", and {_also(more, 'shallower review') if more else _also(fewer, 'deeper review')}"
        return _theme("depth", "Mixed", "none", text)
    side, what = (shallow, "shallower review") if shallow else (deep, "deeper review")
    text = _steps(side, moves, figures, what)
    if set(side) & set(BYPASS):
        rest = _rest(ids, side, moves)
        return _theme("depth", "Mixed", "none", text + (f", while {rest}" if rest else ""))
    # quieter reviews alone can mean cleaner changes, so they are not read as shallower; say whether the merges
    # around review could back that up
    if _signed(BYPASS, moves):
        return _theme("depth", "Mixed", "none", f"{text}, with no {'rise' if shallow else 'fall'} in merges around "
                                                "review")
    return _theme("depth", "Mixed", "none", f"{text}; merges around review have no comparison yet")


def read_flow(moves: Moves, figures: Figures, depth: str, reason: str = "") -> dict[str, Any]:
    sid = "median_minutes_to_merge"
    way = moves.get(sid, ND)
    step = _step(sid, moves, figures)
    if way == ND:
        return _theme("flow", NOT_ENOUGH, "none", reason or "The median time to merge cannot be compared with "
                                                            "earlier quarters")
    if way == "down":
        if depth == SHALLOWER:
            return _theme("flow", "Faster", "none", f"{step}, together with shallower reviews")
        # speed counts as good only when review held or deepened; with depth unclear it is left unjudged
        return _theme("flow", "Faster", "good" if depth in ("Steady", DEEPER) else "none", step)
    if way == "up":
        if depth == DEEPER:
            return _theme("flow", "Slower", "none", f"{step}, with the time going into deeper reviews")
        return _theme("flow", "Slower", "look", step)
    return _theme("flow", "Steady", "none", step)


def _first_reading(figures: Figures) -> str:
    latest = {sid: figures.get(sid, (None, None))[1] for sid in COMMENT}
    parts = []
    if latest["share_warm"] is not None:
        parts.append(f"{format_value('share_warm', latest['share_warm'])} of judged comments read as warm")
    if latest["share_tense"] is not None:
        lead = "as tense" if parts else "of judged comments read as tense"
        parts.append(f"{format_value('share_tense', latest['share_tense'])} {lead}")
    if not parts and latest["share_thanks"] is not None:
        parts.append(f"{format_value('share_thanks', latest['share_thanks'])} of judged comments thank or praise")
    return " and ".join(parts)


def read_tone(moves: Moves, figures: Figures, reason: str = "") -> dict[str, Any]:
    tense = moves.get("share_tense", ND)
    if not _signed(COMMENT, moves):
        first = _first_reading(figures)
        if first:
            return _theme("tone", FIRST_READING, "none", f"{first}, and there is no earlier quarter to compare with")
        text = reason or "The tone of comments was not measured"
        if not text.startswith("The tone of comments was not measured"):
            text = f"The tone of comments was not measured: {text[:1].lower()}{text[1:]}"
        text = text.rstrip(".")
        if _signed(("share_positive_signs",), moves):
            text += f"; {_step('share_positive_signs', moves, figures)}"
        return _theme("tone", NOT_MEASURED, "none", text)
    up, down = _of(KIND, moves, "up"), _of(KIND, moves, "down")
    calmer = ["share_tense"] if tense == "down" else []
    if tense == "up":
        others = up + down
        tail = f", while {_steps(others, moves, figures)}" if others else ""
        return _theme("tone", "More tense", "look", _step("share_tense", moves, figures) + tail)
    if up and down:
        also = f", and {_step('share_tense', moves, figures)}" if calmer else ""
        return _theme("tone", "Mixed", "none", f"{_step(up[0], moves, figures)}, while "
                                               f"{_step(down[0], moves, figures)}{also}")
    if up:
        return _theme("tone", "Warmer", "good", _steps(up + calmer, moves, figures, limit=3))
    if tense == "down" and not down:
        rest = _rest(COMMENT, ["share_tense"], moves)
        return _theme("tone", "Calmer", "good", _step("share_tense", moves, figures) + (f", while {rest}" if rest
                                                                                          else ""))
    if down:
        return _theme("tone", "Cooler", "none", _steps(down + calmer, moves, figures, limit=3))
    text = _held(COMMENT, moves, "comment signals")
    if moves.get("share_positive_signs") in ("up", "down"):
        text += f"; {_step('share_positive_signs', moves, figures)}"
    return _theme("tone", "Steady", "none", text)


def read_themes(signals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The four themes, in order, from the signals of the note."""
    moves = {s["id"]: s["movement"] for s in signals}
    figures = {s["id"]: (s["baseline"], s["latest"]["value"]) for s in signals}
    reasons = {s["id"]: s["reason"] for s in signals}
    depth = read_depth(moves, figures)
    tone_reason = next((reasons[sid] for sid in (*COMMENT, "share_positive_signs") if reasons.get(sid)), "")
    return [read_spread(moves, figures), depth,
            read_flow(moves, figures, depth["reading"], reasons.get("median_minutes_to_merge", "")),
            read_tone(moves, figures, tone_reason)]


def headline(themes: list[dict[str, Any]]) -> str:
    """One sentence from the flags: how many themes are going well and how many are worth a look."""
    readable = [t for t in themes if t["reading"] not in UNREADABLE]
    look = sum(t["flag"] == "look" for t in themes)
    good = sum(t["flag"] == "good" for t in themes)
    if not readable:
        return "Not enough data yet."
    if not look and not good:
        # "Steady." would hide a theme that moved without a flag (Mixed, Cooler, an unjudged Faster)
        return "Steady." if all(t["reading"] == "Steady" for t in readable) else "Nothing stands out."
    if not good:
        return "Steady, with one thing to look at." if look == 1 else f"{_word(look).capitalize()} things to look at."
    if not look:
        return "One thing is going well." if good == 1 else f"{_word(good).capitalize()} things are going well."
    things = "thing" if good == 1 else "things"
    return f"{_word(good).capitalize()} {things} going well, {_word(look)} to look at."
