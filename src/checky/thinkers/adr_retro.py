"""adr.retro: writes drafts of architecture decisions nobody wrote down, from the history.

A draft has an occasion. There are two kinds:
- a changepoint: a time window in which the module graph changed a lot. The model reads the drift items of
  the window and the changes merged in it, and returns one to three decisions. A window with several
  unrelated restructurings gives several drafts, each with its own sources.
- a change that reads like a decision although the graph did not move: a migration, a replaced library, a
  new convention. The words of its title pick it (``decision_changes``), and the model may answer that it
  is no decision. Changes a changepoint already uses are left out.

The model also gets the text of the pull request and of the linked issues, not only the start of it.

Each draft says what was decided, the reason a change states (or none), the alternatives a change
discusses (or none) and what the pack shows as consequences. Its date is the merge date of the first
change it cites, and its id names that change ("derived-pr-123"), so the id stays the same in later runs.
``confidence`` is computed, not asked for (``confidence_of``).

The result is a reasoned guess. It has origin "derived" and status "proposed", and never causes a rule
violation. A human reviews a draft in the dashboard (``checky review``, the notes of ``feed.reviews``):
- confirmed, or confirmed with a correction: the decision is frozen. It is written from the text the
  reviewer saw, with origin "confirmed" and status "accepted", and no model is asked about it again.
  A correction stands next to the model text, in the words of the reviewer.
- rejected: no draft with this id is written, and a single change with this id is not asked about.

A draft can name only notes of its pack as sources: the answer schema lists the ids of that pack
(docs/adr/0186). Before a draft is emitted the thinker runs the checks of the write gate on its text.
When a check fails the model is asked once more with the reason. Of the second answer the drafts that
pass are written and the others are recorded as refused.

Every occasion is asked once. The answer leaves a marker (kind ``adr.occasion``): which occasion, with which
pack (``input_key``), and how many decisions it gave, also when it gave none. An occasion with a marker for
the same pack, thinker version and models is not asked again: its marker and its drafts are kept. So the
first run finds many occasions without a marker and later runs only new ones.

There is no limit on the number of occasions. A run may use ``adr_budget_tokens`` tokens (the environment
variable CHECKY_ADR_BUDGET_TOKENS wins, for the first run over a long history). When they are used up the
run is partial, and the next run goes on where it stopped. See docs/adr/0064, 0120, 0231 to 0234 and 0244.
"""

from __future__ import annotations

import json
import os
import re
from functools import partial
from typing import Any

from checky.board.gate import check_code_mentions, check_references, pack_refs
from checky.board.model import Note, content_hash, subject
from checky.llm.gateway import ModelRefused
from checky.reviews import ACCEPTING
from checky.runner.manifest import RunContext, Thinker, needs, optional
from checky.thinkers.model_support import (
    ask_checked,
    earlier,
    id_enum,
    input_key,
    module_refs,
    pack_entry,
    pull_requests,
)

MAX_ITEMS = 20  # drift items per changepoint
MAX_CHANGES = 8
MAX_DECISIONS = 3  # drafts per changepoint
MAX_ISSUES = 8  # issue texts per pack

TEXT_FIELDS = ("title", "context", "decision", "reason", "alternatives", "consequences")
REASON_KINDS = ("change", "github.pull_request", "github.issue")  # only these can state a reason
# shortcut: the title alone picks a decision that moved no module, upgrade to the changed build files
# (git.commit holds the paths) when library choices are missed
DECISION_WORDS = re.compile(
    r"\b(migrat\w*|replac\w*|switch\w*|introduc\w*|adopt\w*|deprecat\w*|convert\w*|enforc\w*|standardi[sz]\w*"
    r"|unif(?:y|ies|ied)|consolidat\w*|extract\w*|split\w*|convention\w*|instead of|drop\w* support)\b", re.IGNORECASE)

SYSTEM = """You write drafts of architecture decision records for a codebase, after the fact.
You get an evidence pack: a JSON list of notes, each with id, kind, summary and payload. The pack is all you know.
It has one of two shapes:
- a changepoint (a time window in which the module structure changed a lot), the measured differences and the
  changes merged in that window, with the text of their pull requests and issues;
- one change that may be a decision of its own, with the text of its pull request and issues.

Answer with "decisions", a list. One entry is one decision: one thing the team chose, which could have been chosen
otherwise. Changes that serve the same choice belong to one entry. Unrelated choices in the same window are
separate entries, each with its own sources. Do not sum up a period. For a changepoint give one to three entries.
For a single change give one entry, or an empty list when the change is no architecture decision (a bug fix, a
version bump, a rename, a clean-up).

Each entry is a reasoned guess, and a reader must see that:
- "title" names the choice in a short phrase, not the time window.
- "decision" starts with "The changes suggest that the team decided ..." and says what was decided.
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


def answer_schema(pack: list[Note], single: bool = False) -> dict[str, Any]:
    """The answer schema of one call. A source can only be the id of a note of this pack.

    ``single``: the occasion is one change. Then the list has at most one entry and may be empty.
    A changepoint whose pack holds no change gets one entry too: without a change to lead them, two
    decisions would share one id."""
    most = MAX_DECISIONS if any(n.kind == "change" for n in pack) and not single else 1
    ids = id_enum(pack)
    text = {"type": "string"}
    entry = {
        "type": "object",
        "additionalProperties": False,
        "required": [*TEXT_FIELDS, "sources", "reason_sources"],
        "properties": {**dict.fromkeys(TEXT_FIELDS, text),
                       "sources": {"type": "array", "minItems": 1, "items": ids},
                       "reason_sources": {"type": "array", "items": ids}},
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["decisions"],
        "properties": {"decisions": {"type": "array", "minItems": 0 if single else 1,
                                     "maxItems": most, "items": entry}},
    }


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


def answer_problem(pack: list[Note], single: bool, answer: dict[str, Any]) -> str | None:
    """The first reason a part of this answer is refused for, or None."""
    if not single and not read_decisions(answer):
        return "the answer names no decision"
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


def changes_for(changepoint: Note, changes: list[Note]) -> list[Note]:
    """Changes merged in the window (whole days) that touch the modules of the changepoint.

    Order: with a pull request number and an intent text first, then most shared modules, most
    files, id. The first MAX_CHANGES are used.
    """
    p = changepoint.payload
    modules, start, end = set(p.get("modules", [])), p["window_from"][:10], p["window_to"][:10]
    found = []
    for change in changes:
        overlap = len(modules & set(change.payload.get("modules", [])))
        if start <= merged(change)[:10] <= end and (overlap or not modules):
            documented = bool(change.payload.get("pr_number")) and bool(change.payload.get("intent"))
            found.append((not documented, -overlap, -int(change.payload.get("files", 0)), change.id, change))
    return [entry[-1] for entry in sorted(found, key=lambda e: e[:-1])[:MAX_CHANGES]]


def decision_changes(changes: list[Note], taken: set[str]) -> list[Note]:
    """Changes that read like a decision of their own: a pull request with a text whose title has a word
    like "migrate", "replace" or "introduce". No reverts, no changes of a dependency bot, none in ``taken``.

    Order: widest first (three modules or more, twenty files or more), then most files, id."""
    found = []
    for change in changes:
        p = change.payload
        title = str(p.get("title") or "")
        text = str(p.get("intent") or "")
        if (change.id in taken or not p.get("pr_number") or len(text) <= len(title) + 2
                or title.lower().startswith("revert") or "dependencies" in (p.get("labels") or [])
                or not DECISION_WORDS.search(title)):
            continue
        files = int(p.get("files", 0))
        found.append((-((len(p.get("modules", [])) >= 3) + (files >= 20)), -files, change.id, change))
    return [entry[-1] for entry in sorted(found, key=lambda e: e[:-1])]


def texts_of(ctx: RunContext, changes: list[Note]) -> list[Note]:
    """The pull request and issue notes the changes link: their text is more than the start a change holds."""
    ids = sorted({r.dst for change in changes for r in ctx.board.outgoing(change.id, "relates_to")})
    notes = sorted(ctx.board.get_many(ids), key=lambda n: (n.payload.get("number") or 0, n.id))
    return ([n for n in notes if n.kind == "github.pull_request"]
            + [n for n in notes if n.kind == "github.issue"][:MAX_ISSUES])


def sent(note: Note) -> dict[str, Any]:
    """One note as the model sees it. Of a pull request or an issue only what a reader of it reads."""
    if note.kind in ("github.pull_request", "github.issue"):
        return pack_entry(note, {k: note.payload.get(k) for k in ("number", "title", "body", "labels")})
    return pack_entry(note)


def draft_id(change: Note) -> str:
    """The id of the draft a change leads: "derived-pr-123" or "derived-commit-<sha12>"."""
    return "derived-" + change.payload["change_id"].replace(":", "-")


def _fake(anchor: Note, changes: list[Note]) -> dict[str, Any]:
    p = anchor.payload
    if anchor.kind == "change":
        return {"decisions": [{
            "title": str(p["title"]), "context": "Before this change the code followed another approach.",
            "decision": "The changes suggest that the team decided what the title of the change says.",
            "reason": "", "alternatives": "", "consequences": "The pack shows no measured effect.",
            "sources": [anchor.id], "reason_sources": []}]}
    modules = ", ".join(sorted(p.get("modules", []))) or "the codebase"
    return {"decisions": [{
        "title": f"Restructure {modules}",
        "context": f"Between {p['window_from'][:10]} and {p['window_to'][:10]} the dependencies of {modules} "
                   "changed more than in other periods.",
        "decision": f"The changes suggest that the team decided to restructure {modules}.",
        "reason": "", "alternatives": "",
        "consequences": "The measured differences of the window are the visible effect.",
        "sources": [anchor.id, *(c.id for c in changes[:3])], "reason_sources": []}]}


class AdrRetro(Thinker):
    id = "adr.retro"
    version = "2.2.0"
    type = "llm"
    level = 3
    stage = 3
    frame = "repo"
    consumes = needs("change") + optional("drift.changepoint", "github.pull_request", "github.issue", "adr.review")
    produces = ("adr", "adr.occasion")
    budget_tokens = 400_000  # the default of the limit adr_budget_tokens

    def token_budget(self, ctx: RunContext) -> int:
        # no part of the fingerprint: another budget is no other input, it only moves where a run stops
        return int(os.environ.get("CHECKY_ADR_BUDGET_TOKENS") or ctx.repo.limit("adr_budget_tokens", self.budget_tokens))

    def run(self, ctx: RunContext) -> None:
        changepoints = sorted(ctx.inputs("drift.changepoint"), key=lambda n: (-float(n.payload["score"]), n.id))
        changes = ctx.inputs("change")
        # what humans said comes first and costs nothing: a confirmed decision is written from its review,
        # and neither it nor a rejected one is written from a model answer again
        reviews = {n.payload["adr_id"]: n for n in ctx.inputs("adr.review") if n.payload.get("in_force")}
        settled = set(reviews)
        frozen = sum(self._freeze(ctx, review) is not None
                     for _, review in sorted(reviews.items()) if review.payload["verdict"] in ACCEPTING)
        occasions: list[tuple[Note, list[Note], list[Note]]] = []  # anchor, pack, changes of the pack
        taken: set[str] = set()
        for changepoint in changepoints:
            items = sorted(ctx.board.get_many(changepoint.payload.get("items", [])),
                           key=lambda n: (-float(n.payload.get("magnitude", 0.0)), n.id))[:MAX_ITEMS]
            used = changes_for(changepoint, changes)
            taken.update(c.id for c in used)
            if used and all(draft_id(c) in settled for c in used):
                continue  # every change of the window leads a reviewed decision: an answer could add nothing
            occasions.append((changepoint, [changepoint, *items, *used, *texts_of(ctx, used)], used))
        taken.update(c.id for c in changes if draft_id(c) in settled)  # a human said it: nothing to ask
        for change in decision_changes(changes, taken):
            occasions.append((change, [change, *texts_of(ctx, [change])], [change]))

        asked = kept = refused = 0
        written: set[str] = set(settled)  # decision ids of this run: one change leads one draft
        pending = []
        for anchor, pack, used in occasions:  # keep first, then ask: a run that stops early loses nothing
            key = input_key(ctx, pack)
            old = earlier(ctx, anchor, key)
            marker = next((n for n in old if n.kind == "adr.occasion"), None)
            if marker is None:
                pending.append((anchor, pack, key, used))
                continue
            ctx.keep(marker)  # asked before, whatever the answer was
            for draft in old:
                if draft.kind == "adr" and draft.payload["adr_id"] not in written:
                    ctx.keep(draft)
                    written.add(draft.payload["adr_id"])
                    kept += 1
        for anchor, pack, key, used in pending:
            single = anchor.kind == "change"
            user = json.dumps({"pack": [sent(n) for n in pack], "pull_requests": pull_requests(pack),
                               "issues": issues(pack)}, ensure_ascii=False)
            ask = partial(self._ask, ctx, user, answer_schema(pack, single), partial(_fake, anchor, used))
            try:
                result, _problem = ask_checked(ask, partial(answer_problem, pack, single), RETRY_ADVICE)
            except ModelRefused as err:  # one unusable answer must not cost the others
                ctx.reject("answer", str(err), "adr", anchor.summary)
                refused += 1
                continue
            asked += 1
            good, bad = accepted(pack, result.data)
            for title, problem in bad:
                ctx.reject("note", f"refused after one more request: {problem}", "adr", title)
                refused += 1
            if not single and not good and not bad:
                ctx.reject("note", "refused after one more request: the answer names no decision", "adr", anchor.summary)
                refused += 1
            adr_ids = []
            for entry in good:
                lead = lead_change(pack, entry)
                adr_id = draft_id(lead) if lead is not None else "derived-" + content_hash(anchor.id, 8)
                adr_ids.append(adr_id)
                if adr_id in written:
                    ctx.log(f"{adr_id} is reviewed or already written from another occasion, this draft is left out")
                    continue
                cited = [n for n in pack if n.kind == "change" and n.id in set(read_ids(entry))]
                touched = {m for c in cited for m in c.payload.get("modules", [])}
                if single:
                    modules = module_refs(anchor)
                else:
                    of_window = anchor.payload.get("modules", [])
                    modules = sorted(set(of_window) & touched) or sorted(of_window)
                date = merged(lead) if lead is not None else anchor.payload["window_to"]
                payload = {"adr_id": adr_id, "title": str(entry.get("title", "")), "origin": "derived",
                           "adr_status": "proposed", "date": date,
                           **{field: str(entry.get(field) or "") for field in TEXT_FIELDS[1:]},
                           "sources": read_ids(entry), "reason_sources": read_ids(entry, "reason_sources"),
                           "model": result.model, "changepoint": None if single else anchor.id,
                           "change": lead.payload["change_id"] if lead is not None else None, "input_key": key}
                subjects = [subject("adr", adr_id), *(subject("module", m) for m in modules)]
                note = ctx.emit(ctx.note("adr", f"Derived decision (draft): {payload['title']}", subjects, payload,
                                         valid_from=date, status="proposed", confidence=confidence_of(pack, entry)),
                                sources=pack, pack=pack)
                if note is None:
                    refused += 1
                    continue
                written.add(adr_id)
                for cited in sorted(set(payload["sources"]) | set(payload["reason_sources"])):
                    ctx.relate(note, cited, "evidence")
            # the marker comes last: it says this occasion is answered, so it is not paid again
            count = f"{len(good)} decision{'' if len(good) == 1 else 's'}"
            what = (f"change {anchor.payload['change_id']}" if single else
                    f"the changepoint from {anchor.payload['window_from'][:10]} to {anchor.payload['window_to'][:10]}")
            ctx.emit(ctx.note("adr.occasion", f"A model was asked once for decisions about {what}: {count}.",
                              anchor.subject,
                              {"occasion": "change" if single else "changepoint", "anchor": anchor.id,
                               "changes": [c.payload["change_id"] for c in used], "decisions": len(good),
                               "adr_ids": sorted(adr_ids), "refused": len(bad), "model": result.model,
                               "input_key": key},
                              valid_from=merged(anchor) if single else anchor.payload["window_to"]),
                     sources=[anchor])
        ctx.log(f"{asked} occasions asked, {len(written) - kept - len(settled)} drafts written, {kept} kept from an "
                f"earlier run, {frozen} confirmed by a human, {refused} answers refused before the gate")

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
                   "change": draft.get("change"),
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
