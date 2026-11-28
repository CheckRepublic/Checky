"""boundary.scan: what a repo takes from outside and what it offers to other repos, at one snapshot.

Requires:
- Java: every import the resolver calls external (no type and no package of the repo), grouped by package.
  The package of an import is the part before the first capitalised segment, as in resolve.imports, and the
  type the segment there. A wildcard import of a package names no type (type "*"); one of the members of a
  type (``a.b.Outer.*``, static or not) names that type.
- TypeScript: every import the resolver calls external, grouped by npm package name (``@scope/name`` or
  ``name``, without the path behind it). A specifier that cannot be an npm name, such as the path aliases
  ``@/x``, ``~/x`` or ``#x`` without a tsconfig entry, is counted and left out.
- Declared: the dependencies of every package.json (dependencies, devDependencies, peerDependencies,
  optionalDependencies) and every pom.xml (``<dependencies>`` of the project and its profiles, not those
  of plugins and not ``<dependencyManagement>``).

Provides:
- Java: every package with production code, with the top-level type names declared in it.
- npm: the name of every package.json. Maven: the coordinate ``groupId:artifactId`` of every pom.xml, with
  the groupId of ``<parent>`` when the project states none.

A Maven coordinate with a ``${...}`` placeholder is skipped and counted: resolving properties needs the
whole build. Manifests in test or generated code and under node_modules are not read: they describe test
inputs, not what the repo publishes. Gradle is out of scope.

The classification reuses the resolver setup of resolve.imports, so both thinkers agree on what is external.
The note stays small (counts and the top external packages). The rest is in the attachment (docs/adr/0006),
which the org join (checky.orglinks) reads from the board.
"""

from __future__ import annotations

import json
import posixpath
import re
from collections import Counter
from typing import Any
from xml.parsers import expat

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker, needs
from checky.thinkers.resolve_imports import resolvers

MAX_SAMPLES = 5
TOP_EXTERNAL = 20
MAX_REJECTED = 20
NPM_SECTIONS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
# an npm package name: ``@scope/name`` with a scope that is not empty, or a name that starts with a lowercase
# letter or a digit. Old packages may have capitals further in, so only the first character is held to the rule.
NPM_NAME = re.compile(r"(@[\w.~-]+/[\w.~-]+|[a-z0-9][\w.~-]*)\Z")


def java_package_and_type(name: str) -> tuple[str, str]:
    """``a.b.C.member`` -> ("a.b", "C"). The same cut as ``JavaResolver.in_repo_package``: a name without a
    capitalised segment loses its last segment as the type."""
    parts = name.split(".")
    cut = next((i for i, part in enumerate(parts) if part[:1].isupper()), len(parts) - 1)
    return ".".join(parts[:cut]), parts[cut]


def npm_package(spec: str) -> str | None:
    """The package an import names: ``@scope/name/deep`` -> ``@scope/name``, ``name/deep`` -> ``name``. None
    when the specifier cannot name an npm package: the resolver calls every specifier external that no
    tsconfig alias covers, and the usual aliases ``@/``, ``~/`` and ``#`` would otherwise read as packages."""
    parts = spec.split("/")
    package = "/".join(parts[:2]) if spec.startswith("@") and len(parts) > 1 else parts[0]
    return package if NPM_NAME.match(package) else None


def _line_at(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _key_line(text: str, key: str, start: int = 0) -> tuple[int, int]:
    """(line, position) of the first ``"key":`` at or after ``start``. JSON gives no positions, so this
    searches the text: good enough to cite a line, never used to read a value."""
    found = re.compile(rf'"{re.escape(key)}"\s*:').search(text, start)
    return (_line_at(text, found.start()), found.start()) if found else (_line_at(text, start), start)


def read_package_json(text: str) -> dict[str, Any]:
    """Name, private flag and declared dependencies of a package.json. Raises ValueError when it is not a JSON object."""
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    name = data.get("name") if isinstance(data.get("name"), str) and data["name"].strip() else None
    out: dict[str, Any] = {"name": name, "line": _key_line(text, "name")[0] if name else 0,
                           "private": data.get("private") is True, "dependencies": []}
    for section in NPM_SECTIONS:
        deps = data.get(section)
        if not isinstance(deps, dict):
            continue
        _line, start = _key_line(text, section)
        for dep in sorted(deps):
            out["dependencies"].append({"name": dep, "line": _key_line(text, dep, start)[0], "scope": section})
    return out


def read_pom(data: bytes) -> dict[str, Any]:
    """Coordinate and dependencies of a pom.xml, with line numbers. Bytes, so expat honours the encoding the
    file declares. Raises expat.ExpatError when the file is not XML."""
    parser = expat.ParserCreate()
    stack: list[str] = []
    lines: list[int] = []
    text: list[str] = []
    fields: dict[str, tuple[str, int]] = {}  # "groupId", "artifactId", "parent.groupId" of the project
    dependencies: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None  # the <dependency> being read, with its depth in the stack

    def start(name: str, _attrs: dict[str, str]) -> None:
        nonlocal current
        stack.append(name.rsplit(":", 1)[-1])  # a prefixed root such as <pom:project>
        lines.append(parser.CurrentLineNumber)
        text.clear()
        if (stack[-2:] == ["dependencies", "dependency"] and stack[0] == "project"
                and not {"plugin", "dependencyManagement"} & set(stack)):
            current = {"depth": len(stack), "line": parser.CurrentLineNumber}

    def end(_name: str) -> None:
        nonlocal current
        tag, line, value = stack[-1], lines[-1], "".join(text).strip()
        path = tuple(stack)
        if path in (("project", "groupId"), ("project", "artifactId")):
            fields[tag] = (value, line)
        elif path == ("project", "parent", "groupId"):
            fields["parent.groupId"] = (value, line)
        elif current is not None and len(stack) == current["depth"] + 1 and tag in ("groupId", "artifactId", "scope"):
            current[tag] = value
        elif current is not None and len(stack) == current["depth"]:
            dependencies.append(current)
            current = None
        stack.pop()
        lines.pop()
        text.clear()

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = text.append
    parser.Parse(data, True)

    placeholders = 0
    coordinate, coordinate_line = None, 0
    group = fields.get("groupId") or fields.get("parent.groupId")
    artifact = fields.get("artifactId")
    if group and artifact and group[0] and artifact[0]:
        if "${" in group[0] or "${" in artifact[0]:
            placeholders += 1
        else:
            coordinate, coordinate_line = f"{group[0]}:{artifact[0]}", artifact[1]
    declared = []
    for dep in dependencies:
        if not dep.get("groupId") or not dep.get("artifactId"):
            continue
        if "${" in dep["groupId"] or "${" in dep["artifactId"]:
            placeholders += 1
            continue
        declared.append({"name": f"{dep['groupId']}:{dep['artifactId']}", "line": dep["line"],
                         "scope": dep.get("scope") or "compile"})
    return {"coordinate": coordinate, "line": coordinate_line, "dependencies": declared, "placeholders": placeholders}


def _samples(refs: list[tuple[str, int, str, str]]) -> list[tuple[str, int, str, str]]:
    """The first MAX_SAMPLES references, and the first one of every type that is not among them, in order.
    The org join splits a package by type when several repos or classes share it, and an edge made only of
    later types would have nothing to show. One per type keeps the list as small as the ``types`` beside it."""
    kept = refs[:MAX_SAMPLES]
    seen = {type_ for *_, type_ in kept}
    for ref in refs[MAX_SAMPLES:]:
        if ref[3] not in seen:
            seen.add(ref[3])
            kept.append(ref)
    return kept


def _use(refs: list[tuple[str, int, str, str]], tests: set[str], java: bool) -> dict[str, Any]:
    """The entry of one external package from its references (file, line, import name, type)."""
    refs = sorted(refs)
    files = sorted({file for file, *_ in refs})
    entry: dict[str, Any] = {
        "refs": len(refs), "files": len(files), "test_files": [f for f in files if f in tests],
        "samples": [{"file": file, "line": line, "name": name, "test": file in tests, **({"type": type_} if java else {})}
                    for file, line, name, type_ in _samples(refs)],
    }
    if java:
        by_type: dict[str, set[str]] = {}
        for file, _line, _name, type_ in refs:
            by_type.setdefault(type_, set()).add(file)
        entry["types"] = dict(sorted(Counter(type_ for *_, type_ in refs).items()))
        entry["type_files"] = {t: sorted(f) for t, f in sorted(by_type.items())}
    else:
        entry["paths"] = files
    return entry


class BoundaryScan(Thinker):
    id = "boundary.scan"
    version = "1.1.0"  # 1.1.0: a sample of every type, a.b.Outer.* in a.b, no npm name for a path alias
    type = "deterministic"
    level = 1
    stage = 1
    frame = "snapshot"
    consumes = needs("repo.snapshot", "code.symbols", "module.map")
    produces = ("code.boundary",)

    def run(self, ctx: RunContext) -> None:
        snapshot = ctx.one("repo.snapshot")
        symbols_note = ctx.one("code.symbols")
        module_maps = ctx.inputs("module.map")
        if snapshot is None or symbols_note is None or not module_maps:
            return
        module_map = module_maps[-1]
        files: dict[str, dict[str, Any]] = ctx.attachment(symbols_note)["files"]
        setup = resolvers(ctx, files, module_map)
        tests = {p for p in setup.paths if setup.role[p] == "test"}

        java_refs: dict[str, list[tuple[str, int, str, str]]] = {}
        for src in sorted(setup.java.files):
            for imp in files[src]["imports"]:
                name = imp["name"]
                if imp["wildcard"] and not imp["static"]:
                    if name in setup.java.types or name in setup.java.packages:
                        continue
                    shown = f"{name}.*"
                    # ``a.b.Outer.*`` imports the nested types of Outer: the package is a.b, as for any import
                    # of Outer, or it would never meet the package a provider declares
                    package, type_ = java_package_and_type(name) if any(
                        part[:1].isupper() for part in name.split(".")) else (name, "*")
                else:
                    if setup.java.type_file(name) or setup.java.in_repo_package(name):
                        continue
                    (package, type_) = java_package_and_type(name)
                    shown = f"{name}.*" if imp["wildcard"] else name
                if package:  # a type of the default package cannot be told apart between repos
                    java_refs.setdefault(package, []).append((src, imp["line"], shown, type_))
        npm_refs: dict[str, list[tuple[str, int, str, str]]] = {}
        not_packages = 0
        if setup.typescript is not None:
            for src in sorted(setup.typescript.files):
                for imp in files[src]["imports"]:
                    spec = imp["name"]
                    if spec.startswith("node:") or setup.typescript.lookup(src, spec)[0] != "external":
                        continue
                    package = npm_package(spec)
                    if package:
                        npm_refs.setdefault(package, []).append((src, imp["line"], spec, ""))
                    else:
                        not_packages += 1

        provided: dict[str, set[str]] = {}
        for path in sorted(setup.java.files):
            symbols = files[path]
            if setup.role[path] == "production" and symbols["package"]:
                names = provided.setdefault(symbols["package"], set())
                names.update(t["name"] for t in symbols["types"] if "." not in t.get("qualified", t["name"]))

        npm_provided: list[dict[str, Any]] = []
        maven_provided: list[dict[str, Any]] = []
        declared: list[dict[str, Any]] = []
        placeholders = unreadable = 0
        for entry in ctx.attachment(snapshot)["files"]:
            path = entry["path"]
            base = posixpath.basename(path)
            if base not in ("package.json", "pom.xml") or entry["role"] in ("test", "generated") \
                    or "node_modules" in path.split("/"):
                continue
            try:
                if base == "package.json":
                    found = read_package_json(ctx.read_file(path))
                else:
                    found = read_pom(ctx.git.read(ctx.frame.commit, path))
            except (ValueError, expat.ExpatError) as err:
                unreadable += 1
                if unreadable <= MAX_REJECTED:
                    ctx.reject("manifest", f"{path} could not be read: {err}", "code.boundary", path)
                continue
            ecosystem = "npm" if base == "package.json" else "maven"
            if ecosystem == "npm" and found["name"]:
                npm_provided.append({"name": found["name"], "path": path, "line": found["line"],
                                     "private": found["private"]})
            elif ecosystem == "maven":
                placeholders += found["placeholders"]
                if found["coordinate"]:
                    maven_provided.append({"coordinate": found["coordinate"], "path": path, "line": found["line"]})
            declared += [{"ecosystem": ecosystem, "name": d["name"], "file": path, "line": d["line"], "scope": d["scope"]}
                         for d in found["dependencies"]]

        requires_java = {p: _use(refs, tests, java=True) for p, refs in sorted(java_refs.items())}
        requires_npm = {p: _use(refs, tests, java=False) for p, refs in sorted(npm_refs.items())}
        attachment = {
            "provides": {"java": {p: sorted(names) for p, names in sorted(provided.items())},
                         "npm": sorted(npm_provided, key=lambda d: (d["name"], d["path"])),
                         "maven": sorted(maven_provided, key=lambda d: (d["coordinate"], d["path"]))},
            "requires": {"java": requires_java, "npm": requires_npm,
                         "declared": sorted(declared, key=lambda d: (d["ecosystem"], d["name"], d["file"], d["line"]))},
        }
        top = sorted([{"ecosystem": "java", "name": p, "refs": u["refs"], "files": u["files"]} for p, u in requires_java.items()]
                     + [{"ecosystem": "npm", "name": p, "refs": u["refs"], "files": u["files"]} for p, u in requires_npm.items()],
                     key=lambda t: (-t["refs"], t["ecosystem"], t["name"]))[:TOP_EXTERNAL]
        counts = {
            "java_files": len(setup.java.files),
            "typescript_files": len(setup.typescript.files) if setup.typescript is not None else 0,
            "java_external_packages": len(requires_java),
            "java_external_refs": sum(u["refs"] for u in requires_java.values()),
            "npm_external_packages": len(requires_npm),
            "npm_external_refs": sum(u["refs"] for u in requires_npm.values()),
            "npm_not_packages": not_packages,  # with npm_external_refs, what the resolver calls external
            "java_packages_provided": len(provided),
            "java_types_provided": sum(len(names) for names in provided.values()),
            "npm_provided": len(npm_provided),
            "maven_provided": len(maven_provided),
            "declared_maven": sum(1 for d in declared if d["ecosystem"] == "maven"),
            "declared_npm": sum(1 for d in declared if d["ecosystem"] == "npm"),
            "placeholders_skipped": placeholders,
            "manifests_unreadable": unreadable,
        }
        summary = (f"Boundary of {ctx.repo.name} at {ctx.frame.label}: {len(requires_java)} external Java packages, "
                   f"{len(requires_npm)} external npm packages, {len(declared)} declared dependencies; provides "
                   f"{len(provided)} Java packages, {len(npm_provided)} npm packages, {len(maven_provided)} Maven coordinates")
        ctx.emit(ctx.note("code.boundary", summary, [subject("repo", ctx.repo.name)],
                          {"commit": ctx.frame.commit, "counts": counts, "top_external": top}, attachment=attachment),
                 sources=[snapshot, symbols_note, module_map])
        ctx.log(summary)
