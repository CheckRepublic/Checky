"""The write gate. Nothing reaches the board without passing it.

It checks the schema of every note, the targets of every relation and, for output of a
model, every piece of evidence. A refused note is recorded in the run, not written.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote

from pydantic import ValidationError

from checky import kinds
from checky.board.model import RELATION_TYPES, STATUSES, Note, Rejection, Relation
from checky.board.store import Board

MODEL_TYPES = ("llm", "decision_model")
_PR = re.compile(r"(?<![\w/&])#(\d{1,6})\b")
# A label says that the numbers after it are pull requests, in any spelling, also for a list: "PRs #12, #13 and #14"
# A colon and the marks of Markdown emphasis may stand behind the label: "Merged PRs: #12", "**PRs:** #12"
_PR_LABEL = re.compile(r"(?<![A-Za-z0-9])(PRs?|pull\s+requests?)[\s:*_`]*(?=#?\d)", re.IGNORECASE)
_LABEL_NAME = re.compile(r"PRs?|pull\s+requests?", re.IGNORECASE)  # a label in back-ticks is no name of code
# The marks of emphasis may stand around a number: "**#12** and **#14**"
_LIST_ITEM = re.compile(r"[\s*_`]*(#?)(\d{1,6})(?![0-9A-Za-z])[*_`]*")
# A short note in brackets may stand behind an item: "PRs #12 (implementation) and #14 (tests)"
_LIST_SEP = re.compile(r"\s*(?:\([^()\n]{0,80}\)\s*)?(,\s*and|,\s*or|,|and|or|&|/)\s*(?=[*_`]*#?\d)", re.IGNORECASE)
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
    # HTTPClient, IOException: an acronym, then words that end in a part of a class name. Not APIs, OAuth, JUnit,
    # RESTful or product names such as CAMPUSOnline (docs/adr/0245)
    r"|\b[A-Z]{2,}(?:[A-Z][a-z0-9]+)*?(?:Client|Parser|Exception|Error|Service|Factory|Context|Utils?|Repository"
    r"|Manager|Handler|Controller|Config|Configuration|Request|Response|Object|Builder|Mapper|View|Listener"
    r"|Connection|Stream|Reader|Writer|Helper|Provider|Adapter|Resource|Entity|Component|Module|Test|Dto|Event"
    r"|Filter|Interceptor|Converter|Serializer|Deserializer|Validator|Template|Session|Socket|Channel|Server)\b"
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


@dataclass(frozen=True)
class Place:
    """Lines of a file that one evidence note shows, or the file as a whole when the note names no lines
    (``start`` and ``end`` are then 0, and the place vouches for no line). ``commit`` and ``repository``
    ("owner/name", lower case) are set when the note states them, in its locator or next to the path. A whole
    link address needs both."""

    path: str
    start: int
    end: int
    commit: str = ""
    repository: str = ""


@dataclass
class PackRefs:
    """What an evidence pack can vouch for, by type (docs/adr/0180).

    ``prs``: numbers of github.pull_request notes, ``pr_number`` of changes and commits, subjects of type pr.
    ``issues``: numbers of github.issue notes, ``issue_numbers`` of changes, subjects of type issue.
    ``commits``: shas of git.commit notes, the commits of changes, locators, subjects of type commit and the
    commit fields of payloads (COMMIT_FIELDS). ``names``: the text of the notes without the free text of
    pull requests, issues, commits and changes (FREE_TEXT_FIELDS). ``places``: every place a locator or a
    payload names, with the commit and the repository of that same place.

    For a decision draft the text of pull requests, issues and changes vouches for names too
    (``change_text_names``, docs/adr/0231): the draft is written from what people said about a change, and a
    name that stands there word for word is not made up. The body of a commit still vouches for nothing.
    """

    prs: set[int] = field(default_factory=set)
    issues: set[int] = field(default_factory=set)
    commits: set[str] = field(default_factory=set)
    names: str = ""
    places: list[Place] = field(default_factory=list)


def _ints(value: Any) -> list[int]:
    values = value if isinstance(value, list) else [value]
    return [int(v) for v in values if isinstance(v, int) and not isinstance(v, bool)]


# Kinds whose free text may vouch for a name in a decision draft
CHANGE_TEXT_KINDS = ("github.pull_request", "github.issue", "change")


def pack_refs(notes: Any, change_text_names: bool = False) -> PackRefs:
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
        whole = change_text_names and note.kind in CHANGE_TEXT_KINDS
        names.append(note_text(note, () if whole else FREE_TEXT_FIELDS.get(note.kind, ())))
        # the commit and the repository of the note itself hold for its places, unless a place states its own
        locator = note.locator or {}
        commit = _text(locator.get("commit")) or _text(p.get("commit"))
        repository = _repository(locator.get("url")) or _repository(p.get("url"))
        # a locator without lines shows a file as a whole. A path inside a payload does not: the file list of a
        # commit names also the files the commit deleted
        _collect_places(locator, commit, repository, refs.places, whole=True)
        _collect_places(p, commit, repository, refs.places)
    refs.commits = {c.lower() for c in refs.commits if len(c) >= 7}
    refs.names = "\n".join(names)
    return refs


def _text(value: Any) -> str:
    return value.lower() if isinstance(value, str) else ""


def _repository(url: Any) -> str:
    """ "owner/name" of a GitHub address, in lower case, or "" """
    found = _REPOSITORY.search(url) if isinstance(url, str) else None
    return found.group(1).lower() if found else ""


def _collect_places(value: Any, commit: str, repository: str, places: list[Place], whole: bool = False) -> None:
    """Every {path, start[, end]} or {path, line} inside a locator or a payload. With ``whole`` also a
    {path} without lines: the locator of a file as a whole, such as an API description."""
    if isinstance(value, dict):
        path, start = value.get("path"), value.get("start", value.get("line"))
        lines = isinstance(start, int) and not isinstance(start, bool)
        if isinstance(path, str) and path and (lines or whole):
            end = value.get("end") if lines and isinstance(value.get("end"), int) else start
            place = Place(path, start if lines else 0, end if lines else 0, _text(value.get("commit")) or commit,
                          _repository(value.get("url")) or repository)
            if place not in places:
                places.append(place)
        for v in value.values():
            _collect_places(v, commit, repository, places, whole)
    elif isinstance(value, list):
        for v in value:
            _collect_places(v, commit, repository, places, whole)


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
    list only after a plural label. It is a count, and ends the list, when the word after it is one of the
    listed words for what is counted: in "PR #13013, 2 modules changed", "PRs #12 and #13, 2 of them large",
    "PRs #12, #13, and 2 commits" and "PRs #12 and #13 and 2 commits" the 2 is a count. Before any other word
    it is a pull request: "PRs 12 and 99 changed billing", "PRs 12 and 99 address the same regression".
    """
    found: list[tuple[int, int]] = []
    for label in _PR_LABEL.finditer(text):
        plural, position = label.group(1).lower().endswith("s"), label.end()
        if plural and _status_count(text, label):
            continue  # "Merged PRs: 37." states how many, it names no pull request
        while item := _LIST_ITEM.match(text, position):
            if position != label.end() and not item.group(1) and (
                    not plural or _counts(int(item.group(2)), text[item.end():])):
                break
            found.append((item.start(2), int(item.group(2))))
            position = item.end()
            more = _LIST_SEP.match(text, position)
            if not more:
                break
            position = more.end()
    return found


# A state of pull requests that a heading counts: "Merged PRs: 37", "Open pull requests: 5"
_STATUS = frozenset(("merged", "open", "opened", "closed", "new", "total"))


def _status_count(text: str, label: re.Match[str]) -> bool:
    """True for a count behind a heading of a state of pull requests: a state word, a plural label, a colon, one
    bare number that ends the sentence or the line ("Merged PRs: 37.", "**Open pull requests:** 5"). Anything
    else after the number keeps it a pull request: "Merged PRs: 14 was the cache fix" and "Merged PRs: 12, 14
    and 15" are checked. "Merged PRs: 2, 1 of them automated" is a count too (docs/adr/0245)."""
    state = re.search(r"([A-Za-z]+)[ *_`]*$", text[max(0, label.start() - 40):label.start()])  # right before the label
    if not state or state.group(1).lower() not in _STATUS or ":" not in text[label.end(1):label.end()]:
        return False
    item = _LIST_ITEM.match(text, label.end())
    if not item or item.group(1):
        return False
    rest = text[item.end():]
    more = re.match(r",\s*(?:and\s+)?[*_`]*\d{1,6}\s+of\s+(?:them|these|those|which)\b", rest, re.IGNORECASE)
    if more:
        return True  # "Merged PRs: 2, 1 of them automated"
    if _LIST_SEP.match(rest) or re.match(r"\s*\n\s*[*_`]*#\d", rest):
        return False  # the list goes on, also on the next line: "Merged PRs: 13013\nand 14"
    return re.match(r"[*_`]*\s*(?:\.\s*(?:\n|$)|\.?\s*\n|\.?$)", rest) is not None  # the end of a line


# What a text counts next to pull requests. Only these words make a bare number a count: any other word may be
# a verb ("PRs 12 and 99 address the same regression"), and then the number is a pull request and is checked.
_COUNTED = frozenset((
    "others", "commits", "files", "modules", "changes", "lines", "tests", "issues",
    "classes", "packages", "edges", "findings", "imports", "reviews", "comments", "regressions", "bugs", "functions",
    "methods", "endpoints", "cycles", "authors", "days", "weeks", "months", "years", "times",
    # nouns only: none of them is the form of a verb after a plural ("PRs 12 and 14 address ...") (docs/adr/0245)
    "services", "components", "dependencies", "references", "contributors", "developers", "violations",
    "hotspots", "decisions", "snapshots", "rules", "releases", "versions", "branches", "quarters", "hours",
    "minutes", "seconds", "teams", "owners", "repositories", "repos", "folders", "directories", "interfaces",
    "layers", "adrs", "failures", "errors", "warnings", "revisions", "migrations", "tables", "entities",
    "controllers", "resources", "pages", "routes", "events", "messages", "topics", "partitions", "nodes"))
# The same in the singular. It reads as a count only behind the number 1: "change" and "test" are verbs too.
_ONE_OF = frozenset(("commit", "file", "module", "change", "line", "test", "issue", "class", "package", "edge",
                     "finding", "import", "review", "comment", "regression", "bug", "function", "method", "endpoint",
                     "cycle", "author", "day", "week", "month", "year", "time"))


# Words that may stand between the count and what is counted: "2 more commits", "3 other files"
_BETWEEN = frozenset(("more", "other", "further", "additional", "new", "small", "large", "later", "earlier"))


def _counts(number: int, rest: str) -> bool:
    """True when the text after a bare number says that the number is a count: one of the listed words for
    what is counted ("2 commits"), its singular behind the number 1 ("1 file"), or "of them", "of these",
    "of those", "of which". One word may stand between ("2 more commits"). Alone it says nothing: "PRs 12 and
    99 further reduce latency"."""
    words = [w.lower() for w in re.findall(r"[A-Za-z]+", re.match(r"(?:\s+[A-Za-z]+){0,3}", rest).group(0))]
    if words and words[0] in _BETWEEN:
        words = words[1:]  # "2 more commits", "2 more of those"
    if words[:2] in (["of", "them"], ["of", "these"], ["of", "those"], ["of", "which"]):
        return True  # "2 of them". "PRs 12 and 14 of the series" names two pull requests
    # more pull requests are counted only behind a word that says so: "3 other PRs", "2 more pull requests".
    # "PRs 12 and 14 pull requests from the queue" names two pull requests
    marked = bool(rest) and re.match(r"\s+(?:other|more|further|additional)\s", rest, re.IGNORECASE) is not None
    if marked and (words[:1] == ["prs"] or words[:2] == ["pull", "requests"]):
        return True
    return bool(words) and (words[0] in _COUNTED or (number == 1 and words[0] in _ONE_OF))


def _whole_address(ticked: str) -> bool:
    """True when the text between two back-ticks is one whole GitHub address and nothing else."""
    address = _BLOB.search(ticked)
    return bool(address) and re.fullmatch(r"(?:https?://)?(?:www\.)?" + re.escape(address.group(0)),
                                          ticked.strip()) is not None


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
        for ticked in _TICK.finditer(text):
            name = ticked.group(1)
            if _whole_address(name):
                # a whole address in back-ticks is checked as an address, exactly as written, not as a name
                problem = _address_problem(name.strip(), refs, exact=True)
                if problem:
                    return problem
                continue
            # a label in back-ticks that introduces a number is no name of code: "`PRs`: #12 and #13"
            label = _LABEL_NAME.fullmatch(name.strip()) and re.match(r"[\s:*_`]*#?\d", text[ticked.end():])
            if len(name) >= 2 and not label and not _has_name(name, refs.names):
                return f"names `{name}`, which is not in the evidence pack"
    return None


_REPOSITORY = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/")
# A whole address of a file on GitHub, with or without lines: ".../blob/<revision>/<path>#L10-L12"
# The path may hold any sign but a blank, "?" and "#", also in the escaped form of an address ("%5Brepo%5D" for
# "[repo]"). A query may stand between the path and the lines: ".../Scheduler.java?plain=1#L90".
_BLOB = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/blob/([\w.-]+)/([^\s?#]+)(?:\?[^\s#]*)?"
                   r"(?:#L(\d+)(?:\s*[-–—]\s*L?(\d+))?)?")


def _same_file(known: str, cited: str) -> bool:
    """True when a cited path names the known file of the pack. A short form names the end of the path:
    "Scheduler.java" for "src/sched/Scheduler.java". "legacy/src/sched/Scheduler.java" is another file."""
    return known == cited or known.endswith("/" + cited)


def _cited_path(path: str) -> str:
    """The path of an address as the repository spells it: without the signs that end a sentence or close a
    Markdown link behind it, and with escapes such as "%5B" read as the sign they stand for."""
    path = path.rstrip(".,;:!\"'>")
    for opening, closing in (("(", ")"), ("[", "]")):
        while path.endswith(closing) and path.count(opening) < path.count(closing):
            path = path[:-1].rstrip(".,;:!\"'>")
    return unquote(path)


_MARKS = "`*_~"  # the marks of Markdown code and emphasis


def _opening_marks(text: str, start: int) -> str:
    """The marks of code or emphasis directly before an address that starts at ``start`` ("`", "**", "_"), when
    they open it: a blank, a bracket or the start of the text stands before them. Marks inside another address
    ("https://docs.example/*github.com/...") open nothing."""
    for scheme in ("https://www.", "http://www.", "https://", "http://", "www."):
        if text[:start].endswith(scheme):
            start -= len(scheme)
            break
    begin = start
    while begin > 0 and text[begin - 1] in _MARKS:
        begin -= 1
    if begin == start or (begin > 0 and not (text[begin - 1].isspace() or text[begin - 1] in "([<>\"'")):
        return ""
    return text[begin:start]


def _address_problem(text: str, refs: PackRefs, exact: bool = False) -> str | None:
    """A whole address states a repository, a revision, a path and maybe lines. One place of the pack must
    show all of them together: the lines of another commit, or the file of another repository, do not count.

    The marks that open an address ("`", "**") close it again: only those are cut from the end of its path,
    so a path that really ends in such a sign keeps it. With ``exact`` (an address alone in back-ticks) no sign
    is cut, because no sentence ends inside back-ticks. The revision must be a commit hash (docs/adr/0245)."""
    for match in _BLOB.finditer(text):
        repository, revision, path, line, last = match.groups()
        closing = _opening_marks(text, match.start())[::-1]
        if closing and not line and path.rstrip(".,;:!?\"'>)").endswith(closing):
            path = path.rstrip(".,;:!?\"'>)")[:-len(closing)]  # "See `.../Scheduler.java`."
        path, revision = (unquote(path) if exact else _cited_path(path)), revision.lower()
        first, final = (int(line), int(last or line)) if line else (None, None)

        def shows(place: Place, revision=revision, path=path, repository=repository, first=first, final=final) -> bool:
            if place.path != path or place.repository != repository.lower() or not place.commit:
                return False
            if not re.fullmatch(r"[0-9a-f]{7,40}", revision):
                return False  # "1a2b3c4-preview" is a branch, not the commit 1a2b3c4
            if not (place.commit.startswith(revision) or revision.startswith(place.commit)):
                return False
            # a cited line is 1 or more: a place without lines (0 to 0) shows no line, also not "line 0"
            return first is None or (1 <= first <= final and place.start <= first and final <= place.end)

        if not any(shows(place) for place in refs.places):
            what = "that file at that commit" if first is None else ("these lines" if last else "that line")
            cited = f"{path}#L{line}" + (f"-L{last}" if last else "") if line else path
            return (f"cites github.com/{repository}/blob/{revision[:12]}/{cited}, and no note of the evidence pack "
                    f"shows {what}")
    return None


def check_code_mentions(texts: list[str], pack: Any, names: bool = True) -> str | None:
    """Code citations in plain prose, also without back-ticks, must come from the pack.

    A file with a line ("src/a.py:99", "src/a.py#L99") needs a place of the pack that covers the line, and a
    range ("src/a.py:10-90") one place that covers all of it. A file path and a
    file name with a code ending ("Ghost.java") must occur in the pack. With ``names`` a name that only code has (a capital inside the word, an underscore,
    "name()") must occur in the pack too.
    """
    refs = pack if isinstance(pack, PackRefs) else pack_refs(pack)
    for text in texts:
        # an address alone in back-ticks is read exactly as written, then taken out of the text
        for ticked in [t for t in _TICK.finditer(text) if _whole_address(t.group(1))]:
            problem = _address_problem(ticked.group(1).strip(), refs, exact=True)
            if problem:
                return problem
        text = _TICK.sub(lambda t: " " if _whole_address(t.group(1)) else t.group(0), text)
        problem = _address_problem(text, refs)
        if problem:
            return problem
        text = _BLOB.sub(" ", text)  # a whole address is checked as one, its parts are not read again
        for path, line, last in [*_FILE_LINE.findall(text), *_FILE_ANCHOR.findall(text)]:
            first, final = int(line), int(last or line)
            # one place of the pack must show the whole range, from the first to the last cited line. A range
            # that runs backwards names no lines.
            covered = 1 <= first <= final and any(
                place.start <= first and final <= place.end for place in refs.places if _same_file(place.path, path))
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

        for note in batch.values():  # the files first: the write transaction below then holds the board briefly
            if note.attachment is not None:
                self.board.put_attachment(note.attachment_hash, note.attachment)
                note.attachment = None
        for note in batch.values():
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
        refs = pack_refs(pack_notes.values(), change_text_names=note.kind == "adr")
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
