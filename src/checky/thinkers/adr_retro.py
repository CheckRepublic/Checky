"""adr.retro: writes drafts of architecture decisions nobody wrote down, from the history.

A draft has an occasion. There are two sorts:
- a step: the time between two neighbouring snapshots, when the module graph changed in it. The model reads the
  largest differences of the graph and the changes merged in the step that touch their modules.
- a batch: up to BATCH_SIZE changes of one quarter, with the texts of their pull requests and issues. The changes
  of one module stand together, and so do changes that link the same issue. Before the first snapshot there is
  no module graph, so there every draft rests on such texts.

The model reads the whole text of a pull request or an issue, without what a template adds: comments, check
boxes and the sections about testing and review. Only then the text is cut to MAX_TEXT characters.

The oldest quarter is asked first, its occasions at the same time. With each request go the decisions already
on record for the same modules or topics ("known"): records the team wrote, decisions a human confirmed and drafts of earlier quarters. A
choice a known decision states gets no second draft, and a draft that extends or replaces a known decision
names it in ``continues``. ``relate.adr`` always asks about such a pair.

Only changes ``triage.change`` sorted as "architecture" or "unclear" reach a model. The model decides again, with
four criteria: structure, technology, convention, cross-cutting. A decision that meets none of them is a feature
decision and gets no draft: the model lists such changes under "features", and the marker of the occasion keeps
the sort of every change it read. So the page can say how many changes were checked and what they were.

Each draft says what was decided, which of the four criteria it meets and why, the reason a change states (or
none), the alternatives a change discusses (or none) and what the pack shows as consequences. Its date is the
merge date of the first change it cites, and its id names that change ("derived-pr-123"), so the id stays the
same in later runs. ``confidence`` is computed, not asked for (``confidence_of``). Two signals are measured, not
asked for (``signals_of``): did a cited change move the module graph, did it touch build files. A draft of the
kind "structure" without a measured change of the graph is marked as unsure.

The result is a reasoned guess. It has origin "derived" and status "proposed", and never causes a rule
violation. A human reviews a draft in the dashboard (``checky review``, the notes of ``feed.reviews``):
- confirmed, or confirmed with a correction: the decision is frozen. It is written from the text the
  reviewer saw, with origin "confirmed" and status "accepted", and no model is asked about it again.
  A correction stands next to the model text, in the words of the reviewer.
- rejected: no draft with this id is written, and a change that would lead it is not asked about.

A draft can name only notes of its pack as sources: the answer schema lists the ids of that pack
(docs/adr/0186). Before a draft is emitted the thinker runs the checks of the write gate on its text.
When a check fails the model is asked once more with the reason. Of the second answer the drafts that
pass are written and the others are recorded as refused.

Every occasion is asked once. The answer leaves a marker (kind ``adr.occasion``): which occasion, which changes
the model read and what it made of each, and how many decisions it gave, also when it gave none. A change a
marker names is put into no later batch, and a step with a marker is not asked again. A step that closes
after its changes were read in batches reads them once more, and they stay with their batch markers. The thinker reads its
markers from the history of the board, so they hold when a run in between failed. A marker counts while the
thinker has the same version and the same models. So the first run finds many occasions without a marker and
later runs only new changes and new steps.

There is no limit on the number of occasions. A run may use ``adr_budget_tokens`` tokens (the environment
variable CHECKY_ADR_BUDGET_TOKENS wins, for the first run over a long history). When they are used up the
run is partial, and the next run goes on where it stopped. One note of the kind ``adr.coverage`` says how far
the record is. See docs/adr/0064, 0120, 0231 to 0234, 0266 to 0268 and 0342.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from itertools import groupby
from typing import Any

from checky.board.gate import check_code_mentions, check_references, pack_refs
from checky.board.model import Frame, Note, content_hash, subject
from checky.llm.gateway import BudgetExceeded, ModelRefused
from checky.reviews import ACCEPTING
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers.drift_changepoint import about_the_graph
from checky.thinkers.model_support import (
    ask_checked,
    id_enum,
    input_key,
    module_refs,
    pack_entry,
    pull_requests,
)
from checky.thinkers.relate_adr import keywords
from checky.thinkers.triage_change import FAKE_WORDS, PASSED

MAX_ITEMS = 20  # differences of the graph per step
MAX_MODULES = 5  # modules of a step, by the weight of their differences
MAX_STEP_CHANGES = 8
BATCH_SIZE = 20  # changes per batch
MAX_ISSUES = 8  # issue texts per pack
MAX_DECISIONS = 3  # drafts per step
MAX_BATCH_DECISIONS = 7
MAX_TEXT = 3000  # characters of a pull request or issue text, after the parts of a template are gone
MAX_KNOWN = 15  # decisions already on record per request

KINDS = {
    "structure": "which modules exist, what they may know of each other, where boundaries lie",
    "technology": "a framework, a library, a build or runtime means is chosen or replaced",
    "convention": "a rule later code must follow: an API style, a path scheme, a layering",
    "cross-cutting": "a property of the whole system: authorisation, persistence, scaling, security",
}
TEXT_FIELDS = ("title", "kind_reason", "context", "decision", "reason", "alternatives", "consequences")
REASON_KINDS = ("change", "github.pull_request", "github.issue")  # only these can state a reason
# shortcut: a fixed list of file names stands for "build files", upgrade to a setting per repository when a
# build system is missed
BUILD_FILES = re.compile(
    r"(^|/)(pom\.xml|build\.gradle(\.kts)?|settings\.gradle(\.kts)?|gradle\.properties|libs\.versions\.toml"
    r"|package\.json|angular\.json|tsconfig[^/]*\.json|webpack[^/]*\.[cm]?js|vite\.config\.[cm]?[jt]s|Dockerfile[^/]*"
    r"|docker-compose[^/]*\.ya?ml|requirements[^/]*\.txt|pyproject\.toml|setup\.py|go\.mod|Cargo\.toml"
    r"|Makefile|CMakeLists\.txt|build\.xml|build\.sbt|Gemfile)$")
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_CHECKLIST = re.compile(r"^\s*[-*]\s*\[[ xX]\].*$", re.MULTILINE)
_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
# shortcut: a fixed list of words stands for "this section says how to test or review, not what was decided",
# upgrade to a setting per repository when a template uses other headings
_NO_DECISION = re.compile(r"\btest|screenshot|review progress|coverage|checklist", re.IGNORECASE)

SYSTEM = """You write drafts of architecture decision records for a codebase, after the fact.
You get an evidence pack: a JSON list of notes, each with id, kind, summary and payload. The pack is all you know.
"occasion" says which of two shapes it has:
- "step": the time between two snapshots of the code. The pack holds the measured differences of the module graph
  and changes merged in that time, with the text of their pull requests and issues.
- "batch": changes of one quarter that may hold a decision, with the text of their pull requests and issues.

An architecture decision is one thing the team chose, which could have been chosen otherwise, and which meets at
least one of four criteria. Name the one that fits best in "kind":
- "structure": which modules exist, what they may know of each other, where boundaries lie.
- "technology": a framework, a library, a build or runtime means is chosen or replaced.
- "convention": a rule later code must follow: an API style, a path scheme, a layering.
- "cross-cutting": a property of the whole system: authorisation, persistence, scaling, security.
A choice that meets none of the four is a feature or product decision: what the product does for its users. It is
no entry. List the pack id of every change that is such a decision under "features". A change that is neither
(a bug fix, a version bump, a rename, a clean-up) stands in no list.

Answer with "decisions", a list that may be empty. One entry is one architecture decision. Changes that serve the
same choice belong to one entry. Unrelated choices are separate entries, each with its own sources. Do not sum up
a period. When you cannot say in one sentence which criterion a choice meets, write no entry for it.
"signals" holds two measurements per change: "moved_graph" (the change touched code where the module graph
changed in its step, null when there is no graph for that time) and "build_files" (it changed build files).
They are hints: a structure decision usually moved the graph, a technology decision usually changed build files.

"known" lists decisions already on record for the same modules or topics: records the team wrote ("documented"),
decisions a human confirmed ("confirmed") and drafts of earlier requests ("derived"). Write no entry for a choice
a known decision already states. List the pack id of every change that only carries out such a decision under
"repeats". When an entry extends, changes or replaces a known decision, put the "adr" of that decision in
"continues", else an empty text. Refer to a known decision only there: its text is no evidence, so name nothing
from it that the pack does not hold.

Each entry is a reasoned guess:
- "title" names the choice in a short phrase, not the time window.
- "kind_reason": one sentence that says why the choice meets the criterion in "kind".
- "decision" says what was decided, in plain sentences. The page marks every entry as a guess: do not hedge.
- "context" says what the situation was before, as the pack shows it. Do not list every measurement.
- "reason": why, only when a change, pull request or issue of the pack states it. Name that note in
  "reason_sources". When none states a reason, "reason" is an empty text and "reason_sources" an empty list.
  Invent no motive.
- "alternatives": other options a pull request or issue of the pack discusses, else an empty text.
- "consequences": only what the pack shows: measured effects, and follow-up work a change names. Make no forecast.
- Two to four sentences each for context, decision and consequences.

Rules. A program checks them, and an answer that breaks one is discarded:
- Pull requests and issues: cite only numbers from "pull_requests" and "issues" in the request. Write a pull
  request as "PR #123" and an issue as "issue #123". A number that stands in a title is no pull request of its
  own. When both lists are empty, cite no number.
- Names: name only modules, files, classes and libraries that occur in the pack, spelled exactly as there.
  Back-ticks are only for such a name. Put nothing else in back-ticks. Cite no commit hash that is not in
  the pack.
- Numbers: copy measurements from the pack as they stand. Do not compute new ones.
- "sources" lists the ids of the pack notes the entry rests on. When the pack holds changes, every entry cites
  at least one note of kind "change", and no two entries start from the same change."""

RETRY_ADVICE = ("Cite a pull request only when its number is in \"pull_requests\", an issue only when its number is in "
                "\"issues\". Use back-ticks only for names that occur in the pack. Change nothing else without need.")


@dataclass
class Occasion:
    sort: str  # step | batch
    key: str  # "step:<pair frame>" or "batch:<hash of its change ids>"
    pack: list[Note]
    changes: list[Note]  # the changes of the pack
    own: list[Note]  # the changes no marker names yet: this occasion is the one that reads them for the record
    frame: Frame | None = None  # step only
    modules: tuple[str, ...] = ()  # step only: the modules its differences are about
    changepoint: str | None = None  # step only: the changepoint note of this step, when it is one


def most_decisions(occasion: Occasion) -> int:
    """A step gives up to three drafts, a batch one per three changes. A pack without a change gives one:
    without a change to lead them, two decisions would share one id."""
    if not occasion.changes:
        return 1
    return MAX_DECISIONS if occasion.sort == "step" else min(MAX_BATCH_DECISIONS, -(-len(occasion.changes) // 3))


def answer_schema(occasion: Occasion, known: list[dict[str, Any]] = ()) -> dict[str, Any]:
    """The answer schema of one call. A source can only be the id of a note of this pack, and a decision can
    only continue one of the known decisions of this request."""
    ids = id_enum(occasion.pack)
    text = {"type": "string"}
    entry = {
        "type": "object",
        "additionalProperties": False,
        "required": [*TEXT_FIELDS, "kind", "sources", "reason_sources", "continues"],
        "properties": {**dict.fromkeys(TEXT_FIELDS, text), "kind": {"type": "string", "enum": list(KINDS)},
                       "sources": {"type": "array", "minItems": 1, "items": ids},
                       "reason_sources": {"type": "array", "items": ids},
                       "continues": {"type": "string", "enum": ["", *(k["adr"] for k in known)]}},
    }
    properties = {"decisions": {"type": "array", "minItems": 0, "maxItems": most_decisions(occasion), "items": entry}}
    if occasion.changes:
        properties["features"] = {"type": "array", "items": id_enum(occasion.changes)}
        properties["repeats"] = {"type": "array", "items": id_enum(occasion.changes)}
    return {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}


def read_ids(entry: dict[str, Any], field: str = "sources") -> list[str]:
    return sorted({s for s in entry.get(field) or [] if isinstance(s, str)})


def read_decisions(answer: dict[str, Any]) -> list[dict[str, Any]]:
    return [d for d in answer.get("decisions") or [] if isinstance(d, dict)]


def issues(pack: list[Note]) -> list[str]:
    """The issue numbers the changes of a pack link, as "#123", sorted by number."""
    numbers = {int(i) for n in pack if n.kind == "change" for i in n.payload.get("issue_numbers") or []}
    return [f"#{number}" for number in sorted(numbers)]


def merged(change: Note) -> str:
    return change.payload.get("merged_at") or change.valid_from


def quarter(date: str) -> str:
    """"2025-Q2" for a date in April, May or June 2025."""
    return f"{date[:4]}-Q{(int(date[5:7]) - 1) // 3 + 1}"


def lead_change(pack: list[Note], entry: dict[str, Any]) -> Note | None:
    """The first change a decision cites, by merge date. It gives the draft its date and its id."""
    cited = set(read_ids(entry))
    changes = [n for n in pack if n.kind == "change" and n.id in cited]
    return min(changes, key=lambda n: (merged(n), n.payload["change_id"])) if changes else None


def decision_problem(pack: list[Note], entry: dict[str, Any]) -> str | None:
    """Why this entry cannot become a draft, or None. The last step is the check of the write gate."""
    by_id = {n.id: n for n in pack}
    sources = read_ids(entry)
    if not sources:
        return "a decision names no sources"
    reason_sources = read_ids(entry, "reason_sources")
    outside = sorted(set(sources + reason_sources) - set(by_id))
    if outside:
        return f"cited note {outside[0]} is not in the evidence pack"
    if any(n.kind == "change" for n in pack) and lead_change(pack, entry) is None:
        return "a decision cites no note of kind change in \"sources\""
    if entry.get("kind") not in KINDS or not str(entry.get("kind_reason") or "").strip():
        return ("a decision does not say which of the four criteria it meets (\"kind\") and why (\"kind_reason\"): "
                "a choice that meets none is no entry")
    if str(entry.get("reason") or "").strip():
        if not reason_sources:
            return "a decision gives a reason and names no note in \"reason_sources\""
        wrong = [i for i in reason_sources if by_id[i].kind not in REASON_KINDS]
        if wrong:
            return f"note {wrong[0]} in \"reason_sources\" is no change, pull request or issue, so it states no reason"
    texts = [str(entry.get(field) or "") for field in TEXT_FIELDS]
    refs = pack_refs(pack, change_text_names=True)  # as the gate checks a decision: PR and issue texts count
    return check_references(texts, refs) or check_code_mentions(texts, refs)


def accepted(pack: list[Note], answer: dict[str, Any]) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """The entries of an answer that can become drafts, and (title, reason) for each one that cannot."""
    good, bad, leads = [], [], set()
    for entry in read_decisions(answer):
        problem = decision_problem(pack, entry)
        lead = lead_change(pack, entry)
        if not problem and lead is not None and lead.id in leads:
            problem = f"two decisions start from the same change {lead.id}: merge them, or cite different changes"
        if problem:
            bad.append((str(entry.get("title", "")), problem))
            continue
        good.append(entry)
        leads.add(lead.id if lead is not None else None)
    return good, bad


def answer_problem(pack: list[Note], answer: dict[str, Any]) -> str | None:
    """The first reason a part of this answer is refused for, or None. An empty list of decisions is an answer."""
    bad = accepted(pack, answer)[1]
    return bad[0][1] if bad else None


def confidence_of(pack: list[Note], entry: dict[str, Any]) -> float:
    """How much a draft rests on, from 0.4 to 1. It is computed from the sources, no model states it.

    0.4 for a draft that passed the checks, plus 0.3 when a change, pull request or issue states the reason,
    plus 0.2 when it rests on two changes or more, plus 0.1 when a measured difference backs it."""
    cited = [n for n in pack if n.id in set(read_ids(entry))]
    stated = bool(str(entry.get("reason") or "").strip() and read_ids(entry, "reason_sources"))
    value = (0.4 + 0.3 * stated + 0.2 * (sum(n.kind == "change" for n in cited) >= 2)
             + 0.1 * any(n.kind == "drift.item" for n in cited))
    return round(value, 2)


class Signals:
    """Two measurements per change, made without a model: did it move the module graph, did it touch build files.

    Moved the graph: the change was merged in a step between two snapshots and it changed a file with a new
    import between modules of that step, or it touched both modules of an edge that appeared or went away in it.
    None when the change was merged outside every compared step: there is no graph to compare, so nothing
    is measured.
    """

    def __init__(self, steps: list[Frame], items: dict[str, list[Note]], commits: list[Note]):
        self.paths = {c.payload["sha"]: {f["path"] for f in c.payload.get("files") or []} for c in commits}
        self.steps = []
        for frame in steps:
            files = {loc["path"] for item in items.get(frame.key, []) for loc in item.payload.get("locations") or []
                     if loc.get("path")}
            edges = {(m["src"], m["dst"]) for item in items.get(frame.key, [])
                     if item.payload["type"] in ("new_usage", "edge_removed")
                     and (m := item.payload.get("measures") or {}).get("src") and m.get("dst")}
            self.steps.append((frame.date_from or "", frame.date or "", files, edges))

    def of(self, change: Note) -> dict[str, bool | None]:
        paths = set().union(*(self.paths.get(sha, set()) for sha in change.payload.get("commits") or []))
        modules, at, moved = set(change.payload.get("modules") or []), merged(change), None
        for start, end, files, edges in self.steps:
            if start < at <= end:
                moved = bool(moved or paths & files or any(src in modules and dst in modules for src, dst in edges))
        return {"moved_graph": moved, "build_files": any(BUILD_FILES.search(path) for path in paths)}


def step_changes(frame: Frame, modules: set[str], changes: list[Note]) -> list[Note]:
    """Changes merged in the step that touch the modules of its differences.

    Order: with a pull request number and an intent text first, then most shared modules, most
    files, id. The first MAX_STEP_CHANGES are used.
    """
    found = []
    for change in changes:
        overlap = len(modules & set(change.payload.get("modules", [])))
        if (frame.date_from or "") < merged(change) <= (frame.date or "") and (overlap or not modules):
            documented = bool(change.payload.get("pr_number")) and bool(change.payload.get("intent"))
            found.append((not documented, -overlap, -int(change.payload.get("files", 0)), change.id, change))
    return [entry[-1] for entry in sorted(found, key=lambda e: e[:-1])[:MAX_STEP_CHANGES]]


def batches(changes: list[Note]) -> list[list[Note]]:
    """The changes cut into batches of up to BATCH_SIZE, per quarter, the oldest quarter first.

    The changes of one module (the first a change names) stand together, and changes that link the same issue
    count as one module. A module with BATCH_SIZE changes or more fills batches of its own. What is left of
    it shares a batch with the next modules, and no module is split to fill one.

    A later run cuts what is left of a quarter the same way, because whole batches leave from the front."""
    by_quarter: dict[str, list[Note]] = {}
    for change in changes:
        by_quarter.setdefault(quarter(merged(change)), []).append(change)
    out = []
    for name in sorted(by_quarter):
        group = {c.payload["change_id"]: min(c.payload.get("modules") or [""]) for c in by_quarter[name]}
        linked: dict[int, list[str]] = {}
        for change in by_quarter[name]:
            for issue in change.payload.get("issue_numbers") or []:
                linked.setdefault(issue, []).append(change.payload["change_id"])
        moved = True
        while moved:  # until every chain of shared issues ends in one group
            moved = False
            for ids in linked.values():
                first = min(group[i] for i in ids)
                moved = moved or any(group[i] != first for i in ids)
                group.update(dict.fromkeys(ids, first))
        ordered = sorted(by_quarter[name], key=lambda c: (group[c.payload["change_id"]], merged(c), c.payload["change_id"]))
        rest: list[Note] = []
        for _, found in groupby(ordered, key=lambda c: group[c.payload["change_id"]]):
            members = list(found)
            while len(members) >= BATCH_SIZE:
                out.append(members[:BATCH_SIZE])
                members = members[BATCH_SIZE:]
            if len(rest) + len(members) > BATCH_SIZE:
                out.append(rest)
                rest = []
            rest = rest + members
        if rest:
            out.append(rest)
    return out


def known_for(occasion: Occasion, decisions: list[Note]) -> list[dict[str, Any]]:
    """The decisions already on record a request names: those about a module of the occasion or with a title
    word of one of its changes. Most shared modules first, then most shared words, then the newest."""
    modules = set(occasion.modules) | {m for c in occasion.changes for m in c.payload.get("modules") or []}
    words = {w for c in occasion.changes for w in keywords(str(c.payload.get("title") or ""))}
    found = []
    for note in sorted(decisions, key=lambda n: (n.payload.get("date") or n.valid_from, n.id), reverse=True):
        shared = (len(modules & set(module_refs(note))), len(words & keywords(note.payload["title"])))
        if any(shared):
            found.append((shared, note))
    found.sort(key=lambda entry: entry[0], reverse=True)  # stable: the newest stays first among equals
    return [{"adr": n.payload["adr_id"], "title": n.payload["title"], "origin": n.payload["origin"],
             "date": (n.payload.get("date") or n.valid_from)[:10], "decision": n.payload.get("decision", "")}
            for _, n in found[:MAX_KNOWN]]


def readable(payload: dict[str, Any]) -> str:
    """The text of a pull request or an issue as a reader reads it: the whole text the board holds, without the
    comments and check boxes of a template and without the sections that say how to test or review. It is cut
    after that, so a long template does not push the description out."""
    text = _CHECKLIST.sub("", _COMMENT.sub("", f"{payload.get('body') or ''}{payload.get('body_rest') or ''}"))
    kept, skipped = [], 0  # skipped: the level of the heading whose section is left out
    for line in text.splitlines():
        heading = _HEADING.match(line.strip())
        if heading:
            level = len(heading.group(1))
            if skipped and level > skipped:
                continue
            skipped = level if _NO_DECISION.search(heading.group(2)) else 0
        if not skipped and line.strip():
            kept.append(line.rstrip())
    return "\n".join(kept)[:MAX_TEXT]


def texts_of(ctx: RunContext, changes: list[Note]) -> list[Note]:
    """The pull request and issue notes the changes link: their text is more than the start a change holds."""
    ids = sorted({r.dst for change in changes for r in ctx.board.outgoing(change.id, "relates_to")})
    notes = sorted(ctx.board.get_many(ids), key=lambda n: (n.payload.get("number") or 0, n.id))
    return ([n for n in notes if n.kind == "github.pull_request"]
            + [n for n in notes if n.kind == "github.issue"][:MAX_ISSUES])


def sent(note: Note, with_text: set[int]) -> dict[str, Any]:
    """One note as the model sees it. Of a pull request or an issue only what a reader of it reads
    (``readable``). Of a change what says what it was, and its intent only when
    the pack holds no pull request with the whole text."""
    p = note.payload
    if note.kind in ("github.pull_request", "github.issue"):
        return pack_entry(note, {"number": p.get("number"), "title": p.get("title"), "body": readable(p),
                                 "labels": p.get("labels")})
    if note.kind == "change":
        fields = ["change_id", "title", "pr_number", "issue_numbers", "merged_at", "labels", "files", "modules"]
        if p.get("pr_number") not in with_text:
            fields.append("intent")
        return pack_entry(note, {k: p.get(k) for k in fields})
    return pack_entry(note)


def draft_id(change: Note) -> str:
    """The id of the draft a change leads: "derived-pr-123" or "derived-commit-<sha12>"."""
    return "derived-" + change.payload["change_id"].replace(":", "-")


def _fake(occasion: Occasion) -> dict[str, Any]:
    entry = {"reason": "", "alternatives": "", "reason_sources": []}
    if occasion.sort == "step":
        frame, modules = occasion.frame, ", ".join(occasion.modules) or "the codebase"
        return {"decisions": [{
            **entry, "title": f"Restructure {modules}", "kind": "structure",
            "kind_reason": "The dependencies between modules changed.",
            "context": f"Between {frame.date_from[:10]} and {frame.date[:10]} the dependencies of {modules} changed.",
            "decision": f"The changes suggest that the team decided to restructure {modules}.",
            "consequences": "The measured differences of the step are the visible effect.",
            "sources": [occasion.pack[0].id, *(c.id for c in occasion.changes[:3])]}],
            **({"features": []} if occasion.changes else {})}
    found = [c for c in occasion.changes if FAKE_WORDS.search(str(c.payload["title"]))][:most_decisions(occasion)]
    return {"decisions": [{
        **entry, "title": str(c.payload["title"]), "kind": "technology",
        "kind_reason": "The title of the change names a means that is chosen or replaced.",
        "context": "Before this change the code followed another approach.",
        "decision": "The changes suggest that the team decided what the title of the change says.",
        "consequences": "The pack shows no measured effect.", "sources": [c.id]} for c in found], "features": []}


class AdrRetro(Thinker):
    id = "adr.retro"
    version = "4.0.0"
    type = "llm"
    level = 3
    stage = 3
    frame = "repo"
    consumes = needs("change", "change.triage") + optional("drift.item", "drift.changepoint", "git.commit",
                                                            "github.pull_request", "github.issue", "adr.review")
    produces = ("adr", "adr.occasion", "adr.coverage")
    budget_tokens = 5_000_000  # the default of the limit adr_budget_tokens
    timeout_seconds = 3 * 3600  # asks every occasion of the history: 20 minutes for 3 USD of tokens on Artemis
    model_use = (
        "Drafts the architecture decisions nobody wrote down, from the pull requests and issues of the time. "
        "What the team wanted is only in those texts, and a rule cannot read them."
    )

    def token_budget(self, ctx: RunContext) -> int:
        # no part of the fingerprint: another budget is no other input, it only moves where a run stops
        return int(os.environ.get("CHECKY_ADR_BUDGET_TOKENS") or ctx.repo.limit("adr_budget_tokens", self.budget_tokens))

    def fingerprint(self, ctx: RunContext) -> Any:
        return {"frames": [f.key for f in self._steps(ctx)]}  # a new snapshot closes a step

    @staticmethod
    def _steps(ctx: RunContext) -> list[Frame]:
        """The steps between neighbouring snapshots. A relative snapshot (30 days before the head, the commit
        before it) is no step, as in drift.changepoint: it moves with the head and would split a step in two,
        so the record of decisions would change with every new commit (docs/adr/0251)."""
        pairs = {f.key: f for f in ctx.frames if f.type == "pair"}
        snaps = [f for f in ctx.snapshot_frames() if not f.relative]
        return [pairs[key] for a, b in zip(snaps, snaps[1:], strict=False)
                if (key := f"pair:{a.commit[:12]}..{b.commit[:12]}") in pairs]

    def run(self, ctx: RunContext) -> None:
        changes = {c.payload["change_id"]: c for c in ctx.inputs("change")}
        sorts = {t.payload["change_id"]: t.payload["sort"] for t in ctx.inputs("change.triage")
                 if t.payload["change_id"] in changes}
        passed = [changes[i] for i in sorted(sorts) if sorts[i] in PASSED]
        # what humans said comes first and costs nothing: a confirmed decision is written from its review,
        # and neither it nor a rejected one is written from a model answer again
        reviews = {n.payload["adr_id"]: n for n in ctx.inputs("adr.review") if n.payload.get("in_force")}
        settled = set(reviews)
        # what is on record already and goes with every request: the records the team wrote, then what this
        # run confirms, keeps and writes
        known = [n for n in ctx.board.notes("adr") if n.thinker != self.id]
        confirmed = [note for _, review in sorted(reviews.items()) if review.payload["verdict"] in ACCEPTING
                     if (note := self._freeze(ctx, review)) is not None]
        known.extend(confirmed)
        frozen = len(confirmed)

        # the steps between neighbouring snapshots, with the differences of the module graph in each
        steps = self._steps(ctx)
        items: dict[str, list[Note]] = {}
        compared = set()  # frames with any measured difference: there the two snapshots were compared
        for item in ctx.inputs("drift.item"):
            compared.add(item.frame)
            if about_the_graph(item):
                items.setdefault(item.frame, []).append(item)
        signals = Signals([f for f in steps if f.key in compared], items, ctx.inputs("git.commit"))
        # The last step ends at the newest snapshot, which moves with every commit: it is asked when a later
        # snapshot closes it. Until then its changes are read in batches. A repository with one step has only that.
        closed = [f for f in (steps[:-1] if len(steps) > 1 else steps) if items.get(f.key)]

        # the memory: markers of this version and these models, from the whole history of the board
        me = input_key(ctx, [])
        markers, covered, answered = [], set(), set()
        found = ctx.board.notes("adr.occasion", frames=[ctx.frame.key], current_only=False)
        # steps first, then by id: which of two markers counts must not depend on more than that
        for marker in sorted(found, key=lambda n: (n.payload.get("occasion") != "step", n.id)):
            p = marker.payload
            if (marker.thinker != self.id or p.get("asked_by") != me or p["key"] in answered
                    or any(i not in changes or i in covered for i in p["changes"])
                    or (p["occasion"] == "step" and p["key"] not in {f"step:{f.key}" for f in closed})):
                continue
            markers.append(marker)
            answered.add(p["key"])
            covered.update(p["changes"])

        occasions: list[Occasion] = []
        reserved: set[str] = set()
        points = {(n.payload["from_commit"], n.payload["to_commit"]): n for n in ctx.inputs("drift.changepoint")}
        for frame in sorted(closed, key=lambda f: f.date or ""):
            if f"step:{frame.key}" in answered:
                continue
            largest = sorted(items[frame.key], key=lambda n: (-float(n.payload.get("magnitude", 0.0)), n.id))[:MAX_ITEMS]
            weight: dict[str, float] = {}
            for item in largest:
                for module in item.payload.get("modules", []):
                    weight[module] = weight.get(module, 0.0) + float(item.payload.get("magnitude", 0.0))
            modules = sorted(weight, key=lambda m: (-weight[m], m))[:MAX_MODULES]
            used = step_changes(frame, set(modules), passed)
            # A step that closes after its changes were read in batches reads them once more, as what happened
            # in that time. They stay with the marker that named them first: one change, one marker.
            own = [c for c in used if c.payload["change_id"] not in covered]
            reserved.update(c.payload["change_id"] for c in own)
            point = points.get((frame.commit_from, frame.commit))
            pack = [*([point] if point else []), *largest, *used, *texts_of(ctx, used)]
            occasions.append(Occasion("step", f"step:{frame.key}", pack, used, own, frame, tuple(sorted(modules)),
                                      point.id if point else None))
        # a change that would lead a reviewed decision is not asked about: a human said what it is
        waiting = [c for c in passed if c.payload["change_id"] not in covered | reserved and draft_id(c) not in settled]
        for batch in batches(waiting):
            key = "batch:" + content_hash(sorted(c.payload["change_id"] for c in batch))
            occasions.append(Occasion("batch", key, [*batch, *texts_of(ctx, batch)], batch, batch))
        # the oldest first, so a later occasion knows what the earlier ones gave

        def when(o: Occasion) -> str:
            return o.frame.date or "" if o.frame else max(merged(c) for c in o.changes)

        occasions.sort(key=when)

        counts = {"asked": 0, "kept": 0, "refused": 0}
        written: set[str] = set(settled)  # decision ids of this run: one change leads one draft
        try:
            for marker in markers:  # keep first, then ask: a run that stops early loses nothing
                ctx.keep(marker)
                for draft in ctx.board.get_many(marker.payload["drafts"]):
                    if draft.payload["adr_id"] not in written:
                        known.append(ctx.keep(draft))
                        written.add(draft.payload["adr_id"])
                        counts["kept"] += 1
            if occasions and not ctx.repo.limit("adr_ask", True):
                # `checky review` applies a verdict: it must not pay for occasions the verdict has nothing to
                # do with. The run is partial, so the next `checky run` asks them.
                raise BudgetExceeded("this run asks no new occasion (adr_ask is off)")
            # the occasions of one quarter are asked at the same time, the quarters one after the other: a
            # later quarter knows the drafts of the earlier ones (docs/adr/0342). The drafts are written in
            # the order of the occasions: which change leads which draft depends on that order.
            done = 0
            for _, group in groupby(occasions, key=lambda o: quarter(when(o)) if when(o) else ""):
                wave = [(occasion, known_for(occasion, known)) for occasion in group]
                asks = [partial(self._question, ctx, occasion, signals, on_record) for occasion, on_record in wave]
                for (occasion, on_record), answered in zip(wave, ctx.models.together(asks), strict=True):
                    ctx.progress(done, len(occasions))
                    done += 1
                    marker = self._ask_occasion(ctx, occasion, signals, me, written, counts, answered, on_record,
                                                known)
                    if marker is not None:
                        markers.append(marker)
        finally:  # also when the budget ended the run: the page says how far the record is
            self._coverage(ctx, changes, sorts, markers, len(written - settled) + frozen, closed, reviews)
        ctx.log(f"{counts['asked']} occasions asked, {len(written) - counts['kept'] - len(settled)} drafts written, "
                f"{counts['kept']} kept from an earlier run, {frozen} confirmed by a human, "
                f"{counts['refused']} answers refused before the gate")

    def _question(self, ctx: RunContext, occasion: Occasion, signals: Signals,
                  on_record: list[dict[str, Any]]) -> tuple[Any, str | None]:
        """Ask one occasion, with one more request when the answer has a problem. Reads nothing from the
        board, so the occasions can be asked at the same time."""
        pack = occasion.pack
        measured = {c.id: signals.of(c) for c in occasion.changes}
        with_text = {n.payload.get("number") for n in pack if n.kind == "github.pull_request"}
        user = json.dumps({"occasion": occasion.sort, "pack": [sent(n, with_text) for n in pack],
                           "pull_requests": pull_requests(pack), "issues": issues(pack), "signals": measured,
                           "known": on_record}, ensure_ascii=False)
        ask = partial(self._ask, ctx, user, answer_schema(occasion, on_record), partial(_fake, occasion))
        return ask_checked(ask, partial(answer_problem, pack), RETRY_ADVICE)

    def _ask_occasion(self, ctx: RunContext, occasion: Occasion, signals: Signals, me: str, written: set[str],
                      counts: dict[str, int], answered: Callable[[], tuple[Any, str | None]],
                      on_record: list[dict[str, Any]], known: list[Note]) -> Note | None:
        """Emit the drafts of one occasion from its answer, then its marker. Returns the marker, or None when
        the model gave no usable answer: such an occasion is asked again by the next run. A draft it writes
        joins ``known``, for the occasions of the quarters after it."""
        pack = occasion.pack
        key = input_key(ctx, pack)
        measured = {c.id: signals.of(c) for c in occasion.changes}
        what = (f"the step from {occasion.frame.label_from} to {occasion.frame.label_to}" if occasion.frame else
                f"{len(occasion.changes)} change{'' if len(occasion.changes) == 1 else 's'} of "
                f"{quarter(merged(occasion.changes[0]))}")
        try:
            result, _problem = answered()
        except ModelRefused as err:  # one unusable answer must not cost the others
            ctx.reject("answer", str(err), "adr", f"Decisions about {what}.")
            counts["refused"] += 1
            return None
        counts["asked"] += 1
        good, bad = accepted(pack, result.data)
        for title, problem in bad:
            ctx.reject("note", f"refused after one more request: {problem}", "adr", title)
            counts["refused"] += 1
        adr_ids, drafts, architecture = [], [], set()
        for entry in good:
            lead = lead_change(pack, entry)
            adr_id = draft_id(lead) if lead is not None else "derived-" + content_hash(occasion.key, 8)
            adr_ids.append(adr_id)
            cited = [n for n in pack if n.kind == "change" and n.id in set(read_ids(entry))]
            architecture.update(c.payload["change_id"] for c in cited)
            if adr_id in written:
                ctx.log(f"{adr_id} is reviewed or already written from another occasion, this draft is left out")
                continue
            touched = sorted({m for c in cited for m in c.payload.get("modules", [])})
            modules = (sorted(set(occasion.modules) & set(touched)) or list(occasion.modules)) if occasion.frame else touched
            date = merged(lead) if lead is not None else occasion.frame.date
            # measured, not asked for: what the cited changes did to the graph and to the build
            moved = [measured[c.id]["moved_graph"] for c in cited]
            graph = True if any(n.kind == "drift.item" and n.id in set(read_ids(entry)) for n in pack) or any(moved) \
                else None if all(m is None for m in moved) else False
            payload = {"adr_id": adr_id, "title": str(entry.get("title", "")), "origin": "derived",
                       "adr_status": "proposed", "date": date, "kind": entry["kind"],
                       **{field: str(entry.get(field) or "") for field in TEXT_FIELDS[1:]},
                       "signals": {"moved_graph": graph, "build_files": any(measured[c.id]["build_files"] for c in cited)},
                       "kind_unsure": entry["kind"] == "structure" and graph is not True,
                       "sources": read_ids(entry), "reason_sources": read_ids(entry, "reason_sources"),
                       "continues": c if (c := entry.get("continues")) in {k["adr"] for k in on_record} else None,
                       "model": result.model, "occasion": occasion.key, "changepoint": occasion.changepoint,
                       "change": lead.payload["change_id"] if lead is not None else None, "input_key": key}
            subjects = [subject("adr", adr_id), *(subject("module", m) for m in modules)]
            # derived from what it rests on: the notes it cites, the ones its text names by number, and the
            # measured differences of a step. Not from every change of a batch.
            texts = " ".join(payload[field] for field in TEXT_FIELDS)
            named = {int(n) for n in re.findall(r"(?:#|\bPR |\bpull request |\bissue )(\d+)", texts, re.IGNORECASE)}
            hashes = set(re.findall(r"\b[0-9a-f]{7,40}\b", texts))

            def names(n: Note, named: set[int] = named, hashes: set[str] = hashes) -> bool:
                # the text names this note: a review must be able to cite it later
                if n.kind != "change":
                    return n.payload.get("number") in named
                return bool({n.payload.get("pr_number"), *(n.payload.get("issue_numbers") or [])} & named
                            or any(sha.startswith(h) for sha in n.payload.get("commits") or [] for h in hashes))

            rests_on = [n for n in pack if n.id in set(payload["sources"]) | set(payload["reason_sources"])
                        or n.kind in ("drift.item", "drift.changepoint") or names(n)]
            note = ctx.emit(ctx.note("adr", f"Derived decision (draft): {payload['title']}", subjects, payload,
                                     valid_from=date, status="proposed", confidence=confidence_of(pack, entry)),
                            sources=rests_on, pack=pack)
            if note is None:
                counts["refused"] += 1
                continue
            written.add(adr_id)
            drafts.append(note.id)
            known.append(note)
            for source in sorted(set(payload["sources"]) | set(payload["reason_sources"])):
                ctx.relate(note, source, "evidence")
        # the marker comes last: it says this occasion is answered, so it is not paid again
        # a change that only carries out a known decision is architecture too, it just gets no second draft
        architecture.update(n.payload["change_id"] for n in occasion.changes
                            if n.id in set(read_ids(result.data, "repeats")))
        features = {n.payload["change_id"] for n in occasion.changes
                    if n.id in set(read_ids(result.data, "features"))} - architecture
        classified = {c.payload["change_id"]: "architecture" if c.payload["change_id"] in architecture else
                      "feature" if c.payload["change_id"] in features else "none" for c in occasion.own}
        count = f"{len(good)} decision{'' if len(good) == 1 else 's'}"
        frame = occasion.frame
        return ctx.emit(
            ctx.note("adr.occasion", f"A model was asked once for decisions about {what}: {count}.",
                     [subject("repo", ctx.repo.name)],
                     {"occasion": occasion.sort, "key": occasion.key, "asked_by": me, "changes": sorted(classified),
                      "classified": classified, "decisions": len(good), "adr_ids": sorted(adr_ids), "drafts": drafts,
                      "refused": len(bad), "period": quarter(merged(occasion.changes[0])) if not frame else None,
                      "window_from": frame.date_from if frame else None, "window_to": frame.date if frame else None,
                      "model": result.model, "input_key": key},
                     valid_from=frame.date if frame else max(merged(c) for c in occasion.changes)),
            sources=[n for n in pack if n.kind in ("change", "drift.item")])

    @staticmethod
    def _coverage(ctx: RunContext, changes: dict[str, Note], sorts: dict[str, str], markers: list[Note],
                  decisions: int, closed: list[Frame], reviews: dict[str, Note]) -> None:
        """One note that says how far the record is: how many changes are sorted, how many a model read and
        what it made of them, per quarter. A view reads it instead of thousands of notes."""
        classified = {i: sort for m in markers for i, sort in m.payload["classified"].items()}
        rejected = [n for n in reviews.values() if n.payload["verdict"] == "rejected"]
        # a change that leads a reviewed decision is never asked about: the verdict says what it is
        for change_id, change in changes.items():
            review = reviews.get(draft_id(change))
            if review is not None and change_id not in classified:
                classified[change_id] = ("architecture" if review.payload["verdict"] in ACCEPTING else
                                         "feature" if review.payload.get("ground") == "not_architecture" else "none")
        periods: dict[str, dict[str, int]] = {}
        totals = dict.fromkeys(("changes", "sorted", "architecture", "feature", "none", "waiting"), 0)
        for change_id, change in changes.items():
            sort = sorts.get(change_id)
            # what the larger model said wins over the first sort. "waiting": passed on, and no model read it yet
            final = classified.get(change_id) or ("waiting" if sort in PASSED else sort)
            row = periods.setdefault(quarter(merged(change)), dict.fromkeys(totals, 0))
            for counter in (row, totals):
                counter["changes"] += 1
                counter["sorted"] += sort is not None
                if final:
                    counter[final] += 1
        asked = {m.payload["key"] for m in markers}
        payload = {**totals, "decisions": decisions, "read": len(classified),
                   "passed_on": sum(sort in PASSED for sort in sorts.values()),
                   "occasions": len(markers),
                   "not_architecture": sum(n.payload.get("ground") == "not_architecture" for n in rejected),
                   "periods": [{"period": name, **periods[name]} for name in sorted(periods)],
                   "steps": [{"from": f.date_from, "to": f.date, "label_from": f.label_from, "label_to": f.label_to,
                              "asked": f"step:{f.key}" in asked}
                             for f in sorted(closed, key=lambda f: f.date or "")],
                   "since": min((merged(c) for c in changes.values()), default=None)}
        done = "complete" if not totals["waiting"] and totals["sorted"] == totals["changes"] else "not complete yet"
        ctx.emit(ctx.note("adr.coverage",
                          f"{totals['sorted']} of {totals['changes']} changes are sorted and a model read "
                          f"{len(classified)} of them for decisions: {decisions} architecture decisions, the record is {done}.",
                          [subject("repo", ctx.repo.name)], payload),
                 # one small source: the counts are in the payload, and an export must not follow this note
                 # to every marker and from there to every change a model read
                 sources=ctx.inputs("change.triage")[:1])

    @staticmethod
    def _freeze(ctx: RunContext, review: Note) -> Note | None:
        """Write a decision a human confirmed, from the text the reviewer saw. No model is asked.

        The pack is the review and the sources of the draft that are still on the board. The review names the
        pull requests, issues and commits of the draft in its subject, so the text passes the gate when a
        source has another id by now."""
        r, draft = review.payload, review.payload.get("draft") or {}
        if not draft.get("title") or not draft.get("decision"):
            ctx.reject("note", "the review holds no text of the decision", "adr", review.summary)
            return None
        there = {n.id: n for n in ctx.board.get_many([*draft.get("sources", []), *draft.get("reason_sources", [])])
                 if n.kind != "adr.review"}
        pack = [review, *(there[i] for i in sorted(there))]
        payload = {"adr_id": r["adr_id"], "title": str(draft["title"]), "origin": "confirmed", "adr_status": "accepted",
                   "date": draft.get("date"), **{field: str(draft.get(field) or "") for field in TEXT_FIELDS[1:]},
                   "sources": sorted({review.id, *(i for i in draft.get("sources", []) if i in there)}),
                   "reason_sources": sorted(i for i in draft.get("reason_sources", []) if i in there),
                   "model": str(draft.get("model") or ""), "changepoint": draft.get("changepoint"),
                   "change": draft.get("change"), "kind": str(draft.get("kind") or ""),
                   "signals": draft.get("signals") or {}, "kind_unsure": bool(draft.get("kind_unsure")),
                   "review": {"verdict": r["verdict"], "reviewer": r.get("reviewer", ""), "at": r.get("at", ""),
                              "comment": r.get("comment", ""), "note": review.id},
                   "reviewer_reason": str(r.get("reason") or ""),
                   "reviewer_alternatives": str(r.get("alternatives") or "")}
        subjects = [subject("adr", r["adr_id"]), *(subject("module", m) for m in sorted(draft.get("modules", [])))]
        note = ctx.emit(
            ctx.note("adr", f"Derived decision (confirmed by {r.get('reviewer') or 'a human'}): {payload['title']}",
                     subjects, payload, valid_from=draft.get("date") or review.valid_from, status="active",
                     confidence=draft.get("confidence")),
            sources=pack, pack=pack)
        if note is not None:
            for cited in sorted(set(payload["sources"]) | set(payload["reason_sources"])):
                ctx.relate(note, cited, "evidence")
        return note

    @staticmethod
    def _ask(ctx: RunContext, user: str, schema: dict[str, Any], fake: Any, extra: str) -> Any:
        return ctx.models.claude(system=SYSTEM, user=user + extra, schema=schema, fake=fake, max_tokens=8000)
