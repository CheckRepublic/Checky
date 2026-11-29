"""briefing.today: a model reads the measured facts of one comparison and writes the briefing of one role.

One note per role (cto, engineer) and comparison, so one call per role and comparison. The thinker works on
a pair whose newer snapshot is named in the limit ``model_snapshots`` and that holds a ``news.facts`` note.

What one call gets: the role with its profile (its questions, what it reads for, the level it thinks at, what
it wants and what it skips, from ``config/personas.yaml``), the window, the key figures, the candidates of this
role, the standing facts and the coverage. The profile is what makes two briefings of the same facts differ
(docs/adr/0333). For each entry of a candidate that names a note, the thinker fetches the
note and adds a cut text, so the model reads what an issue, a pull request, a change, a finding or a decision
is about. The evidence pack is the facts note plus these notes.

The model chooses and orders up to three tiles and writes the headline, the detail, the titles, the
statements, the rows and the reasons. The program checks the answer before a note is built. When a check fails
the model is asked once more with the reason. When the second answer fails too, no note is written for that role:

1. Every pull request, issue, commit, file and back-ticked name in a text is in the pack (the checks of the
   write gate), and every note a row cites is a note of the pack.
2. Every number with two or more digits is a number of the facts note or of a pack note, and every date is a
   date of them. A date is checked as a date: the day and the hour of a stored time vouch for no count.
3. A sentence states no cause, unless it names a pull request and an issue that one change note links.
4. The answer fits the schema, and no candidate type is in two tiles.
5. Every candidate of tier 1 with the direction "worse" is in a tile, and the first of them in the first tile.
6. No text names a label of a snapshot ("prev", "d30", "t0", "pre-13013"): a label is an internal name, and
   the reader knows the days. A label without a letter is a date. "head" is an English word: the prompt keeps
   that one out.

Checks 1 to 3 read the facts note as the request holds it: without the chart data and the lines, which the
model does not get.

Check 5 alone is repaired after the second answer, not refused: the program moves that tile to the front, and
builds a tile from each such candidate that has none (``measured: true``). The mood is set by rule from the
first tile, never by the model. The program sorts every candidate type of the role that is in no tile: into
``usual`` when its candidates are inside the usual range, else into ``left_out``, so the page calls nothing
usual that is not.

Same input (the model is not asked again): what was sent for the role is the same, and the thinker has the
same version and the same model.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Any

from checky.board.gate import note_text
from checky.board.model import Note, subject
from checky.llm.gateway import ModelRefused
from checky.llm.schema import validate
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers.model_support import ask_checked, earlier, gate_problem, id_enum, input_key
from checky.views import numbers

ROLES = ("cto", "engineer")
TAGS = ("better", "same", "watch")
MAX_TILES = 3
MAX_ROWS = 4
HEADLINE_MAX_CHARS = 140
DETAIL_MAX_CHARS = 320
ENTRY_TEXT_MAX_CHARS = 1200  # the text of one issue, pull request, change, finding or decision in a request
NOT_SENT = ("landed", "files", "lines")  # fields of the facts note that are data for charts: not in a request
# The reason on a tile the program builds itself, per candidate type that can have tier 1
MEASURED_WHY = {"rule-break": "A written rule is broken.", "structure": "The structure of the modules got worse."}
# The reason on the tile about the team when no theme asks a question: all of them are going well
TEAM_WHY = "This is how the team works together, and it is worth saying so."

SYSTEM = """You are Checky. You are the one on the team who read all of it: every merged change, every new issue,
and the structure of the code at both ends of a comparison. Now you tell one reader what matters today.

Your voice: short, plain English, one thought per sentence. You say "I" for what you read and compared. You are
straight about what you did not look at. You are never preachy. You are never funny about a real problem.

Your reader is: {title}. This reader has these questions without asking them:
{questions}
{profile}
You write for this reader alone. Another reader gets another briefing from the same facts. So say what this reader
needs, at the level this reader thinks at, and leave the rest to the other.

The request is a JSON object. It is all you know:
- "window": the two snapshots that were compared, and the time span of the issues, pull requests and merged changes.
  "from_day" and "to_day" are the days of the two snapshots. "from_label", "to_label" and "compare" are internal
  names: never write them.
- "figures": the fixed key figures, each with its usual value.
- "candidates": the things that happened, measured by a program. Each has a "type", a "tier" (1: a written rule
  is broken or the structure of the modules got worse, 2: one change needs a look, 3: an unusual rate, 4: a
  standing item), "unusual", "direction", a measured
  "title", measured "facts" and "entries". An entry with a "note" has a "text": the cut text of the issue, pull
  request, change, finding or decision behind it. Read these texts. They say what the items are about.
- "known": standing facts that are not news. "coverage": what was compared, and what I do not look at.
- A candidate of the type "team" says how the team reviews and talks in pull requests. It compares calendar
  quarters, not the two days of the window, and its sentences are fixed. A program writes its tile from them:
  you only choose whether it gets a tile and where, alone in its tile. When you speak of it in the headline or
  the detail, speak of the practice of the team and never of a person, and copy its figures.

Your answer:
- "headline": one sentence, at most 140 characters: the one thing this reader should know first, opened the way
  this reader wants it.
- "detail": at most 320 characters. Say what was compared, by the two days of the window, for example "I compared
  Thursday 26 Nov 2026 with Friday 27 Nov 2026." Then say what stands behind the headline.
- "tiles": 0 to 3 tiles, the most important first. Each tile has:
  "candidates": the candidate types the tile covers, the leading one first. A type is in one tile at most.
  "title": a short heading.
  "statement": one sentence that states the whole topic for this reader, at the level this reader thinks at. When
  the leading candidate has a measured count, the sentence holds that count.
  "rows": 1 to 4 rows. "text" is one short sentence about one item or one measured fact. "note" is the id of the
  entry note the row is about, or null. "tag" is "watch" (needs a look), "better" (it got better) or "same".
  "why": one plain sentence that says why this matters to this reader now, for example "A written rule is broken."
  Say that a rule is broken only for a candidate of the type "rule-break".
- "usual": the candidate types you leave out of the tiles.

How to choose:
- Choose what matters to this reader now, by the questions and the wants above, and order it.
- What this reader leaves out stays out of the headline, the statements and the reasons. A row may name one item
  of it as the example.
- Call something better or worse only when the "direction" of a candidate or the "state" of a figure says so.
  Without one, say what was measured.
- A new break of a written rule leads: every candidate of tier 1 with the direction "worse" is in a tile, and the
  first of them is in the first tile.
- A candidate with "unusual": false belongs in "usual", unless the questions of the reader make it matter.
- On a quiet day say that it is quiet. Then lead with a standing item, or write no tile.
- Put two candidates into one tile only when they are about the same thing, for example the same module.

Rules. A program checks them, and an answer that breaks one is discarded:
- Numbers: copy every number from the request. Do not add, subtract, round or estimate. Do not count entries
  yourself. Write a number of four digits or more with a thousands comma, "1,092", but not a year, a date or a
  number after "#".
- Days: name only a day the request names, as it names it: "from_day" and "to_day" of the window, or a date of a
  title or a fact, for example "since Thursday 26 Nov". Do not name the span by its length ("in 0.9 days"). Write
  no time of day. Never write a label of a snapshot, such as "prev", "d30", "t0" or "head".
- Findings are capped per detector. Never state a count of findings as a state or as a trend.
- Connect two items only as things that both happened. Never write that one is the reason for the other. In no
  field use "because", "cause", "caused", "causes", "causing", "due to", "as a result", "led to", "leads to",
  "result of", "resulted in", "stems from", "consequence of", "introduced by", "thanks to", "triggered",
  "therefore", "hence" or "which is why", and do not write "after", "following", "since" or "once" before a pull
  request, an issue, a change or a merge. One exception: when a change entry lists an issue under "linked_issues",
  you may say that the pull request names the issue. Then write both numbers with "#" in that one sentence.
- Never blame a person, a team or AI. Write "a pull request with an AI marker". Never write that AI did or caused
  something: a marker shows that a tool was named, and nothing more. Name no author.
- Cite a pull request or an issue only when it is in the request, as "#123". Name a module or a file only as the
  request spells it. Use no back-ticks.
- Say only what the request says. Do not guess what the team intended. Do not say who reported an issue (users,
  students, the team) unless the text of the issue says so."""

RETRY_ADVICE = ("Copy numbers, dates, pull requests, issues, modules and files from the request. State no cause: "
                "say that both things happened. Name the days as the window names them, never a label of "
                "a snapshot. Put every candidate of tier 1 with the direction \"worse\" into a tile, the first of "
                "them into the first tile, and each candidate type into one tile at most. Change nothing else "
                "without need.")

# Words that state a cause. "after", "following", "since" and "once" count only before a pull request, an issue,
# a change or a merge: "after #12", "since pull request 12 was merged", "following the merge". "since 26 Nov" is a date.
_CAUSE = re.compile(
    r"\b(?:because|caus(?:e|ed|es|ing)|due to|as a result|result(?:s|ed|ing)? in|led to|leads to|leading to|result of"
    r"|stem(?:s|med|ming)? from|consequence of|introduced by|thanks to|triggered|therefore|hence|which is why)\b"
    r"|\b(?:after|following|since|once)\s+(?:(?:the\s+)?(?:PRs?|pull requests?|issues?)\s+#?\d+|#\d+|merging\b"
    r"|the (?:change|merge)\b)", re.IGNORECASE)
_CITED = re.compile(r"#(\d{1,6})\b")
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")
# A date as the notes store it: "2026-11-27", "2026-11-27T10:00:00Z"
_STAMP = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?")
# A date as a sentence writes it: "27 Nov 2026", "27 November", "Nov 2026". A month name alone is a word
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_WRITTEN = re.compile(
    r"\b(?:(\d{1,2})(?:st|nd|rd|th)?\s+)?"
    r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?"
    r"|Nov(?:ember)?|Dec(?:ember)?)\b(?:\s+(\d{4})\b)?")


def profile_text(persona: dict[str, Any]) -> str:
    """The profile of a role as the prompt states it: what the reader reads for, the level, how the headline opens,
    what the reader wants and what the reader leaves out. "" for a persona note written before the profile."""
    lines = [f"{label} {persona[field]}" for field, label in (
        ("reads_for", "This reader reads to decide:"), ("level", "This reader thinks at this level:"),
        ("opens_with", "This reader wants the headline to open with:")) if persona.get(field)]
    for field, label in (("wants", "This reader wants:"), ("skips", "This reader leaves out:")):
        if persona.get(field):
            lines += [label, *(f"- {item}" for item in persona[field])]
    return "\n".join(lines)


def role_candidates(facts: Note, role: str) -> list[dict[str, Any]]:
    """The candidates of the facts that are for this role, in the order of the facts."""
    return [c for c in facts.payload.get("candidates") or [] if role in (c.get("roles") or [])]


def candidate_types(candidates: list[dict[str, Any]]) -> list[str]:
    """The types of the candidates, each once, in their order."""
    return list(dict.fromkeys(str(c["type"]) for c in candidates))


def entry_notes(ctx: RunContext, candidates: list[dict[str, Any]]) -> list[Note]:
    """The notes the entries of the candidates name, each once, in the order of the entries."""
    ids = list(dict.fromkeys(e["note"] for c in candidates for e in c.get("entries") or [] if e.get("note")))
    found = {n.id: n for n in ctx.board.get_many(ids)}
    return [found[i] for i in ids if i in found]


def entry_text(note: Note) -> str:
    """What the model reads of the note behind an entry, cut to ENTRY_TEXT_MAX_CHARS."""
    p = note.payload
    if note.kind in ("github.issue", "github.pull_request"):
        text = f"{p.get('title', '')}\n{p.get('body', '')}"
    elif note.kind == "change":
        text = p.get("intent") or p.get("title", "")
    elif note.kind == "adr":
        text = f"{p.get('context', '')}\n{p.get('decision', '')}"
    elif note.kind.startswith("finding."):
        text = p.get("title", "")
    else:
        text = ""
    return (text.strip() or note.summary)[:ENTRY_TEXT_MAX_CHARS]


def request(persona: Note, facts: Note, candidates: list[dict[str, Any]], notes: list[Note]) -> dict[str, Any]:
    """What one call holds: the role, the window, the figures, the candidates of the role with the cut text of
    each entry note, the standing facts and the coverage."""
    by_id = {n.id: n for n in notes}

    def entry(item: dict[str, Any]) -> dict[str, Any]:
        note = by_id.get(item.get("note") or "")
        if note is None:
            return item
        sent = {**item, "text": entry_text(note)}
        if note.kind == "change" and note.payload.get("issue_numbers"):
            sent["linked_issues"] = sorted(note.payload["issue_numbers"])
        return sent

    p = facts.payload
    return {
        "role": {"id": persona.payload["persona_id"], "title": persona.payload["title"],
                 "questions": persona.payload["implicit_question"]},
        "compare": p["compare"], "window": p.get("window") or {}, "figures": p.get("figures") or [],
        "candidates": [{**c, "entries": [entry(e) for e in c.get("entries") or []]} for c in candidates],
        "known": p.get("known") or [], "coverage": p.get("coverage") or {},
    }


def answer_schema(types: list[str], pack: list[Note]) -> dict[str, Any]:
    """The answer schema of one call. A tile can only name candidate types of this role, and a row only a
    note of this pack."""
    one_type = {"type": "string", "enum": types}
    row = {
        "type": "object", "additionalProperties": False, "required": ["text", "note", "tag"],
        "properties": {"text": {"type": "string"}, "note": {"anyOf": [id_enum(pack), {"type": "null"}]},
                       "tag": {"type": "string", "enum": list(TAGS)}},
    }
    tile = {
        "type": "object", "additionalProperties": False,
        "required": ["candidates", "title", "statement", "rows", "why"],
        "properties": {"candidates": {"type": "array", "minItems": 1, "items": one_type},
                       "title": {"type": "string"}, "statement": {"type": "string"},
                       "rows": {"type": "array", "minItems": 1, "maxItems": MAX_ROWS, "items": row},
                       "why": {"type": "string"}},
    }
    return {
        "type": "object", "additionalProperties": False, "required": ["headline", "detail", "tiles", "usual"],
        "properties": {"headline": {"type": "string", "maxLength": HEADLINE_MAX_CHARS},
                       "detail": {"type": "string", "maxLength": DETAIL_MAX_CHARS},
                       "tiles": {"type": "array", "maxItems": min(MAX_TILES, len(types)), "items": tile},
                       "usual": {"type": "array", "items": one_type}},
    }


def answer_texts(answer: dict[str, Any]) -> list[str]:
    """Every text of an answer a reader sees: headline, detail, and of each tile its title, statement, rows and
    reason."""
    texts = [answer["headline"], answer["detail"]]
    for tile in answer["tiles"]:
        texts += [tile["title"], tile["statement"], *(row["text"] for row in tile["rows"]), tile["why"]]
    return texts


def shape_problem(schema: dict[str, Any], answer: dict[str, Any]) -> str | None:
    """Check 4: the answer fits the schema of its call, and no candidate type is named twice in the tiles."""
    problem = validate(answer, schema)
    if problem:
        return f"the answer does not fit the schema: {problem}"
    named = [type_ for tile in answer["tiles"] for type_ in tile["candidates"]]
    twice = sorted({type_ for type_ in named if named.count(type_) > 1})
    return f"the candidate type {twice[0]} is named twice in the tiles" if twice else None


def as_sent(pack: list[Note]) -> list[Note]:
    """The pack as the checks read it: the facts note without the fields a request leaves out (``NOT_SENT``).
    The model cannot copy from them, so a file name or a number that stands only there is not in the request."""
    return [replace(n, payload={k: v for k, v in n.payload.items() if k not in NOT_SENT})
            if n.kind == "news.facts" else n for n in pack]


def split_dates(text: str) -> tuple[str, list[tuple[str, int | None, int, int | None]]]:
    """(the text without its dates, the dates as (how it is written, year, month, day)).

    A date is "2026-11-27" with or without a time of day, "27 Nov 2026", "27 November" or "Nov 2026". Its parts
    are no counts, so the number check does not read them."""
    found: list[tuple[str, int | None, int, int | None]] = []

    def stamp(match: re.Match[str]) -> str:
        found.append((match.group(0), int(match[1]), int(match[2]), int(match[3])))
        return " "

    def written(match: re.Match[str]) -> str:
        day, month, year = match.groups()
        if not day and not year:
            return match.group(0)
        found.append((match.group(0), int(year) if year else None, _MONTHS.index(month[:3].lower()) + 1,
                      int(day) if day else None))
        return " "

    return _WRITTEN.sub(written, _STAMP.sub(stamp, text)), found


def known(pack: list[Note]) -> tuple[set[float], set[tuple[int | None, int, int | None]]]:
    """(every number the notes of the pack hold, by its value; every date they hold, as (year, month, day)).

    ``pack`` is the pack as it was sent (``as_sent``). A date or a time is no number here: the day or the hour
    of a stored time is no count."""
    text, dates = split_dates("\n".join(note_text(n) for n in pack))
    return {float(value) for value, _unit in numbers(text)}, {date[1:] for date in dates}


def number_problem(texts: list[str], known: set[float],
                   dates: set[tuple[int | None, int, int | None]] | frozenset[Any] = frozenset()) -> str | None:
    """Check 2: a number with two or more digits must be a number of the pack (``known``). Only the value is
    compared: "38%" and "38 files" both need a 38. A number written with a sign needs that sign.

    A date is compared as a date: its month, and its day and year when it states them, must be those of one
    date of the pack (``dates``). A year alone may be the year of such a date."""
    years = {float(year) for year, _month, _day in dates if year}
    for text in texts:
        rest, stated = split_dates(text)
        for words, year, month, day in stated:
            if not any(month == m and (day is None or day == d) and (year is None or y is None or year == y)
                       for y, m, d in dates):
                return f"states the date {words}, which is not in the request"
        for number, unit in numbers(rest):
            value = float(number)
            wanted = {value} if number[0] in "+-" else {value, -value}
            if sum(c.isdigit() for c in number) >= 2 and not wanted & (known | years):
                return f"states the number {number}{unit}, which is not in the request"
    return None


def cause_problem(texts: list[str], pack: list[Note]) -> str | None:
    """Check 3: a sentence with a cause word is refused, unless that sentence names a pull request and an issue
    that one change note of the pack links (``issue_numbers``)."""
    links = [(c.payload["pr_number"], set(c.payload.get("issue_numbers") or []))
             for c in pack if c.kind == "change" and c.payload.get("pr_number")]
    for text in texts:
        for sentence in _SENTENCE_END.split(text):
            word = _CAUSE.search(sentence)
            if not word:
                continue
            cited = {int(n) for n in _CITED.findall(sentence)}
            if not any(pr in cited and issues & cited for pr, issues in links):
                return (f"states a cause (\"{word.group(0)}\") that no change of the request names: say that both "
                        "things happened")
    return None


def snapshot_labels(ctx: RunContext, facts: Note) -> list[str]:
    """The labels check 6 looks for: of every snapshot and of the window, each with a letter, without "head"."""
    window = facts.payload.get("window") or {}
    labels = [f.label for f in ctx.snapshot_frames()] + [window.get("from_label") or "", window.get("to_label") or ""]
    return sorted({label for label in labels if any(c.isalpha() for c in label) and label.lower() != "head"})


def label_problem(texts: list[str], labels: list[str]) -> str | None:
    """Check 6: no text names a label of a snapshot, as a whole word in any case. The reader knows the days."""
    if not labels:
        return None
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(label) for label in sorted(labels, key=len, reverse=True))
                         + r")(?!\w)", re.IGNORECASE)
    for text in texts:
        if found := pattern.search(text):
            return (f"names the snapshot label {found.group(0)}, an internal name: name the day as \"from_day\" or "
                    "\"to_day\" of the window names it")
    return None


def leading(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The candidates that must have a tile: those of tier 1 with the direction "worse", in the order of the
    facts. The first of them must lead."""
    return [c for c in candidates if c.get("tier") == 1 and c.get("direction") == "worse"]


def lead_problem(leads: list[dict[str, Any]], answer: dict[str, Any]) -> str | None:
    """Check 5: the first candidate that must have a tile is in the first tile, and every other one in a tile."""
    tiles = answer["tiles"]
    for position, lead in enumerate(leads):
        where = tiles[:1] if position == 0 else tiles
        if not any(lead["type"] in tile["candidates"] for tile in where):
            return (f"the candidate {lead['type']} has tier 1 and the direction \"worse\", and it is "
                    f"{'not in the first tile' if position == 0 else 'in no tile'}")
    return None


def content_problem(pack: list[Note], schema: dict[str, Any], labels: list[str], answer: dict[str, Any]) -> str | None:
    """Checks 1 to 4 and 6, the ones that refuse. The shape comes first: the other checks read the answer as the
    schema states it. ``pack`` is the pack as it was sent (``as_sent``): what is not in the request is not known."""
    problem = shape_problem(schema, answer)
    if problem:
        return problem
    texts = answer_texts(answer)
    cited = [(row["note"], None) for tile in answer["tiles"] for row in tile["rows"] if row["note"]]
    return (gate_problem(pack, texts, cited) or number_problem(texts, *known(pack)) or cause_problem(texts, pack)
            or label_problem(texts, labels))


def answer_problem(pack: list[Note], schema: dict[str, Any], labels: list[str], leads: list[dict[str, Any]],
                   answer: dict[str, Any]) -> str | None:
    """Why this answer cannot become the briefing as it stands, or None."""
    return content_problem(pack, schema, labels, answer) or lead_problem(leads, answer)


def measured_tile(candidate: dict[str, Any]) -> dict[str, Any]:
    """A tile the program builds from a candidate alone: its title, and its facts as rows."""
    rows = [str(f) for f in candidate.get("facts") or []][:MAX_ROWS] or [str(candidate["title"])]
    return {"candidates": [candidate["type"]], "title": candidate["title"], "statement": "",
            "rows": [{"text": text, "note": None, "tag": "watch"} for text in rows],
            "why": MEASURED_WHY.get(candidate["type"], "A written target is broken."), "measured": True}


def team_tile(candidate: dict[str, Any]) -> dict[str, Any]:
    """The tile about the team, built by the program: one row per flagged theme in the fixed words of
    ``team.harmony``, and as the reason the question of the first theme that needs a look. No model words a
    sentence about how people work together, so none can blame or name anyone (docs/adr/0314, 0329)."""
    themes = candidate.get("entries") or []
    rows = [{"text": str(theme["detail"]), "note": None, "tag": "watch" if theme.get("flag") == "look" else "better"}
            for theme in themes[:MAX_ROWS]]
    why = next((theme["question"] for theme in themes if theme.get("flag") == "look" and theme.get("question")),
               TEAM_WHY)
    return {"candidates": ["team"], "title": candidate["title"], "statement": "", "rows": rows, "why": why,
            "measured": True}


def with_team_tile(tiles: list[dict[str, Any]], candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every tile that names the team is replaced by the tile the program builds. Another candidate type the
    model put beside it leaves the tiles, and is sorted with the types that have none."""
    team = next((c for c in candidates if c["type"] == "team"), None)
    return [team_tile(team) if team and "team" in tile["candidates"] else tile for tile in tiles]


def lead_first(tiles: list[dict[str, Any]], leads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The tiles with every candidate that must have a tile, the first of them in front. A candidate that no
    tile holds gets a measured tile. The tile of the first one moves to the front, and its type becomes the
    first type of that tile. When there are then too many tiles, the last one that holds none of these
    candidates goes."""
    must = [lead["type"] for lead in leads]
    for lead in reversed(leads):  # so a tile added for the first one stands before one added for the second
        if not any(lead["type"] in tile["candidates"] for tile in tiles):
            tiles = [measured_tile(lead), *tiles]
    at = next(i for i, tile in enumerate(tiles) if must[0] in tile["candidates"])
    tiles = [tiles[at], *tiles[:at], *tiles[at + 1:]]
    while len(tiles) > MAX_TILES:
        last = max(i for i, tile in enumerate(tiles) if not set(must) & set(tile["candidates"]))
        tiles = [*tiles[:last], *tiles[last + 1:]]
    others = [type_ for type_ in tiles[0]["candidates"] if type_ != must[0]]
    return [{**tiles[0], "candidates": [must[0], *others]}, *tiles[1:]]


def mood_of(tiles: list[dict[str, Any]], candidates: list[dict[str, Any]]) -> tuple[str, str]:
    """The mood and its reason, by rule, from the candidate that leads the first tile."""
    if not tiles:
        return "calm", "No tile leads this briefing."
    lead = next(c for c in candidates if c["type"] == tiles[0]["candidates"][0])
    if lead["type"] == "rule-break" and lead.get("direction") == "worse":
        mood = "alarmed"
    elif lead.get("direction") == "better":
        mood = "happy"
    elif lead.get("tier") in (1, 2, 3) and lead.get("unusual"):
        mood = "attentive"
    else:
        mood = "calm"
    return mood, str(lead["title"])


def _fake(sent: dict[str, Any]) -> dict[str, Any]:
    """An answer built from the request alone: the first candidate as headline, and up to three tiles from the
    candidates in their order, with their facts as rows."""
    first: dict[str, dict[str, Any]] = {}
    for candidate in sent["candidates"]:
        first.setdefault(candidate["type"], candidate)
    window = sent["window"]
    tags = {"worse": "watch", "better": "better"}
    tiles = [{"candidates": [type_], "title": c["title"], "statement": c["title"],
              "rows": [{"text": str(text), "note": None, "tag": tags.get(c.get("direction"), "same")}
                       for text in (c.get("facts") or [c["title"]])[:MAX_ROWS]],
              "why": "The facts list it for this reader."} for type_, c in list(first.items())[:MAX_TILES]]
    since = window["from_day"]
    headline = tiles[0]["title"] if tiles else f"Nothing new since {since}."
    if len(headline) > HEADLINE_MAX_CHARS:  # cut between two words, so no number is cut in half
        headline = headline[:HEADLINE_MAX_CHARS].rsplit(" ", 1)[0]
    return {"headline": headline, "detail": f"I compared {since} with {window['to_day']}.",
            "tiles": tiles, "usual": list(first)[MAX_TILES:]}


class BriefingToday(Thinker):
    id = "briefing.today"
    version = "1.4.0"  # 1.4.0: the profile of the role is in the prompt, and a tile has a statement (docs/adr/0333)
    type = "llm"
    level = 4
    stage = 5
    frame = "pair"
    consumes = needs("news.facts", "persona")
    produces = ("briefing.today",)
    budget_tokens = 300_000
    model_use = (
        "Picks up to three topics from the measured facts of a comparison and writes the briefing for one "
        "role. Choosing and wording is writing, and every number is checked against the facts."
    )

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"snapshots": ctx.repo.limit("model_snapshots", ["head"])}

    def run(self, ctx: RunContext) -> None:
        if ctx.frame.label_to not in ctx.repo.limit("model_snapshots", ["head"]):
            return
        facts = next(iter(ctx.inputs("news.facts", frame=ctx.frame.key)), None)
        if facts is None:
            return
        personas = {p.payload["persona_id"]: p for p in ctx.inputs("persona")}
        kept = 0
        missing = []
        # keep first, then ask: a stop at one role must not hide the briefing of the other
        for role in ROLES:
            persona = personas.get(role)
            if persona is None:
                continue
            candidates = role_candidates(facts, role)
            pack = [facts, *entry_notes(ctx, candidates)]
            sent = request(persona, facts, candidates, pack[1:])
            # the key covers what is sent: another question of the role or another cut text is another input
            key = input_key(ctx, [*pack, persona], sent=sent)
            old = [n for n in earlier(ctx, facts, key) if n.payload.get("role") == role]
            if old:
                ctx.keep(old[0])
                kept += 1
            else:
                missing.append((persona, candidates, pack, sent, key))
        written = refused = 0
        # the roles are asked at the same time, and their briefings written in the order of the roles
        asks = [partial(self._question, ctx, facts, persona, candidates, pack, sent)
                for persona, candidates, pack, sent, _key in missing]
        for (persona, candidates, pack, sent, key), answered in zip(missing, ctx.models.together(asks), strict=True):
            note = self._write(ctx, facts, persona, candidates, pack, sent, key, answered)
            written += note is not None
            refused += note is None
        ctx.log(f"{written} briefings written, {kept} kept from an earlier run, {refused} refused")

    def _question(self, ctx: RunContext, facts: Note, persona: Note, candidates: list[dict[str, Any]],
                  pack: list[Note], sent: dict[str, Any]) -> tuple[Any, str | None]:
        """Ask for the briefing of one role, with one more request when the answer has a problem. Reads
        nothing from the board, so the roles can be asked at the same time."""
        types = candidate_types(candidates)
        schema, read, leads = answer_schema(types, pack), as_sent(pack), leading(candidates)
        labels = snapshot_labels(ctx, facts)
        system = SYSTEM.format(title=persona.payload["title"], questions=persona.payload["implicit_question"],
                               profile=profile_text(persona.payload))
        ask = partial(self._ask, ctx, system, json.dumps(sent, ensure_ascii=False), schema, partial(_fake, sent))
        return ask_checked(ask, partial(answer_problem, read, schema, labels, leads), RETRY_ADVICE)

    def _write(self, ctx: RunContext, facts: Note, persona: Note, candidates: list[dict[str, Any]],
               pack: list[Note], sent: dict[str, Any], key: str,
               answered: Callable[[], tuple[Any, str | None]]) -> Note | None:
        """Check the answer of one role and emit its briefing. None when it was refused."""
        role, title, compare = persona.payload["persona_id"], persona.payload["title"], facts.payload["compare"]
        what = f"Briefing of the day for {title} against {compare}"
        types = candidate_types(candidates)
        schema, read, leads = answer_schema(types, pack), as_sent(pack), leading(candidates)
        labels = snapshot_labels(ctx, facts)
        try:
            result, problem = answered()
        except ModelRefused as err:  # one unusable answer must not cost the other role
            ctx.reject("answer", str(err), "briefing.today", what)
            return None
        answer = result.data
        if problem and (problem := content_problem(read, schema, labels, answer)):
            ctx.reject("answer", f"refused after one more request: {problem}", "briefing.today", what)
            return None
        # what is left can only be check 5: the program gives every candidate that must have a tile its tile
        tiles = with_team_tile(answer["tiles"], candidates)
        tiles = lead_first(tiles, leads) if leads else tiles
        in_tiles = {type_ for tile in tiles for type_ in tile["candidates"]}
        left = [type_ for type_ in dict.fromkeys([*answer["usual"], *types]) if type_ not in in_tiles]
        # "usual" is only what the facts call usual. A type the three tiles had no room for is not usual by that
        unusual = {c["type"] for c in candidates if c.get("unusual")}
        mood, mood_reason = mood_of(tiles, candidates)
        payload = {
            "role": role, "compare": compare, "facts": facts.id, "mood": mood, "mood_reason": mood_reason,
            "headline": answer["headline"], "detail": answer["detail"],
            "tiles": [{"type": tile["candidates"][0], **tile} for tile in tiles],
            "usual": [type_ for type_ in left if type_ not in unusual],
            "left_out": [type_ for type_ in left if type_ in unusual],
            "model": result.model, "input_key": key,
        }
        note = ctx.emit(
            ctx.note("briefing.today", f"{what}: {answer['headline']}",
                     [subject("persona", role), subject("repo", ctx.repo.name)], payload),
            sources=[facts, persona], pack=pack)
        if note is not None:
            for cited in sorted({row["note"] for tile in tiles for row in tile["rows"] if row["note"]}):
                ctx.relate(note, cited, "evidence")
        return note

    @staticmethod
    def _ask(ctx: RunContext, system: str, user: str, schema: dict[str, Any], fake: Any, extra: str) -> Any:
        return ctx.models.claude(system=system, user=user + extra, schema=schema, fake=fake, max_tokens=8000)
