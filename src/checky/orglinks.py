"""Links between the repos of an org, from the code.boundary note of each repo.

Pure: plain dicts in, plain dicts out, sorted, no I/O. The caller reads the boundary note of the head
snapshot of every repo from its board and passes them in.

Edge kinds, each from the consumer (``src``) to the provider (``dst``):
- java_import: an external Java import of the consumer names a package that a provider declares in its
  production code. ``exact`` counts references whose type the provider declares in that package,
  ``package`` those whose type it does not (generated code, a wildcard import).
- npm_import: an external TypeScript import names the package.json name of a provider.
- maven_dependency / npm_dependency: a declared dependency names the Maven coordinate or the package.json
  name of a provider. Every declaration counts as one exact reference.

Never guessed (docs/adr/0032): when several repos provide a package or a name and the type does not decide,
the references are counted in ``ambiguous`` and no edge is drawn. A package.json marked private provides
nothing, since it cannot be published for another repo to install. Links of a repo to itself are dropped.

``unmatched_declared`` counts declared dependencies that look like they belong to the org but name nothing
an analysed repo provides: a Maven groupId of a provided coordinate, or an npm scope of a provided name.
Every other declared dependency is a library from outside, and counting those would say nothing.
"""

from __future__ import annotations

from typing import Any

MAX_SAMPLES = 5
KINDS = ("java_import", "npm_import", "maven_dependency", "npm_dependency")
TEST_SCOPES = {"test", "devDependencies"}  # declarations only tests or the build need


def _ignored(name: str, ignore: list[str], sep: str) -> bool:
    """A name is ignored when it equals an entry or lies below it on a ``sep`` boundary."""
    return any(name == entry or name.startswith(entry + sep) for entry in ignore)


def _ignored_coordinate(coordinate: str, ignore: list[str]) -> bool:
    return coordinate in ignore or _ignored(coordinate.split(":", 1)[0], ignore, ".")


def _scope(name: str) -> str | None:
    return name.split("/", 1)[0] if name.startswith("@") and "/" in name else None


class _Edge:
    def __init__(self) -> None:
        self.weight = self.exact = self.package = 0
        self.files: set[str] = set()
        self.test_files: set[str] = set()  # the consumer files above that are test code
        self.packages: set[str] = set()
        self.samples: set[tuple[str, int, str]] = set()
        self.all_test = True  # dependencies: every declaration has a test scope

    def add(self, refs: int, exact: bool, files: list[str], tests: set[str], package: str,
            samples: list[dict[str, Any]]) -> None:
        self.weight += refs
        if exact:
            self.exact += refs
        else:
            self.package += refs
        self.files.update(files)
        self.test_files.update(f for f in files if f in tests)
        self.packages.add(package)
        self.samples.update((s["file"], s["line"], s["name"]) for s in samples)


def link_repos(boundaries: dict[str, dict[str, Any]], ignore: list[str] | None = None) -> dict[str, Any]:
    """``boundaries``: repo name -> {"note_id", "commit", "attachment"} of the repo's code.boundary note.
    ``ignore``: Java packages (prefix on a dotted boundary), npm names or scopes, Maven coordinates or groupIds
    that are never linked.

    Returns {"edges": [...], "ambiguous": int, "unmatched_declared": int}. Each edge has src, dst, kind, weight,
    files, exact, package, test_only, packages, consumer_note, provider_note, consumer_commit, provider_commit
    and up to 5 samples {file, line, name}, sorted by file and line. One edge per (src, dst, kind)."""
    ignore = sorted(ignore or [])
    repos = sorted(boundaries)
    java: dict[str, dict[str, set[str]]] = {}  # package -> provider -> type names
    npm: dict[str, set[str]] = {}  # package name -> providers
    maven: dict[str, set[str]] = {}  # coordinate -> providers
    for repo in repos:
        provides = boundaries[repo]["attachment"]["provides"]
        for package, types in provides.get("java", {}).items():
            java.setdefault(package, {})[repo] = set(types)
        for item in provides.get("npm", []):
            if not item.get("private"):
                npm.setdefault(item["name"], set()).add(repo)
        for item in provides.get("maven", []):
            maven.setdefault(item["coordinate"], set()).add(repo)
    org_groups = {coordinate.split(":", 1)[0] for coordinate in maven}
    org_scopes = {s for s in map(_scope, npm) if s}

    edges: dict[tuple[str, str, str], _Edge] = {}
    ambiguous = unmatched = 0

    def edge(src: str, dst: str, kind: str) -> _Edge:
        return edges.setdefault((src, dst, kind), _Edge())

    for src in repos:
        requires = boundaries[src]["attachment"]["requires"]
        for package, use in requires.get("java", {}).items():
            providers = {r: t for r, t in java.get(package, {}).items() if r != src}
            if not providers or _ignored(package, ignore, "."):
                continue
            tests = set(use.get("test_files", []))
            for type_, refs in use["types"].items():
                files = use["type_files"].get(type_, [])
                samples = [s for s in use["samples"] if s.get("type") == type_]
                if len(providers) == 1:
                    dst = next(iter(providers))
                    exact = type_ in providers[dst]
                else:
                    hits = [r for r in sorted(providers) if type_ in providers[r]]
                    if len(hits) != 1:
                        ambiguous += refs
                        continue
                    dst, exact = hits[0], True
                edge(src, dst, "java_import").add(refs, exact, files, tests, package, samples)
        for name, use in requires.get("npm", {}).items():
            providers = npm.get(name, set()) - {src}
            if not providers or _ignored(name, ignore, "/"):
                continue
            if len(providers) > 1:
                ambiguous += use["refs"]
                continue
            edge(src, next(iter(providers)), "npm_import").add(
                use["refs"], True, use.get("paths", []), set(use.get("test_files", [])), name, use["samples"])
        for item in requires.get("declared", []):
            name, ecosystem = item["name"], item["ecosystem"]
            index = maven if ecosystem == "maven" else npm
            skip = _ignored_coordinate(name, ignore) if ecosystem == "maven" else _ignored(name, ignore, "/")
            if skip:
                continue
            providers = index.get(name, set())
            if not providers:
                org_like = name.split(":", 1)[0] in org_groups if ecosystem == "maven" else _scope(name) in org_scopes
                unmatched += 1 if org_like else 0
                continue
            providers = providers - {src}
            if not providers:
                continue  # a module of the repo itself
            if len(providers) > 1:
                ambiguous += 1
                continue
            found = edge(src, next(iter(providers)), f"{ecosystem}_dependency")
            found.add(1, True, [item["file"]], set(), name, [item])
            found.all_test = found.all_test and item.get("scope") in TEST_SCOPES

    out = []
    for (src, dst, kind), found in sorted(edges.items()):
        dependency = kind.endswith("_dependency")
        out.append({
            "src": src, "dst": dst, "kind": kind, "weight": found.weight, "files": len(found.files),
            "exact": found.exact, "package": found.package,
            "test_only": found.all_test if dependency else bool(found.files) and found.files == found.test_files,
            "packages": sorted(found.packages),
            "consumer_note": boundaries[src]["note_id"], "provider_note": boundaries[dst]["note_id"],
            "consumer_commit": boundaries[src]["commit"], "provider_commit": boundaries[dst]["commit"],
            "samples": [{"file": f, "line": line, "name": n} for f, line, n in sorted(found.samples)[:MAX_SAMPLES]],
        })
    return {"edges": out, "ambiguous": ambiguous, "unmatched_declared": unmatched}
