"""Map production files to test references and naming matches."""

import re
from collections import defaultdict
from pathlib import PurePosixPath

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker, needs

_TEST_NAMES = re.compile(r"(?:(?:Tests?|IT)\.java|\.spec\.ts|_test\.go|Test\.php)$")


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


class TestMap(Thinker):
    id = "test.map"
    stage = 4
    consumes = needs("code.symbols", "code.dependency_graph")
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
        ctx.emit(ctx.note(
            "code.test_map",
            f"{len(file_tests)} production files have a direct test reference.",
            [subject("repo", ctx.repo.name)],
            {"commit": ctx.frame.commit, "tests": len(tests), "referenced_files": len(file_tests),
             "unreferenced_files": len(production) - len(file_tests)},
            attachment={"file_tests": file_tests, "by_name": _name_matches(production, tests)},
        ), sources=[symbols, graph])
