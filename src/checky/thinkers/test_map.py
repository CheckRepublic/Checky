"""Map production files to test references and naming matches.

A production file has a direct test reference of one of two kinds. The attachment keeps them apart:

- ``file_tests``: a test file imports the production file (an edge in ``test_edges`` of the graph).
- ``http_tests``: a Java test file calls an endpoint of the production file over HTTP. A controller is
  wired by the framework, so its tests name a path and never import the class. The endpoints come from
  the ``api.surface`` note of the snapshot. Without that note there is no ``http_tests`` and no
  ``endpoints``.

``endpoints`` counts, for every production file with endpoints, how many it has (``total``), how many of
them have a path that can be compared with a call (``compared``: ``api.surface`` resolved the path, and
the template has a fixed word) and for how many a call was read (``called``). ``by_name`` holds test
files that only carry the name of a production file. That is no reference.

What counts as a call over HTTP (docs/adr/0273): a method call in a test file whose name starts with an
HTTP verb (``request.getList(path, ...)``, ``get(path)``, ``postWithResponseBody(path, ...)``), or that
gets the verb as an argument (``multipart(HttpMethod.PUT, path)``), and whose first other argument is a
path that fits the template of an endpoint with that verb, segment by segment. Every part of the path
that only the running test knows stands for one path variable: ``"/api/courses/" + id + "/exams"`` fits
``/api/courses/{courseId}/exams`` and nothing else below ``/api/courses``. Like the web framework, a
call goes to the fitting template with the fewest variables. The path may be built by concatenation,
``String.format`` or ``.formatted``, carry ``{name}`` placeholders, and use a variable, a constant or a
method of the same file that returns it. A name stands for a text only when the file states it once: a
local variable with a value, declared above the use in a block around it, or the one field of that name.
A parameter, a loop, catch or pattern variable and a variable that is assigned again are open.

Not seen: a path that comes from another file (a constant or a helper of a base class), from a field
that a set-up method assigns, from the answer of an earlier request, from a text block, or from a helper
that fills a template; a segment the test passes in as a variable where the endpoint has a fixed word;
an absolute address (``"http://localhost:" + port + "/api/..."``); a client that names the path in a
call of its own (``webTestClient.get().uri(path)``) or builds it call by call
(``target.path("ws").path("v1")``); a request object (``new HttpGet(path)``); a helper with the verb not
in front (``executeGet(url, path)``); tests that are not Java. So a file without ``http_tests`` has no
call this thinker can read. It may still be tested, and ``called`` undercounts.

Seen too widely: the receiver of the call is not looked at, so a stubbed client
(``when(client.getForObject(path))``) or a map (``cache.get(path)``) counts when verb and path fit an
endpoint. Endpoints of one file that differ only in their request parameters share verb and template,
so one call counts for all of them.
"""

import re
from collections import defaultdict
from functools import cache
from pathlib import PurePosixPath
from typing import Any

import tree_sitter_java
from tree_sitter import Language, Node, Parser, Query, QueryCursor

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker, needs, optional

_TEST_NAMES = re.compile(r"(?:(?:Tests?|IT)\.java|\.spec\.ts|_test\.go|Test\.php)$")
_VERBS = ("get", "post", "put", "delete", "patch")
_UNKNOWN = "\0"  # stands for a part of a text that only the running test knows
_FORMAT = re.compile(r"%[-#+ 0,(\d.$]*[a-zA-Z]")
_MAX_HOPS = 10  # variables and methods followed for one path, so a long chain of constants stays cheap
_HTTP_QUERY = """
(method_invocation) @call
(variable_declarator) @variable
(return_statement (_) @returned)
[(method_declaration) (constructor_declaration)] @method
[(formal_parameter name: (identifier) @unstated)
 (lambda_expression parameters: (identifier) @unstated)
 (inferred_parameters (identifier) @unstated)
 (enhanced_for_statement name: (identifier) @unstated)
 (catch_formal_parameter name: (identifier) @unstated)
 (resource name: (identifier) @unstated)
 (instanceof_expression name: (identifier) @unstated)
 (record_pattern_component (identifier) @unstated)
 (type_pattern (identifier) @unstated)]
[(assignment_expression left: (identifier) @assigned)
 (assignment_expression left: (field_access field: (identifier) @assigned))]
"""


def _mirror(directory: str) -> str:
    directory = re.sub(r"(^|/)src/(main|test|it|integrationTest)(?=/)", r"\1src", directory)
    directory = re.sub(r"(^|/)(tests?|__tests__)(?=/|$)", r"\1src", directory)
    return directory


def _name_matches(production: list[str], tests: list[str]) -> dict[str, list[str]]:
    index: dict[tuple[str, str], set[str]] = defaultdict(set)
    for path in production:
        file = PurePosixPath(path)
        directory = str(file.parent)
        index[directory, file.name].add(path)
        index[_mirror(directory), file.name].add(path)

    matches: dict[str, list[str]] = defaultdict(list)
    for path in tests:
        file = PurePosixPath(path)
        name = _TEST_NAMES.sub(lambda match: "." + match[0].rsplit(".", 1)[-1], file.name)
        if name == file.name:
            continue
        directory = str(file.parent)
        paths = index[directory, name] | index[_mirror(directory), name]
        if file.parent.name in ("test", "tests", "__tests__"):
            paths |= index[str(file.parent.parent), name]
        for target in sorted(paths):
            matches[target].append(path)
    return dict(sorted(matches.items()))


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8", errors="replace") if node is not None else ""


def _segments(path: str) -> tuple[str | None, ...]:
    """The segments of a path or of a path template. None stands for a segment with a variable part."""
    return tuple(None if _UNKNOWN in part or "{" in part or "*" in part else part
                 for part in path.strip("/").split("/"))


def _inside(node: Node, around: Node) -> bool:
    return around.start_byte <= node.start_byte and node.end_byte <= around.end_byte


class _JavaTest:
    """One parsed Java test file. Reads the verb and the path of its calls over HTTP."""

    def __init__(self, captures: dict[str, list[Node]]):
        self.calls = captures.get("call", [])
        self.methods = sorted(captures.get("method", []), key=lambda node: node.start_byte)
        self.assigned = {_text(node) for node in captures.get("assigned", [])}
        # name -> where the name gets a value that its declaration does not state: a parameter, a loop, catch
        # or pattern variable, a local without a value, an assignment
        self.open: dict[str, list[Node]] = defaultdict(list)
        for node in captures.get("unstated", []) + captures.get("assigned", []):
            self.open[_text(node)].append(node)
        # name -> declarations in the order of the file: the node, and the block it is local to (None for a field)
        self.variables: dict[str, list[tuple[Node, Node | None]]] = defaultdict(list)
        for node in sorted(captures.get("variable", []), key=lambda node: node.start_byte):
            name, declaration = _text(node.child_by_field_name("name")), node.parent
            if declaration.type in ("field_declaration", "constant_declaration"):
                self.variables[name].append((node, None))
            elif node.child_by_field_name("value") is None:  # "String url;" or the parameter "String... urls"
                self.open[name].append(node)
            elif declaration.type == "local_variable_declaration":
                self.variables[name].append((node, declaration.parent))
        self.returned: dict[str, list[Node]] = defaultdict(list)  # method name -> what it returns
        for node in captures.get("returned", []):
            method = self.method(node)
            if method is not None and method.type == "method_declaration":
                self.returned[_text(method.child_by_field_name("name"))].append(node)

    def method(self, node: Node) -> Node | None:
        """The innermost method or constructor a node stands in. Read from byte ranges: asking a node for
        its parent walks down from the root, which is slow in a deeply nested expression."""
        around = [method for method in self.methods if _inside(node, method)]
        return around[-1] if around else None

    def value(self, node: Node, seen: frozenset[str] = frozenset()) -> str:
        """The text an expression stands for, with ``_UNKNOWN`` for every part the file does not state."""
        if node.type == "string_literal":
            raw = _text(node)
            return _UNKNOWN if raw.startswith('"""') else raw[1:-1]
        if node.type == "parenthesized_expression" and node.named_children:
            return self.value(node.named_children[0], seen)
        parts = []
        # A long concatenation nests to the left. Walking it in a loop keeps the recursion flat.
        while node.type == "binary_expression" and _text(node.child_by_field_name("operator")) == "+":
            parts.append(node.child_by_field_name("right"))
            node = node.child_by_field_name("left")
        if parts:
            return "".join(self.value(part, seen) for part in [node, *reversed(parts)])
        name = _text(node if node.type == "identifier" else node.child_by_field_name("name"))
        if name in seen or len(seen) >= _MAX_HOPS:
            return _UNKNOWN
        if node.type == "identifier" and name in self.variables:
            around = [method for method in self.methods if _inside(node, method)]
            # A parameter of a method around the use hides a variable of that name, and a variable that such a
            # method assigns again holds a value at the use that this reader does not follow.
            if any(_inside(other, method) for other in self.open.get(name, ()) for method in around):
                return _UNKNOWN
            # The declaration above the use in a block around it, otherwise the one field of that name, unless
            # the file assigns it somewhere (a set-up method).
            local = [declarator for declarator, block in self.variables[name]
                     if block is not None and _inside(node, block) and declarator.end_byte <= node.start_byte][-1:]
            fields = [declarator for declarator, block in self.variables[name] if block is None]
            if local or (len(fields) == 1 and name not in self.assigned):
                stated = (local or fields)[0].child_by_field_name("value")
                return self.value(stated, seen | {name}) if stated is not None else _UNKNOWN
        if node.type == "method_invocation":
            receiver = node.child_by_field_name("object")
            arguments = node.child_by_field_name("arguments").named_children
            if receiver is None or receiver.type == "this":
                # A method of the test class that returns the path. With several returns the path is open.
                returned = self.returned.get(name, ())
                return self.value(returned[0], seen | {name}) if len(returned) == 1 else _UNKNOWN
            if name == "formatted":
                return _FORMAT.sub(_UNKNOWN, self.value(receiver, seen))
            if name == "format" and _text(receiver) == "String" and arguments:
                return _FORMAT.sub(_UNKNOWN, self.value(arguments[0], seen))
        return _UNKNOWN

    def http_calls(self) -> set[tuple[str, tuple[str | None, ...]]]:
        found = set()
        for call in self.calls:
            name = _text(call.child_by_field_name("name"))
            arguments = call.child_by_field_name("arguments").named_children
            stated = next((a for a in arguments if a.type == "field_access"
                           and _text(a.child_by_field_name("object")).endswith(("HttpMethod", "RequestMethod"))), None)
            if stated is not None:
                verb = _text(stated.child_by_field_name("field"))
            elif name == "multipart":  # MockMvc sends a multipart request as POST unless the call says otherwise
                verb = "POST"
            else:
                verb = next((v.upper() for v in _VERBS
                             if name.startswith(v) and not name[len(v):len(v) + 1].islower()), None)
            first = next((a for a in arguments if a is not stated), None)
            if verb is None or first is None:
                continue
            path = re.split(r"[?#]", self.value(first), maxsplit=1)[0]
            # Two unknown parts in a row may hide a slash, so the segments of such a path are open. An empty
            # segment is no value of a path variable.
            if path.startswith("/") and path.strip("/") and _UNKNOWN * 2 not in path and "//" not in path:
                found.add((verb, _segments(path)))
        return found


@cache
def _engine() -> tuple[Parser, QueryCursor]:
    language = Language(tree_sitter_java.language())
    return Parser(language), QueryCursor(Query(language, _HTTP_QUERY))


def http_calls(source: bytes) -> set[tuple[str, tuple[str | None, ...]]]:
    """Verb and path segments of every call in a Java test file that names an HTTP verb and a path.

    None stands for a segment with a part that only the running test knows.
    """
    parser, cursor = _engine()
    return _JavaTest(cursor.captures(parser.parse(source).root_node)).http_calls()


def _template(endpoint: dict[str, Any]) -> tuple[str | None, ...] | None:
    """The segments a call is compared with. None for an endpoint that is not compared: ``api.surface`` could
    not resolve its path, or the template has no fixed word and would fit every path of its length."""
    segments = _segments(endpoint["path"])
    return segments if not endpoint.get("unresolved_path") and any(segments) else None


def _http_callers(ctx: RunContext, endpoints: list[dict[str, Any]], tests: list[str]) -> dict[int, set[str]]:
    """Position of an endpoint in ``endpoints`` -> the test files that call it over HTTP."""
    templates = defaultdict(list)  # number of segments -> (segments, position, method)
    for position, endpoint in enumerate(endpoints):
        segments = _template(endpoint)
        if segments:
            templates[len(segments)].append((segments, position, endpoint["method"]))
    callers: dict[int, set[str]] = defaultdict(set)
    for test in tests if templates else ():
        if not test.endswith(".java"):
            continue
        blob = ctx.git.read(ctx.frame.commit, test)
        if b'"/' not in blob:  # a path the file states starts in a string with a slash
            continue
        try:
            calls = http_calls(blob)
        except RecursionError:
            ctx.log(f"{test}: an expression is nested too deeply, the calls over HTTP of this file are not read")
            continue
        for verb, path in calls:
            fitting = sorted(
                (segments.count(None), position) for segments, position, method in templates.get(len(path), ())
                if method in (verb, "ANY")
                and all(part is None or part == called for part, called in zip(segments, path, strict=True)))
            for variables, position in fitting:
                if variables == fitting[0][0]:
                    callers[position].add(test)
    return callers


class TestMap(Thinker):
    id = "test.map"
    version = "1.2.0"
    stage = 4
    consumes = needs("code.symbols", "code.dependency_graph") + optional("api.surface")
    produces = ("code.test_map",)

    def run(self, ctx: RunContext) -> None:
        symbols = ctx.one("code.symbols")
        graph = ctx.one("code.dependency_graph")
        if symbols is None or graph is None:
            return
        dependency = ctx.attachment(graph)
        files = dependency["files"]
        paths = set(files) | ctx.attachment(symbols)["files"].keys()
        roles = {path: ctx.repo.role_of(path) for path in sorted(paths)}
        production = [path for path, role in roles.items() if role == "production"]
        tests = [path for path, role in roles.items() if role == "test"]

        references: dict[str, set[str]] = defaultdict(set)
        for src, dst, _line, _flag in dependency.get("test_edges", []):
            test, target = files[src], files[dst]
            if roles[test] == "test" and roles[target] == "production":
                references[target].add(test)
        file_tests = {path: sorted(refs) for path, refs in sorted(references.items())}
        attachment = {"file_tests": file_tests, "by_name": _name_matches(production, tests)}
        referenced = set(file_tests)
        http_called = None  # not looked at without the endpoints of the snapshot
        summary = f"{len(file_tests)} production files have a direct test reference"

        surface = ctx.one("api.surface")
        if surface is not None:
            endpoints = ctx.attachment(surface)["endpoints"]
            callers = _http_callers(ctx, endpoints, tests)
            counts: dict[str, dict[str, int]] = {}
            http: dict[str, set[str]] = defaultdict(set)
            for position, endpoint in enumerate(endpoints):
                file = endpoint["file"]
                if roles.get(file) != "production":
                    continue
                count = counts.setdefault(file, {"total": 0, "compared": 0, "called": 0})
                count["total"] += 1
                count["compared"] += _template(endpoint) is not None
                if position in callers:
                    count["called"] += 1
                    http[file] |= callers[position]
            attachment["http_tests"] = {path: sorted(refs) for path, refs in sorted(http.items())}
            attachment["endpoints"] = dict(sorted(counts.items()))
            referenced |= set(http)
            http_called = len(http)
            summary = (f"{len(referenced)} production files have a direct test reference: a test file imports "
                       f"{len(file_tests)} of them, and for {http_called} of them a call of an endpoint over HTTP "
                       "was read in a test file")
        ctx.emit(ctx.note(
            "code.test_map", f"{summary}.", [subject("repo", ctx.repo.name)],
            {"commit": ctx.frame.commit, "tests": len(tests), "referenced_files": len(referenced),
             "imported_files": len(file_tests), "http_called_files": http_called,
             "unreferenced_files": len(production) - len(referenced)},
            attachment=attachment,
        ), sources=[n for n in (symbols, graph, surface) if n is not None])
