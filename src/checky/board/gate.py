"""The write gate. Nothing reaches the board without passing it.

It checks the schema of every note, the targets of every relation and, for output of a
model, every piece of evidence. A refused note is recorded in the run, not written.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from checky import kinds
from checky.board.model import RELATION_TYPES, STATUSES, Note, Rejection, Relation
from checky.board.store import Board

MODEL_TYPES = ("llm", "decision_model")
_PR = re.compile(r"(?<![\w/&])#(\d{1,6})\b")
# A label says that the numbers after it are pull requests, in any spelling, also for a list: "PRs #12, #13 and #14"
_PR_LABEL = re.compile(r"\b(PRs?|pull\s+requests?)\s*(?=#?\d)", re.IGNORECASE)
_LIST_ITEM = re.compile(r"\s*(#?)(\d{1,6})\b")
_LIST_SEP = re.compile(r"\s*(,\s*and|,\s*or|,|and|or|&|/)\s*(?=#?\d)", re.IGNORECASE)
_SHA = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b")
_SHA_NAMED = re.compile(r"\bcommits?\s+([0-9a-f]{7,40})\b", re.IGNORECASE)  # "commit 1234567": a hash of digits only
_TICK = re.compile(r"`([^`\n]*)`")  # every pair of back-ticks, so a short name cannot shift the pairing
# Code citations in plain prose: a file with a line, a file path, and names that only code has
# The file name may have several dots ("ghost.component.ts") and a long ending ("application.properties").
# A file with a line may name a range: "Scheduler.java:10-90".
_FILE_LINE = re.compile(
    r"(?<![\w/.-])((?:[\w.-]+/)*[\w-]+(?:\.[\w-]+)*\.[A-Za-z][A-Za-z0-9]{0,11}):(\d+)(?:\s*[-–—]\s*(\d+))?\b")
# The same as a link writes it: "Scheduler.java#L10" and "Scheduler.java#L10-L90", also at the end of a
# whole address ("https://github.com/o/r/blob/<commit>/src/Scheduler.java#L10-L90")
_FILE_ANCHOR = re.compile(
    r"((?:[\w.@~+-]+/)*[\w-]+(?:\.[\w-]+)*\.[A-Za-z][A-Za-z0-9]{0,11})#L(\d+)(?:\s*[-–—]\s*L?(\d+))?\b")
_PATH = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)+[\w-]+(?:\.[\w-]+)*\.[A-Za-z][A-Za-z0-9]{0,11})\b")
# A file name without a folder, for the endings that are no product names ("Node.js" and "README.md" are left out)
_FILE_NAME = re.compile(r"(?<![\w/.-])([A-Za-z_][\w-]*(?:\.[\w-]+)*\.(?:java|kt|scala|ts|tsx|py|go|rb|cs|cpp|xml|ya?ml|gradle"
                        r"|properties|sql|scss))(?![\w/-]|\.\w|:\d)")  # a full stop may end the sentence
_CODE_NAME = re.compile(
    r"\b(?:[A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+"  # InvoiceMailer: a capital inside the word
    r"|[a-z][a-z0-9]*[A-Z][A-Za-z0-9]*"  # getInvoice
    r"|[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+)\b"  # invoice_mailer
    r"|\b[A-Za-z_][\w.]*\(\)"  # send()
)
# Free text a person wrote about a change. It may name anything, so it vouches for no name.
FREE_TEXT_FIELDS = {"github.pull_request": ("body", "body_rest"), "github.issue": ("body", "body_rest"),
                    "git.commit": ("body", "body_rest", "trailers"), "change": ("intent",)}
# Payload fields that hold commit hashes as data, not as text
COMMIT_FIELDS = ("sha", "commit", "commits", "from_commit", "to_commit", "commit_from", "head_sha", "merge_commit_sha")
# Kinds whose model text may name code only from the pack, also without back-ticks (docs/adr/0181, 0199)
CODE_NAME_KINDS = ("adr", "topic")


def note_text(note: Note, skip: tuple[str, ...] = ()) -> str:
    """All text of a note, flattened. Evidence checks search in this. ``skip`` leaves out top-level payload fields."""
    parts: list[str] = [note.id, note.summary]

    def walk(value: Any, key: str = "") -> None:
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, bool) or value is None:
            return
        elif isinstance(value, int | float):
            parts.append(f"{key}:{value}" if key else str(value))
        elif isinstance(value, dict):
            for k, v in value.items():
                walk(v, k)
        elif isinstance(value, list):
            for v in value:
                walk(v, key)

    walk({k: v for k, v in note.payload.items() if k not in skip})
    walk(note.subject)
    walk(note.locator)
    return "\n".join(parts)


@dataclass
class PackRefs:
    """What an evidence pack can vouch for, by type (docs/adr/0180).

    ``prs``: numbers of github.pull_request notes, ``pr_number`` of changes and commits, subjects of type pr.
    ``issues``: numbers of github.issue notes, ``issue_numbers`` of changes, subjects of type issue.
    ``commits``: shas of git.commit notes, the commits of changes, locators, subjects of type commit and the
    commit fields of payloads (COMMIT_FIELDS). ``names``: the text of the notes without the free text of
    pull requests, issues, commits and changes (FREE_TEXT_FIELDS). ``spans``: path -> (start, end) of every
    place a payload names.
    """

    prs: set[int] = field(default_factory=set)
    issues: set[int] = field(default_factory=set)
    commits: set[str] = field(default_factory=set)
    names: str = ""
    spans: dict[str, list[tuple[int, int]]] = field(default_factory=dict)


def _ints(value: Any) -> list[int]:
    values = value if isinstance(value, list) else [value]
    return [int(v) for v in values if isinstance(v, int) and not isinstance(v, bool)]


def pack_refs(notes: Any) -> PackRefs:
    refs = PackRefs()
    names: list[str] = []
    for note in notes:
        p = note.payload
        if note.kind == "github.pull_request":
            refs.prs.update(_ints(p.get("number")))
        if note.kind == "github.issue":
            refs.issues.update(_ints(p.get("number")))
        refs.prs.update(_ints(p.get("pr_number")))
        if note.kind == "change":
            refs.issues.update(_ints(p.get("issue_numbers")))
            change_id = str(p.get("change_id", ""))
            if change_id.startswith("commit:"):
                refs.commits.add(change_id.removeprefix("commit:"))
        for s in note.subject:
            if s["type"] in ("pr", "issue") and str(s["ref"]).isdigit():
                (refs.prs if s["type"] == "pr" else refs.issues).add(int(s["ref"]))
            elif s["type"] == "commit":
                refs.commits.add(str(s["ref"]))
        if note.locator and note.locator.get("commit"):
            refs.commits.add(str(note.locator["commit"]))
        for name in COMMIT_FIELDS:
            values = p.get(name)
            refs.commits.update(v for v in (values if isinstance(values, list) else [values]) if isinstance(v, str))
        names.append(note_text(note, FREE_TEXT_FIELDS.get(note.kind, ())))
        _collect_spans(p, refs.spans)
    refs.commits = {c.lower() for c in refs.commits if len(c) >= 7}
    refs.names = "\n".join(names)
    return refs


def _collect_spans(value: Any, spans: dict[str, list[tuple[int, int]]]) -> None:
    """Every {path, start[, end]} or {path, line} inside a payload."""
    if isinstance(value, dict):
        path, start = value.get("path"), value.get("start", value.get("line"))
        if isinstance(path, str) and isinstance(start, int):
            end = value.get("end") if isinstance(value.get("end"), int) else start
            spans.setdefault(path, []).append((start, end))
        for v in value.values():
            _collect_spans(v, spans)
    elif isinstance(value, list):
        for v in value:
            _collect_spans(v, spans)


def _known_commit(sha: str, commits: set[str]) -> bool:
    """A short hash names the start of a full one, and a full hash may stand for a stored short one."""
    return any(known.startswith(sha) or sha.startswith(known) for known in commits)


def _has_name(name: str, text: str) -> bool:
    """True when ``name`` stands in ``text`` as a whole name: "Schedule" is not in "Scheduler", and
    "HistoryRepo" is not in "OrderHistoryRepository". A name that starts or ends with another sign than a
    letter, a digit or an underscore has no boundary on that side."""
    before = r"(?<![A-Za-z0-9_])" if re.match(r"\w", name) else ""
    after = r"(?![A-Za-z0-9_])" if re.search(r"\w$", name) else ""
    return re.search(before + re.escape(name) + after, text) is not None


def _named_pull_requests(text: str) -> list[tuple[int, int]]:
    """Position and value of every number that a label calls a pull request.

    "PR #12", "pr 12", "PR #1 and #2" and every number of "PRs 12, 13 and 14". A number without "#" goes on the
    list only after a plural label. After a comma it is a count when a word follows it: in "PR #13013, 2
    modules changed", "PRs #12 and #13, 2 of them large" and "PRs #12, #13, and 2 commits" the 2 is a count.
    After "and" or "or" alone it is a pull request, also before a verb: "PRs 12 and 99 changed billing".
    """
    found: list[tuple[int, int]] = []
    for label in _PR_LABEL.finditer(text):
        plural, position, separator = label.group(1).lower().endswith("s"), label.end(), ""
        while item := _LIST_ITEM.match(text, position):
            if position != label.end() and not item.group(1):
                # a word follows that does not go on with the list ("and #13")
                counted = re.match(r"\s+(?!(?:and|or)\s+#?\d)[A-Za-z]", text[item.end():]) is not None
                if not plural or (counted and separator.startswith(",")):
                    break
            found.append((item.start(2), int(item.group(2))))
            position = item.end()
            more = _LIST_SEP.match(text, position)
            if not more:
                break
            separator, position = more.group(1).lower(), more.end()
    return found


def check_references(texts: list[str], pack: Any) -> str | None:
    """Every pull request, issue, commit and back-ticked name in a model's text must be in its evidence pack, by type.

    "PR #12", "pr 12", "pull request #12" and every number of "PRs #12 and #13" must be a pull request of
    the pack. "#12" and "issue #12" may be a pull request or an issue of the pack. A hash, also one of
    digits only after the word "commit", must be a known commit. A back-ticked name must stand in the pack
    as a whole name. ``pack`` is a list of notes or their PackRefs.
    """
    refs = pack if isinstance(pack, PackRefs) else pack_refs(pack)
    for text in texts:
        named: set[int] = set()  # positions of the numbers that a label calls pull requests
        for position, number in _named_pull_requests(text):
            named.add(position)
            if number not in refs.prs:
                return f"cites pull request #{number}, which is not a pull request of the evidence pack"
        for match in _PR.finditer(text):
            if match.start(1) not in named and int(match.group(1)) not in refs.prs | refs.issues:
                return f"cites #{match.group(1)}, which is no pull request or issue of the evidence pack"
        for sha in [*_SHA.findall(text), *_SHA_NAMED.findall(text)]:
            if not _known_commit(sha.lower(), refs.commits):
                return f"cites commit {sha}, which is not in the evidence pack"
        for name in _TICK.findall(text):
            if len(name) >= 2 and not _has_name(name, refs.names):
                return f"names `{name}`, which is not in the evidence pack"
    return None


_ADDRESS = re.compile(r"(?:^|/)github\.com/([\w.-]+/[\w.-]+)/blob/([\w.-]+)/(.+)$")


def _same_file(known: str, cited: str, refs: PackRefs) -> bool:
    """True when a cited path names the known file of the pack.

    A short form names the end of the path ("Scheduler.java" for "src/sched/Scheduler.java"). A whole
    address names all of it: the repository must be the one of the pack, the revision a commit of the
    pack, and the path the full path of the file. "legacy/src/sched/Scheduler.java" is another file."""
    address = _ADDRESS.search(cited)
    if address:
        repository, revision, path = address.groups()
        return (known == path and f"github.com/{repository.lower()}/" in refs.names.lower()
                and _known_commit(revision.lower(), refs.commits))
    return known == cited or known.endswith("/" + cited)


def check_code_mentions(texts: list[str], pack: Any, names: bool = True) -> str | None:
    """Code citations in plain prose, also without back-ticks, must come from the pack.

    A file with a line ("src/a.py:99", "src/a.py#L99") needs a place of the pack that covers the line, and a
    range ("src/a.py:10-90") one place that covers all of it. A file path and a
    file name with a code ending ("Ghost.java") must occur in the pack. With ``names`` a name that only code has (a capital inside the word, an underscore,
    "name()") must occur in the pack too.
    """
    refs = pack if isinstance(pack, PackRefs) else pack_refs(pack)
    for text in texts:
        for path, line, last in [*_FILE_LINE.findall(text), *_FILE_ANCHOR.findall(text)]:
            first, final = int(line), int(last or line)
            # one place of the pack must show the whole range, from the first to the last cited line. A range
            # that runs backwards names no lines.
            covered = first <= final and any(
                start <= first and final <= end for known, places in refs.spans.items()
                if _same_file(known, path, refs) for start, end in places)
            if not covered:
                cited = f"{path}:{line}" + (f"-{last}" if last else "")
                return f"cites {cited}, and no note of the evidence pack shows " + ("these lines" if last else "that line")
        for path in [*_PATH.findall(text), *_FILE_NAME.findall(text)]:
            if not _has_name(path, refs.names):
                return f"names the file {path}, which is not in the evidence pack"
        for name in _CODE_NAME.findall(text) if names else ():
            if not _has_name(name.removesuffix("()"), refs.names):
                return f"names {name}, which is not in the evidence pack"
    return None


def check_model_text(texts: list[str], haystack: str) -> str | None:
    """Every PR number, commit and back-ticked name in a model's text must occur in the flattened text of a pack.

    The write gate checks by type with ``check_references``. This function is the older, weaker check on
    flattened text and stays for callers that have only a text."""
    for text in texts:
        for number in _PR.findall(text):
            if not re.search(rf"(?:#|numbers?:|pr:){number}(?!\d)", haystack):
                return f"cites pull request #{number}, which is not in the evidence pack"
        for sha in _SHA.findall(text):
            if sha not in haystack:
                return f"cites commit {sha}, which is not in the evidence pack"
        for name in _TICK.findall(text):
            if len(name) >= 2 and name not in haystack:
                return f"names `{name}`, which is not in the evidence pack"
    return None


def _tree_texts(value: Any) -> list[str]:
    """Every string under the key "text" or "title" in a tree of blocks. The query of a block is no visible
    text: a filter such as where.text = "What changed in PR #42?" selects notes and states nothing."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, inner in value.items():
            if key == "query":
                continue
            if key in ("text", "title") and isinstance(inner, str):
                found.append(inner)
            else:
                found.extend(_tree_texts(inner))
    elif isinstance(value, list):
        for inner in value:
            found.extend(_tree_texts(inner))
    return found


@dataclass
class GateResult:
    accepted: list[Note] = field(default_factory=list)
    rejected: list[Rejection] = field(default_factory=list)
    relations: int = 0


class WriteGate:
    def __init__(self, board: Board):
        self.board = board

    def submit(
        self,
        *,
        run_id: str,
        thinker_id: str,
        thinker_type: str,
        thinker_level: int,
        frame_key: str,
        recorded_at: str,
        notes: list[Note],
        relations: list[Relation],
        packs: dict[str, list[str]] | None = None,
    ) -> GateResult:
        result = GateResult()
        packs = packs or {}
        batch: dict[str, Note] = {}
        for note in notes:
            note.frame = frame_key
            reason = self.check_note(note, thinker_type, thinker_level)
            if reason is None:
                reason = self._check_references(note, batch)
            if reason is None and thinker_type in MODEL_TYPES:
                reason = self._check_model_note(note, packs.get(note.id), batch)
            if reason:
                result.rejected.append(Rejection("note", reason, note.kind, note.summary[:200]))
                continue
            note.run_id, note.thinker, note.frame, note.recorded_at = run_id, thinker_id, frame_key, recorded_at
            batch[note.id] = note

        good_relations: list[Relation] = []
        for rel in relations:
            reason = self._check_relation(rel, batch)
            if reason is None and thinker_type in MODEL_TYPES and rel.type == "evidence":
                pack = packs.get(rel.src)
                if pack is None:
                    reason = "a model states evidence without an evidence pack"
                elif rel.dst not in pack:
                    reason = "evidence points to a note outside the evidence pack"
            if reason:
                result.rejected.append(Rejection("relation", reason, rel.type, f"{rel.src} -> {rel.dst}"))
                continue
            good_relations.append(rel)

        # From E1 on a note must say what it was derived from. A source that was refused in this
        # batch does not count, so repeat until nothing changes.
        while True:
            good_relations = [
                rel
                for rel in good_relations
                if (rel.src in batch or self.board.has(rel.src)) and (rel.dst in batch or self.board.has(rel.dst))
            ]
            derived = {rel.src for rel in good_relations if rel.type == "derived_from"}
            orphans = {i: "no derived_from relation" for i in batch if batch[i].level >= 1 and i not in derived}
            for note_id, note in batch.items():  # the note this one is about may have been refused in this batch
                if note_id not in orphans:
                    reason = self._check_references(note, batch)
                    if reason:
                        orphans[note_id] = reason
            if not orphans:
                break
            for note_id, reason in orphans.items():
                note = batch.pop(note_id)
                result.rejected.append(Rejection("note", reason, note.kind, note.summary[:200]))

        for note in batch.values():
            if note.attachment is not None:
                self.board.put_attachment(note.attachment_hash, note.attachment)
                note.attachment = None
            self.board.insert_note(note)
            result.accepted.append(note)
        for rel in good_relations:
            self.board.insert_relation(rel, run_id)
        result.relations = len(good_relations)
        self.board.commit()
        return result

    def check_note(self, note: Note, thinker_type: str, thinker_level: int) -> str | None:
        spec = kinds.get(note.kind)
        if spec is None:
            return f"unknown kind {note.kind}"
        level = note.level if note.level >= 0 else (thinker_level if thinker_level in spec.levels else spec.levels[0])
        if level not in spec.levels:
            return f"level E{level} is not allowed for kind {note.kind}"
        note.level, note.time_model, note.schema_version = level, spec.time_model, spec.version
        if not note.summary or not note.summary.strip():
            return "summary is empty"
        note.summary = " ".join(note.summary.split())
        if not note.subject or any(set(s) != {"type", "ref"} or not s["type"] or not s["ref"] for s in note.subject):
            return "subject must be a non-empty list of {type, ref}"
        if note.status not in STATUSES:
            return f"unknown status {note.status}"
        if not note.valid_from:
            return "valid_from is missing"
        if note.locator is not None and level != 0:
            return "only E0 notes may carry a locator"
        if spec.needs_locator and not note.locator:
            return f"kind {note.kind} needs a locator"
        if note.kind in ("finding.candidate",) and not note.finding_key:
            return "a finding needs a finding_key"
        try:
            validated = spec.payload.model_validate(note.payload)
        except ValidationError as err:
            first = err.errors()[0]
            return f"payload does not match the schema: {'.'.join(str(p) for p in first['loc'])}: {first['msg']}"
        note.payload = validated.model_dump(mode="json")
        note.compute_id()
        return None

    def _check_references(self, note: Note, batch: dict[str, Note]) -> str | None:
        """The note a finding rank, a judgment or a verdict is about must be on the board."""
        spec = kinds.get(note.kind)
        for name in spec.reference_fields:
            target = note.payload.get(name)
            if not target or (target not in batch and not self.board.has(target)):
                return f"{name} {target!r} is not a note on the board"
        return None

    def _check_model_note(self, note: Note, pack: list[str] | None, batch: dict[str, Note]) -> str | None:
        spec = kinds.get(note.kind)
        texts = [str(note.payload.get(f, "")) for f in spec.text_fields]
        for name in spec.text_trees:  # the visible text of a view: every text and title of its blocks
            texts.extend(_tree_texts(note.payload.get(name)))
        cited: list[tuple[str, str | None]] = []  # note id, quote
        for name in spec.citation_fields:
            value = note.payload.get(name)
            for item in value if isinstance(value, list) else [value] if value else []:
                if isinstance(item, dict):
                    cited.append((str(item.get("note")), item.get("quote")))
                else:
                    cited.append((str(item), None))
        if not texts and not cited:
            return None
        if pack is None:
            return "model output without an evidence pack"
        pack_notes = {n.id: n for n in self.board.get_many(pack)}
        pack_notes.update({i: batch[i] for i in pack if i in batch})
        for note_id, quote in cited:
            target = pack_notes.get(note_id)
            if target is None:
                return f"cited note {note_id} is not in the evidence pack"
            if quote and quote not in note_text(target):
                return f"quote is not in note {target.id} word for word"
        refs = pack_refs(pack_notes.values())
        # a file with a line and a file path must come from the pack in every model text, a code name
        # without back-ticks in the kinds that have no code of their own
        return check_references(texts, refs) or check_code_mentions(texts, refs, names=note.kind in CODE_NAME_KINDS)

    def _check_relation(self, rel: Relation, batch: dict[str, Note]) -> str | None:
        if rel.type not in RELATION_TYPES:
            return f"unknown relation type {rel.type}"
        for end in (rel.src, rel.dst):
            if end not in batch and not self.board.has(end):
                return f"note {end} is not on the board"
        return None
