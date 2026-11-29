"""detector.disabled: tests that are switched off at a snapshot, per module, and since when.

What counts as switched off, read from the test files of the snapshot with tree-sitter:

- Java: ``@Disabled`` or ``@Ignore`` on a test method counts as one test. A test method carries ``@Test``,
  another annotation whose name ends in ``Test`` (``@ParameterizedTest``, ``@RepeatedTest``), ``@TestFactory``
  or ``@TestTemplate``. A method with the marker and without such an annotation counts too when nothing in
  the file calls it: its ``@Test`` gave way to the marker. One that the file calls is a helper and does not
  count, and neither does a method that sets up or cleans up (``@BeforeEach``, ``@AfterAll`` and their kin).
  On a class the marker counts the test methods inside that carry no marker of their own. A class without a
  test method in the file (it inherits its tests) counts as one.
- Java, switched off by design and not counted: a method with ``@Override`` (it takes an inherited test out
  for one subclass), a test without a statement in its body (there is nothing to enable), and a class that
  another test file extends (the marker keeps the base class from running by itself, and the subclasses
  inherit its tests and run them).
- TypeScript: ``it.skip``, ``test.skip``, ``xit`` and ``xtest`` with a title and a body count as one test, also
  in the form ``it.skip.each(table)(title, body)``. ``describe.skip``, ``xdescribe`` and the Playwright group
  ``test.describe.skip`` count the tests inside that carry no marker of their own, and one when no test is
  found inside.

Not counted, because the test still runs under a condition or was never switched off: ``assumeTrue`` and
other assumptions, ``@EnabledIf...``, ``@DisabledIf...``, ``@DisabledOnOs`` and the other conditional
annotations, ``@Tag``, a quarantine such as ``@Flaky``, ``it.skipIf``, the Playwright forms
``test.skip(condition, reason)`` and ``test.skip()`` inside a test, ``test.fixme``, ``it.todo``, and a marker
inside a comment.

Not seen: JavaScript files (parse.treesitter has no grammar for them, TypeScript only), a skipped test whose
title is no string (``it.skip(name, body)``) and ``it.concurrent.skip``. "The file calls it" means the name
stands before a bracket a second time, so a second method of that name, or the name in a comment, turns a
test without ``@Test`` into a helper.

Since when: ``git blame`` on the marker line at the snapshot commit names the commit that last changed the
line. When the test of that name carries a marker in the version before that commit too, the commit only
rewrote the marker (``@Ignore`` became ``@Disabled``, the line moved, the file was formatted), and the search
goes on from that version. The finding states the author date (the day in UTC) and the hash of the first
commit before which the test was not switched off. Git follows renames of the file. A test is found again by
its name and the nested classes around it, so a commit that renames the test and rewrites its marker, or
moves the marker between the class and its methods, ends the search with a date that is too young.

The date is a lower bound ("at least since") in three cases. The history of the clone is cut at that commit.
The commit changed more than ``cochange_max_files`` files and has no earlier version of the file, which is
how a file looks that such a commit moved. Or the marker line did not belong to this test in the commit Git
names: it stood on another test, and a later commit left it to this one without touching it. Then the date
is that of the newest commit that is known to find the test switched off.

The text next to the marker is the text in the annotation. Without one it is what the line and block
comments say that stand right above the test or between its annotations and its name (in TypeScript: right
above the call). Without these it is the paragraphs of a Javadoc block right above that speak of the switch
(a word that starts with disabl, ignor, skip or enabl): the other paragraphs say what the test does. The
lines shown as code start at a comment above the marker. Whether a text is a reason is for the reader:
"TODO: enable or remove the test" is a text too, and so is a headline comment that happens to stand there.

One finding per module, with the key ``disabled_tests:<module>``, so one more disabled test changes the
finding and not its key. The module is the first subject, so rank.score reads reach and activity from the
module tables of the module the tests belong to. Test files outside every module share one finding about
these files, which has no reach and no activity. See docs/adr/0321.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from functools import cache
from typing import Any

import tree_sitter_java
import tree_sitter_typescript
from tree_sitter import Language, Parser, Query, QueryCursor

from checky.gitrepo import GitRepo, iso_utc
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers._findings import Draft, location, short, write
from checky.thinkers._stats import count
from checky.thinkers.parse_treesitter import grammar_of

JAVA_QUERY = "[(marker_annotation) (annotation)] @annotation"
TYPESCRIPT_QUERY = "(call_expression function: [(identifier) (member_expression)] @callee)"

JAVA_OFF = ("Disabled", "Ignore")
TS_TEST = ("it", "test", "fit", "it.only", "test.only")
TS_OFF = ("it.skip", "test.skip", "xit", "xtest")
TS_GROUP_OFF = ("describe.skip", "xdescribe", "test.describe.skip")
# A file without one of these words has no marker and is not parsed.
WORDS = re.compile(rb"@(?:\w+\.)*(?:Disabled|Ignore)\b|\.skip\b|\bxit\b|\bxtest\b|\bxdescribe\b")
PLACES = 10  # markers shown as code per finding, the oldest first
LISTED = 200  # markers listed in the details of a finding, the oldest first; the measures count all of them

_SWITCH = re.compile(r"(?i)\b(?:disabl|ignor|skip|enabl)")
_EXTENDS = re.compile(rb"\bextends\s+(?:\w+\.)*(\w+)")
_ENGINES: dict[str, tuple[Parser, QueryCursor]] = {}


def _engine(grammar: str) -> tuple[Parser, QueryCursor]:
    if grammar not in _ENGINES:
        if grammar == "java":
            language, source = Language(tree_sitter_java.language()), JAVA_QUERY
        elif grammar == "tsx":
            language, source = Language(tree_sitter_typescript.language_tsx()), TYPESCRIPT_QUERY
        else:
            language, source = Language(tree_sitter_typescript.language_typescript()), TYPESCRIPT_QUERY
        _ENGINES[grammar] = (Parser(language), QueryCursor(Query(language, source)))
    return _ENGINES[grammar]


def switched_off(grammar: str, data: bytes) -> list[dict[str, Any]]:
    """The markers of one test file that switch tests off, by line. Pure: the same bytes give the same result.

    Each marker has ``line`` (where the marker stands), ``start`` and ``end`` (the lines to show: from the
    marker or a comment above it to the line that names the test or the class), ``marker``, ``name`` (a test in
    a nested class carries the names of the classes below the outermost one), ``group`` (it stands on a class
    or a describe block), ``tests`` (how many tests it switches off) and ``text`` (what stands next to the
    marker, "" when nothing does).
    """
    # the markers are those of Java and of TypeScript: a Go or PHP file has other ways to skip a test
    if grammar not in ("java", "typescript", "tsx") or not WORDS.search(data):
        return []
    parser, cursor = _engine(grammar)
    captures = cursor.captures(parser.parse(data).root_node)
    markers, tests = (_java if grammar == "java" else _typescript)(captures, data.decode("utf-8", "replace"))
    # A test belongs to the innermost marker around it. A group whose tests all carry a marker of their own
    # switches off nothing more and is left out. A group with no test inside at all counts as one.
    groups = sorted((m for m in markers if m["group"]), key=lambda m: m["span"][0])
    own = {m["span"][0] for m in markers if not m["group"]}
    for start, end in tests:
        around = [m for m in groups if m["span"][0] <= start and end <= m["span"][1]]
        for marker in around:
            marker["inside"] += 1
        if around:
            around[-1]["tests"] += start not in own
    out = []
    for marker in sorted(markers, key=lambda m: m["span"][0]):
        if marker["group"] and not marker["inside"]:
            marker["tests"] = 1
        if marker["tests"]:
            out.append({key: marker[key] for key in ("line", "start", "end", "marker", "name", "group", "tests", "text")})
    return out


def _text(node: Any) -> str:
    return node.text.decode("utf-8", "replace")


def _rows(comment: Any) -> list[str]:
    """The lines of a comment without its signs."""
    text = _text(comment)
    if text.startswith("//"):
        return [text.lstrip("/").strip()]
    return [row.strip().lstrip("*").strip() for row in text[2:-2].split("\n")]


def _above(node: Any) -> list[Any]:
    """The comments that fill the lines right above ``node`` without a gap, the topmost first. A Javadoc block
    is not one of them: it says what the test does."""
    found: list[Any] = []
    while True:
        comment = node.prev_sibling
        if comment is None or "comment" not in comment.type or _text(comment).startswith("/**"):
            return found
        before = comment.prev_sibling
        behind_code = before is not None and before.end_point[0] == comment.start_point[0]
        if comment.end_point[0] != node.start_point[0] - 1 or behind_code:
            return found
        found.insert(0, comment)
        node = comment


def _said(comments: list[Any]) -> str:
    """What the comments say, on one line. A comment that starts with ``@`` is an annotation commented out."""
    said = (" ".join(" ".join(_rows(comment)).split()) for comment in comments)
    return " ".join(words for words in said if words and not words.startswith("@"))


def _javadoc(node: Any) -> str:
    """The paragraphs of the Javadoc block right above ``node`` that speak of the switch. The others say what
    the test does."""
    block = node.prev_sibling
    if block is None or block.end_point[0] != node.start_point[0] - 1 or not _text(block).startswith("/**"):
        return ""
    paragraphs = re.split(r"\n\n+|<p>", "\n".join(_rows(block)))
    return " ".join(" ".join(paragraph.split()) for paragraph in paragraphs if _SWITCH.search(paragraph))


def _classes(node: Any) -> list[str]:
    """The names of the classes around a declaration, the outermost first."""
    names: list[str] = []
    while (node := node.parent) is not None:
        if node.type == "class_declaration":
            names.insert(0, _text(node.child_by_field_name("name")))
    return names


def _descendants(node: Any, kind: str) -> list[Any]:
    found = [node] if node.type == kind else []
    for child in node.children:
        found += _descendants(child, kind)
    return found


def _java(captures: dict[str, list[Any]], source: str) -> tuple[list[dict[str, Any]], list[tuple[int, int]]]:
    markers, tests, left_out = [], [], set()
    for node in captures.get("annotation", []):
        name = _text(node.child_by_field_name("name")).rsplit(".", 1)[-1]
        declaration = node.parent.parent if node.parent.type == "modifiers" else None
        if declaration is None or declaration.type not in ("method_declaration", "class_declaration"):
            continue
        method = declaration.type == "method_declaration"
        span = (declaration.start_byte, declaration.end_byte)
        if name in JAVA_OFF:
            arguments = node.child_by_field_name("arguments")
            literals = _descendants(arguments, "string_literal") if arguments else []
            text = " ".join("".join(_text(part) for literal in literals for part in literal.named_children).split())
            title, body = declaration.child_by_field_name("name"), declaration.child_by_field_name("body")
            # Without a text in the annotation: the comments right above the declaration and those between
            # its annotations and its name.
            comments = [] if text else [*_above(declaration), *(
                child for child in (*node.parent.children, *declaration.children)
                if "comment" in child.type and child.start_byte < title.start_byte)]
            row = node.start_point[0]
            markers.append({
                "line": row + 1, "start": min([row, *(c.start_point[0] for c in comments)]) + 1,
                "end": title.start_point[0] + 1, "marker": f"@{name}",
                "name": ".".join([*_classes(declaration)[1:], _text(title)]), "group": not method,
                "tests": int(method), "inside": 0, "text": text or _said(comments) or _javadoc(declaration),
                "empty": body is None or all("comment" in child.type for child in body.named_children),
                "called": len(re.findall(rf"\b{re.escape(_text(title))}\s*\(", source)) > 1, "span": span})
        elif method and (name == "Override" or name.startswith(("Before", "After"))):
            # An override takes an inherited test out for one subclass: switched off by design. A method
            # that sets up or cleans up is no test.
            left_out.add(span)
        elif method and (name.endswith("Test") or name in ("TestFactory", "TestTemplate")):
            tests.append(span)

    def counts(marker: dict[str, Any]) -> bool:
        if marker["group"]:
            return True
        # No test annotation: a helper when the file calls the method, and then the marker switches nothing
        # off. Otherwise a test whose @Test gave way to the marker.
        if marker["span"] not in tests and marker["called"]:
            return False
        # A test without a statement has nothing to enable.
        return marker["span"] not in left_out and not marker["empty"]

    return [m for m in markers if counts(m)], tests


def _typescript(captures: dict[str, list[Any]],
                _source: str) -> tuple[list[dict[str, Any]], list[tuple[int, int]]]:
    markers, tests = [], []
    for node in captures.get("callee", []):
        if node.end_byte - node.start_byte > 24:  # longer than any of the names
            continue
        name, call = "".join(_text(node).split()), node.parent
        if name.endswith(".each"):  # it.each(table)(title, body): the test is the outer call
            name, inner, call = name[:-5], call, call.parent
            if call.type != "call_expression" or call.child_by_field_name("function") != inner:
                continue
        arguments = call.child_by_field_name("arguments")
        given = arguments.named_children if arguments is not None and arguments.type == "arguments" else []
        # A title and a body. This leaves out test.skip(condition, reason) and test.skip() of Playwright.
        titled = len(given) >= 2 and given[0].type in ("string", "template_string")
        span = (call.start_byte, call.end_byte)
        if (name in TS_OFF and titled) or name in TS_GROUP_OFF:
            row = node.start_point[0]
            comments = _above(call.parent if call.parent.type == "expression_statement" else call)
            markers.append({
                "line": row + 1, "start": min([row, *(c.start_point[0] for c in comments)]) + 1,
                "end": (given[0].end_point[0] if titled else row) + 1, "marker": name,
                "name": _text(given[0])[1:-1] if titled else name, "group": name in TS_GROUP_OFF,
                "tests": int(name in TS_OFF), "inside": 0, "text": _said(comments), "span": span})
        if (name in TS_TEST or name in TS_OFF) and titled:
            tests.append(span)
    return markers, tests


def _date(git: GitRepo, commit: str, path: str, grammar: str, markers: list[dict[str, Any]],
          large: Callable[[str], bool]) -> None:
    """Add ``since``, ``commit`` and ``at_least`` to the markers of one file: the commit before which the test
    of that name was not switched off, its author date, and whether that date is only a lower bound.
    ``large`` says whether a commit changed more files than ``cochange_max_files``."""
    versions: dict[tuple[str, str], dict[str, int]] = {}  # version of the file -> test name -> marker line

    def off(sha: str, file: str) -> dict[str, int]:
        if (sha, file) not in versions:
            versions[sha, file] = {m["name"]: m["line"] for m in switched_off(grammar, git.read(sha, file))}
        return versions[sha, file]

    # Per marker: the line to blame, and the commit before which the test is known to be off already.
    todo: dict[tuple[str, str], list[tuple[dict[str, Any], int, dict[str, Any] | None]]] = {
        (commit, path): [(marker, marker["line"], None) for marker in markers]}
    while todo:  # every round reads an older version of the file, so it ends
        earlier: dict[tuple[str, str], list[tuple[dict[str, Any], int, dict[str, Any] | None]]] = {}
        for (sha, file), group in todo.items():
            blamed = git.blame(sha, file, sorted({line for _marker, line, _known in group}))
            for marker, line, known in group:
                entry = blamed[line]
                previous = entry["previous"]
                if off(entry["sha"], entry["path"]).get(marker["name"]) != entry["line"]:
                    # The line is older than the switch: the commit that wrote it put it on another test,
                    # and a later commit left it to this one without touching it.
                    # shortcut: the date is a lower bound from the newest commit that found the test off,
                    # walk the commits of the file in between once a repository shows this.
                    if known:
                        marker.update(since=iso_utc(known["author_ts"]), commit=known["sha"], at_least=True)
                    else:
                        marker.update(since=git.commit_date(commit), commit=commit, at_least=True)
                elif previous and marker["name"] in off(*previous):
                    # the commit only rewrote the marker: the test was switched off before it
                    earlier.setdefault(previous, []).append((marker, off(*previous)[marker["name"]], entry))
                else:
                    at_least = entry["boundary"] or (previous is None and large(entry["sha"]))
                    marker.update(since=iso_utc(entry["author_ts"]), commit=entry["sha"], at_least=at_least)
        todo = earlier


def _since(marker: dict[str, Any], at_least: bool) -> str:
    return f"{'at least ' if at_least else ''}since {marker['since'][:10]}"


def _role(marker: dict[str, Any]) -> str:
    what = marker["name"] + (f" ({marker['tests']} tests)" if marker["tests"] > 1 else "")
    text = f"next to the marker: {marker['text']}" if marker["text"] else "no text next to the marker"
    return f"{what}: switched off {_since(marker, marker['at_least'])} ({marker['commit'][:10]}), {text}"


class DetectorDisabled(Thinker):
    id = "detector.disabled"
    version = "1.1.0"
    type = "deterministic"
    level = 2
    stage = 4
    frame = "snapshot"
    consumes = needs("repo.snapshot")
    produces = ("finding.candidate",)

    def fingerprint(self, ctx: RunContext) -> Any:
        # The dates come from the history of the clone, which is no note: where it starts is part of the input.
        return {"cap": ctx.repo.limit("max_candidates_per_detector", 40),
                "max_files": ctx.repo.limit("cochange_max_files", 50),
                "history_starts": ctx.git.roots(ctx.frame.commit)}

    def run(self, ctx: RunContext) -> None:
        snapshot = ctx.one("repo.snapshot")
        if snapshot is None:
            return
        max_files = ctx.repo.limit("cochange_max_files", 50)
        large = cache(lambda sha: len(ctx.git.commit_stats(sha)) > max_files)
        with_markers = []
        base_classes: set[str] = set()  # every name a Java test file extends
        for entry in ctx.attachment(snapshot)["files"]:
            grammar = grammar_of(entry["path"])
            if entry["role"] != "test" or not entry["language"] or not grammar:
                continue
            data = ctx.git.read_blob(entry["blob"])
            if grammar == "java":
                base_classes.update(name.decode() for name in _EXTENDS.findall(data))
            markers = switched_off(grammar, data)
            if markers:
                with_markers.append((entry, grammar, markers))
        by_module: dict[str | None, list[dict[str, Any]]] = {}
        for entry, grammar, markers in with_markers:
            if grammar == "java":
                # The marker on a class that test files extend keeps the base class from running by itself.
                # The subclasses inherit its tests and run them, so it switches nothing off.
                markers = [m for m in markers if not (m["group"] and m["name"].rsplit(".", 1)[-1] in base_classes)]
            if markers:
                _date(ctx.git, ctx.frame.commit, entry["path"], grammar, markers, large)
                by_module.setdefault(entry["module"], []).extend({"path": entry["path"], **m} for m in markers)

        drafts = []
        for module, found in by_module.items():
            found.sort(key=lambda m: (m["since"], m["path"], m["line"]))
            tests = sum(m["tests"] for m in found)
            without = sum(m["tests"] for m in found if not m["text"])
            per_file: dict[str, int] = {}
            for marker in found:
                per_file[marker["path"]] = per_file.get(marker["path"], 0) + marker["tests"]
            files = sorted(per_file, key=lambda path: (-per_file[path], path))
            # One marker with a lower bound can hide an older date than the oldest exact one.
            at_least = any(m["at_least"] for m in found)
            where = module or "test files outside every module"
            title = (f"{count(tests, 'test')} switched off in {where}, {'the oldest ' if tests > 1 else ''}"
                     f"{_since(found[0], at_least)}")
            if tests == 1:
                rest = f"It has {'no' if without else 'a'} text next to the marker."
            else:
                share = {0: "Each has a", tests: "None has a"}.get(
                    without, f"{without} of them {'has' if without == 1 else 'have'} no")
                rest = f"They are in {count(len(files), 'test file')}. {share} text next to the marker."
            first = found[0]
            payload = {
                "category": "testing", "title": title,
                # Stated without a model, so the page can show a next step for every such finding.
                "action": (f"Decide for each test: enable it again, delete it, or write next to the marker why it "
                           f"stays off. Start with the oldest, {first['name']} in {short(first['path'])}."),
                "measures": {"tests": tests, "markers": len(found), "test_files": len(files),
                             "without_text": without, "oldest_since": first["since"],
                             "oldest_is_lower_bound": at_least},
                "locations": [location(m["path"], m["start"], m["end"], _role(m)) for m in found[:PLACES]],
                "modules": [module] if module else [], "files": files,
                "details": {"tests": found[:LISTED]},
            }
            drafts.append(Draft("disabled_tests", module or "(no module)", (-tests,), f"{title}. {rest}", payload,
                                about="module" if module else "file"))
        written = write(ctx, drafts, [snapshot])
        ctx.log(f"{ctx.frame.label}: {sum(m['tests'] for found in by_module.values() for m in found)} tests "
                f"switched off, {written.get('disabled_tests', 0)} findings")
