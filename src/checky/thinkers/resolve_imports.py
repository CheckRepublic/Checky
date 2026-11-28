"""resolve.imports: from the imports of every file to a graph of files and modules.

An edge is written only when the target file is known. Nothing is guessed. Each reference
of a file falls into one class:

- resolved: an import that names one file of the repo (flag 0 on the edge).
- heuristic: the target is found through a rule that can be wrong (flag 1): a Java wildcard
  import or access inside a package (both through the type names the file uses), and a
  TypeScript import that lands on an index file, where the real target is behind a re-export.
- external: the import names nothing in the repo (a library).
- comment_only: Java only. The import names a file of the repo, but only a comment of the
  importing file uses the name (a Javadoc link). It is no dependency and gets no edge.
- excluded: TypeScript only. The target is a file of the repo that is not analysed source
  (generated code, an asset, a file outside the source roots).
- unresolved: the import points into the repo, but no file was found: a Java import into a
  package that has files in the repo (often generated code), a wildcard import of such a
  package with no matching use, several candidate files that cannot be told apart, or a
  TypeScript relative or alias import without a file.

resolution rate = (resolved + heuristic) / (resolved + heuristic + unresolved).

Java: an index of fully qualified type names (package + type, nested types included) gives
the file. Static imports lose the member. The package of an import is the part before the
first capitalised segment. Code never resolves from production to a test file. Fully
qualified names inside the code, reflection and Spring injection by name are out of scope.

TypeScript: relative paths, the ``paths`` aliases and ``baseUrl`` of the tsconfig at the
snapshot commit (``extends`` is not followed), then the extensions .ts, .tsx, .d.ts and
/index.ts. A bare package name is external. Re-exports and dynamic ``import()`` count as imports.

PHP: the parser writes a PHP name with dots, and the Java rules apply. A ``use`` names a type, a group
and a name written in full count too, and a name without a ``use`` is looked up in the namespace of the
file (heuristic). A name without a namespace that no file declares is built into PHP: external.
``use function``, ``use const``, ``require`` and ``include`` are not read, and a relative name counts
from the namespace, not from an alias.

Go: an import names a package, which is a folder below the module path of a go.mod. The edge goes to
the file of that folder that declares the name the code uses ("alias.Name"), to every file when build
variants declare it more than once, and for a blank import to the files with an ``init`` function. An
import of a folder of the repo whose names are used only through methods and fields is unresolved. A
used name that another file of the own folder declares is a heuristic edge.

The module, role and TypeScript settings come from the module.map note. See docs/adr/0032 and 0305.
"""

from __future__ import annotations

import json
import posixpath
import re
from typing import Any

from checky.board.model import Note, subject
from checky.config import RepoConfig
from checky.runner.manifest import RunContext, Thinker, needs

MAX_SAMPLES = 5
MAX_EXAMPLES = 25
TS_SUFFIXES = (".ts", ".tsx", ".d.ts", "/index.ts", "/index.tsx")

_LAYOUTS: dict[str, RepoConfig] = {}  # module.map note id -> matcher, kept so compiled patterns stay valid


def layout_of(module_map: Note) -> RepoConfig:
    if module_map.id not in _LAYOUTS:
        p = module_map.payload
        _LAYOUTS[module_map.id] = RepoConfig(
            name="module.map", path="", modules=p["patterns"], source_roots=p.get("source_roots", []),
            languages=p.get("languages", ["java"]), exclude=p.get("exclude", []), generated=p.get("generated", []),
            test_patterns=p.get("test_patterns", []))
    return _LAYOUTS[module_map.id]


def compiler_options(tsconfig_text: str) -> dict[str, Any]:
    """The compilerOptions of a tsconfig file. Raises ValueError when the file is not JSON."""
    options = json.loads(strip_json_comments(tsconfig_text)).get("compilerOptions", {})
    return options if isinstance(options, dict) else {}


def strip_json_comments(text: str) -> str:
    """JSON with ``//`` and ``/* */`` comments and trailing commas, as tsconfig files allow."""
    out: list[str] = []
    i, n, in_string = 0, len(text), False
    while i < n:
        ch = text[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 1
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
            out.append(ch)
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
            continue
        else:
            out.append(ch)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


class Counts:
    def __init__(self) -> None:
        self.by_language: dict[str, dict[str, int]] = {}
        self.examples: list[dict[str, Any]] = []
        self.ambiguous = 0

    def add(self, language: str, what: str, file: str = "", line: int = 0, name: str = "") -> None:
        stats = self.by_language.setdefault(
            language, {"resolved": 0, "heuristic": 0, "external": 0, "excluded": 0, "unresolved": 0})
        stats[what] = stats.get(what, 0) + 1  # comment_only is listed only where it occurs
        if what == "unresolved" and len(self.examples) < MAX_EXAMPLES:
            self.examples.append({"file": file, "line": line, "name": name})

    def result(self) -> dict[str, Any]:
        total = {"resolved": 0, "heuristic": 0, "external": 0, "excluded": 0, "unresolved": 0}
        for stats in self.by_language.values():
            for key, value in stats.items():
                total[key] = total.get(key, 0) + value
            stats["rate"] = _rate(stats)
        return {**total, "rate": _rate(total), "ambiguous": self.ambiguous,
                "by_language": dict(sorted(self.by_language.items())), "unresolved_examples": self.examples}


def _rate(stats: dict[str, int]) -> float:
    found = stats["resolved"] + stats["heuristic"]
    return round(found / (found + stats["unresolved"]), 4) if found + stats["unresolved"] else 1.0


class Graph:
    """Collects file edges. One edge per pair of files: the surest one, then the first line."""

    def __init__(self) -> None:
        self.edges: dict[tuple[str, str], tuple[int, int]] = {}  # (src, dst) -> (flag, line)

    def add(self, src: str, dst: str, line: int, flag: int) -> None:
        if src == dst:
            return
        key = (src, dst)
        if key not in self.edges or (flag, line) < self.edges[key]:
            self.edges[key] = (flag, line)


class JavaResolver:
    language = "java"

    def __init__(self, files: dict[str, dict[str, Any]], role: dict[str, str], module: dict[str, str | None]):
        self.files = {p: s for p, s in files.items() if s["language"] == self.language}
        self.role, self.module = role, module
        self.types: dict[str, list[str]] = {}  # fully qualified type name -> files
        self.packages: dict[str, dict[str, list[str]]] = {}  # package -> top-level type name -> files
        for path in sorted(self.files):
            symbols = self.files[path]
            package = symbols["package"]
            names = self.packages.setdefault(package, {})
            for item in symbols["types"]:
                qualified = item.get("qualified", item["name"])
                self.types.setdefault(f"{package}.{qualified}" if package else qualified, []).append(path)
                if "." not in qualified:
                    names.setdefault(item["name"], []).append(path)

    def pick(self, candidates: list[str], src: str) -> str | None:
        """One file out of several with the same type name: same module first, then production.
        Production code never resolves to a test file. None when the choice stays open."""
        if self.role[src] == "production":
            candidates = [c for c in candidates if self.role[c] == "production"]
        if len(candidates) > 1:
            same = [c for c in candidates if self.module[c] == self.module[src]]
            candidates = same or candidates
        if len(candidates) > 1:
            production = [c for c in candidates if self.role[c] == "production"]
            candidates = production or candidates
        return candidates[0] if len(candidates) == 1 else None

    def type_file(self, name: str) -> tuple[list[str], int] | None:
        """Files of the type an import names, and the number of segments that name the type.
        Segments are cut from the right: a static import ends with a member, and a nested type
        lives in the file of its outer type."""
        parts = name.split(".")
        for end in range(len(parts), 0, -1):
            found = self.types.get(".".join(parts[:end]))
            if found:
                return found, end
        return None

    def in_repo_package(self, name: str) -> bool:
        parts = name.split(".")
        cut = next((i for i, part in enumerate(parts) if part[:1].isupper()), len(parts) - 1)
        return ".".join(parts[:cut]) in self.packages

    def resolve(self, graph: Graph, counts: Counts) -> None:
        for src in sorted(self.files):
            symbols = self.files[src]
            package = symbols["package"]
            own_package = self.packages.get(package, {})
            refs = {r["name"]: r["line"] for r in symbols["refs"]}
            shadowed = {t["name"] for t in symbols["types"]}
            wildcards = []
            for imp in symbols["imports"]:
                name, line = imp["name"], imp["line"]
                if imp["wildcard"] and not imp["static"] and name not in self.types:
                    wildcards.append(imp)
                    continue
                if not imp["wildcard"]:
                    shadowed.add(name.rsplit(".", 1)[-1])
                found = self.type_file(name)
                if found:
                    if imp.get("comment_only"):
                        counts.add("java", "comment_only")
                        continue
                    candidates, segments = found
                    if "lines" in imp and segments <= len(imp["lines"]):  # a split import: the line of the type name
                        line = imp["lines"][segments - 1]
                    self._edge(graph, counts, src, candidates, line, 0, "resolved", name)
                else:
                    self._miss(counts, src, line, name)
            # access inside the package: a used type name that no import explains
            for name in sorted(refs):
                if name in shadowed or name not in own_package:
                    continue
                candidates = [c for c in own_package[name] if c != src]
                if self.role[src] == "production":
                    candidates = [c for c in candidates if self.role[c] == "production"]
                if candidates:
                    self._edge(graph, counts, src, candidates, refs[name], 1, "heuristic", f"{package}.{name}")
            for imp in wildcards:
                name, line = imp["name"], imp["line"]
                names = self.packages.get(name)
                if names is None:
                    counts.add(self.language, "external")
                    continue
                hit = False
                for used in sorted(refs):
                    if used in shadowed or used in own_package or used not in names:
                        continue
                    target = self.pick(names[used], src)
                    if target:
                        graph.add(src, target, line, 1)
                        hit = True
                counts.add(self.language, "heuristic" if hit else "unresolved", src, line, f"{name}.*")

    def _edge(self, graph: Graph, counts: Counts, src: str, candidates: list[str], line: int, flag: int,
              what: str, name: str) -> None:
        if candidates == [src]:
            return  # a file that names itself
        target = self.pick(candidates, src)
        if target is None:
            # an open choice needs more than one file. None left: production code names a type of test code
            production = self.role[src] == "production"
            left = [c for c in candidates if self.role[c] == "production"] if production else candidates
            if len(left) > 1:
                counts.ambiguous += 1
            counts.add(self.language, "unresolved", src, line, name)
            return
        graph.add(src, target, line, flag)
        counts.add(self.language, what)

    def _miss(self, counts: Counts, src: str, line: int, name: str) -> None:
        if self.in_repo_package(name):
            counts.add(self.language, "unresolved", src, line, name)
        else:
            counts.add(self.language, "external")


class PhpResolver(JavaResolver):
    """PHP reads like Java once the parser wrote its names with dots: a `use` names a type, the type index
    gives the file, and a name without a `use` is looked up in the namespace of the file."""

    language = "php"

    def in_repo_package(self, name: str) -> bool:
        # A PHP namespace starts with a capital like a class, so the Java rule (cut at the first capital) fails.
        # The namespace of the type must be one of the repo: a library can share the first segment
        # (Composer\Pcre next to Composer\Util).
        # A name without a namespace that no file declares is built into PHP (\Exception, \count).
        namespace = name.rpartition(".")[0]
        return bool(namespace) and namespace in self.packages


class GoResolver:
    """An import of Go names a package, and a package is a folder. The file is the one that declares the
    name the importing file uses ("alias.Name"). Names of the own package need no import: a used name that
    another file of the folder declares is a heuristic edge, as in Java."""

    def __init__(self, files: dict[str, dict[str, Any]], role: dict[str, str], modules: dict[str, str]):
        """``modules`` maps the module path of every go.mod to its folder ("" for the repo root)."""
        self.files = {p: s for p, s in files.items() if s["language"] == "go"}
        self.role = role
        self.modules = sorted(modules.items(), key=lambda m: (-len(m[0]), m[0]))
        self.declared: dict[str, dict[str, list[str]]] = {}  # folder -> name -> files that declare it
        self.package: dict[str, str] = {}  # folder -> the package name its production files state
        for path in sorted(self.files):
            folder = posixpath.dirname(path)
            for name in self.files[path].get("names", []):
                self.declared.setdefault(folder, {}).setdefault(name, []).append(path)
            if role[path] == "production" or folder not in self.package:
                self.package[folder] = self.files[path]["package"].removesuffix("_test")

    def folder_of(self, name: str) -> str | None:
        """The folder of an import path inside the repo, or None for a library."""
        for module, root in self.modules:
            if name == module or name.startswith(module + "/"):
                folder = posixpath.normpath(posixpath.join(root, name[len(module):].lstrip("/")))
                return "" if folder == "." else folder
        return None

    def targets(self, folder: str, name: str, src: str) -> list[str]:
        found = [p for p in self.declared.get(folder, {}).get(name, []) if p != src]
        if self.role[src] == "production":  # production code never resolves to a test file
            found = [p for p in found if self.role[p] == "production"]
        return found

    def resolve(self, graph: Graph, counts: Counts) -> None:
        for src in sorted(self.files):
            symbols = self.files[src]
            refs = {r["name"]: r["line"] for r in symbols["refs"]}
            for imp in symbols["imports"]:
                folder = self.folder_of(imp["name"])
                if folder is None or folder not in self.declared:
                    counts.add("go", "external" if folder is None else "unresolved", src, imp["line"], imp["name"])
                    continue
                alias = imp["alias"] or self.package.get(folder) or posixpath.basename(folder)
                hit = False
                if alias == "_":  # imported for its side effects: these are the init functions of the package
                    for target in self.targets(folder, "init", src):
                        graph.add(src, target, imp["line"], 0)
                        hit = True
                for ref in sorted(refs):
                    head, _, name = ref.partition(".")
                    if not name or head != alias:
                        continue
                    for target in self.targets(folder, name, src):
                        graph.add(src, target, refs[ref], 0)
                        hit = True
                # a dot import, or only methods and fields are used: the folder is known, the file is not
                counts.add("go", "resolved" if hit else "unresolved", src, imp["line"], imp["name"])
            own = posixpath.dirname(src)
            for ref in sorted(refs):
                if "." not in ref:
                    for target in self.targets(own, ref, src):
                        graph.add(src, target, refs[ref], 1)
                        counts.add("go", "heuristic")


class TypeScriptResolver:
    def __init__(self, files: dict[str, dict[str, Any]], tree: set[str], settings: dict[str, Any],
                 options: dict[str, Any]):
        """``settings`` is the typescript part of the module map, ``options`` the compilerOptions of the tsconfig."""
        self.files = {p: s for p, s in files.items() if s["language"] == "typescript"}
        self.tree = tree
        self.base_url: str | None = None
        self.aliases: list[tuple[str, str, bool, list[str]]] = []  # prefix, suffix, has star, targets
        config_dir = posixpath.dirname(settings.get("tsconfig") or "")
        if options.get("baseUrl") is not None:
            self.base_url = posixpath.normpath(posixpath.join(config_dir, options["baseUrl"]))
        root = self.base_url if self.base_url is not None else posixpath.normpath(config_dir or ".")
        for pattern, targets in (options.get("paths") or {}).items():
            self._alias(pattern, [posixpath.normpath(posixpath.join(root, t)) for t in targets])
        self.by_hand: set[tuple[str, str, bool]] = set()
        for pattern, target in (settings.get("aliases") or {}).items():  # stated by hand, relative to the repo root
            self._alias(pattern, [posixpath.normpath(t) for t in ([target] if isinstance(target, str) else target)])
            prefix, star, suffix = pattern.partition("*")
            self.by_hand.add((prefix, suffix, bool(star)))
        self.aliases.sort(key=lambda a: (-len(a[0]), a[0]))

    def _alias(self, pattern: str, targets: list[str]) -> None:
        prefix, star, suffix = pattern.partition("*")
        self.aliases = [a for a in self.aliases if (a[0], a[1], a[2]) != (prefix, suffix, bool(star))]
        self.aliases.append((prefix, suffix, bool(star), targets))

    def probe(self, base: str) -> tuple[str, str, bool] | None:
        """(class, path, through an index file) for a path without extension, or None."""
        base = base.removeprefix("./")
        candidates = [(base, False)] + [(base + suffix, suffix.startswith("/index")) for suffix in TS_SUFFIXES]
        if base.endswith(".js"):
            candidates.append((base[:-3] + ".ts", False))
        for path, index in candidates:
            if path in self.files:
                return "resolved", path, index
        for path, _index in candidates:
            if path in self.tree:
                return "excluded", path, False
        return None

    def lookup(self, src: str, spec: str) -> tuple[str, str, bool]:
        if spec.startswith(".") and (spec in (".", "..") or spec.startswith(("./", "../"))):
            found = self.probe(posixpath.normpath(posixpath.join(posixpath.dirname(src), spec)))
            return found or ("unresolved", "", False)
        for prefix, suffix, star, targets in self.aliases:
            if star:
                if not (spec.startswith(prefix) and spec.endswith(suffix) and len(spec) >= len(prefix) + len(suffix)):
                    continue
                middle = spec[len(prefix):len(spec) - len(suffix)]
            elif spec != prefix:
                continue
            else:
                middle = ""
            for target in targets:
                found = self.probe(target.replace("*", middle))
                if found:
                    # an alias written by hand is not read from the build: its edges count as heuristic
                    return (found[0], found[1], True) if (prefix, suffix, star) in self.by_hand else found
            return "unresolved", "", False
        if self.base_url is not None:
            found = self.probe(posixpath.normpath(posixpath.join(self.base_url, spec)))
            if found:
                return found
        return "external", "", False

    def resolve(self, graph: Graph, counts: Counts) -> None:
        for src in sorted(self.files):
            for imp in self.files[src]["imports"]:
                what, target, index = self.lookup(src, imp["name"])
                if what == "resolved":
                    graph.add(src, target, imp["line"], 1 if index else 0)
                    what = "heuristic" if index else "resolved"
                counts.add("typescript", what, src, imp["line"], imp["name"])


class ResolveImports(Thinker):
    id = "resolve.imports"
    version = "1.2.0"  # 1.2: Go and PHP. 1.1: an import that only a comment uses
    type = "deterministic"
    level = 1
    stage = 1
    frame = "snapshot"
    detail = "all"
    consumes = needs("code.symbols", "module.map")
    produces = ("code.dependency_graph",)

    def _compiler_options(self, ctx: RunContext, settings: dict[str, Any], tree: set[str]) -> dict[str, Any]:
        path = settings.get("tsconfig")
        if not path or path not in tree:
            return {}
        try:
            return compiler_options(ctx.read_file(path))
        except ValueError as err:  # the aliases are lost, the imports through them show up as unresolved
            ctx.reject("tsconfig", f"{path} could not be read: {err}", "code.dependency_graph", path)
            return {}

    @staticmethod
    def _go_modules(ctx: RunContext) -> dict[str, str]:
        """Module path -> folder, from every go.mod of the snapshot."""
        modules = {}
        for entry in ctx.git.ls_tree(ctx.frame.commit):
            if posixpath.basename(entry.path) == "go.mod":
                stated = re.search(r"^module\s+(\S+)", ctx.read_file(entry.path), re.M)
                if stated:
                    modules[stated.group(1).strip('"')] = posixpath.dirname(entry.path)
        return modules

    def run(self, ctx: RunContext) -> None:
        symbols_note = ctx.one("code.symbols")
        module_map = ctx.inputs("module.map")[-1]
        if symbols_note is None:
            return
        files: dict[str, dict[str, Any]] = ctx.attachment(symbols_note)["files"]
        layout = layout_of(module_map)
        paths = sorted(files)
        role = {p: layout.role_of(p) for p in paths}
        placed = {p: layout.module_of(p) for p in paths}
        module = {p: placed[p][0] for p in paths}

        graph, counts = Graph(), Counts()
        JavaResolver(files, role, module).resolve(graph, counts)
        languages = {s["language"] for s in files.values()}
        if "php" in languages:
            PhpResolver(files, role, module).resolve(graph, counts)
        if "go" in languages:
            GoResolver(files, role, self._go_modules(ctx)).resolve(graph, counts)
        if any(s["language"] == "typescript" for s in files.values()):
            settings = module_map.payload.get("typescript") or {}
            tree = {entry.path for entry in ctx.git.ls_tree(ctx.frame.commit)}
            TypeScriptResolver(files, tree, settings, self._compiler_options(ctx, settings, tree)).resolve(graph, counts)

        index = {p: i for i, p in enumerate(paths)}
        module_names = sorted({m for m in module.values() if m})
        module_index = {m: i for i, m in enumerate(module_names)}
        production: list[list[int]] = []
        test: list[list[int]] = []
        for (src, dst), (flag, line) in sorted(graph.edges.items()):
            edge = [index[src], index[dst], line, flag]
            (production if role[src] == "production" and role[dst] == "production" else test).append(edge)

        nodes: dict[str, dict[str, Any]] = {}
        for path in paths:
            if module[path] and role[path] == "production":
                node = nodes.setdefault(module[path], {"name": module[path], "group": placed[path][1], "files": 0, "loc": 0})
                node["files"] += 1
                node["loc"] += files[path]["loc"]
        between: dict[tuple[str, str], list[tuple[int, str, str, int]]] = {}
        for src_i, dst_i, line, flag in production:
            src, dst = paths[src_i], paths[dst_i]
            if module[src] and module[dst] and module[src] != module[dst]:
                between.setdefault((module[src], module[dst]), []).append((flag, src, dst, line))
        module_edges = [
            {"src": a, "dst": b, "weight": len(found),
             "samples": [{"src_file": s, "dst_file": d, "line": line, "heuristic": bool(flag)}
                         for flag, s, d, line in sorted(found)[:MAX_SAMPLES]]}
            for (a, b), found in sorted(between.items())
        ]
        resolution = counts.result()
        payload = {"commit": ctx.frame.commit, "modules": [nodes[m] for m in sorted(nodes)],
                   "module_edges": module_edges, "resolution": resolution,
                   "file_edges": len(production), "test_edges": len(test),
                   "unmapped_production_files": sum(1 for p in paths if role[p] == "production" and not module[p])}
        attachment = {"files": paths, "file_module": [module_index[module[p]] if module[p] else -1 for p in paths],
                      "file_test": [0 if role[p] == "production" else 1 for p in paths],
                      "modules": module_names, "edges": production, "test_edges": test}
        summary = (f"Dependency graph of {ctx.repo.name} at {ctx.frame.label}: {len(nodes)} modules, "
                   f"{len(module_edges)} module edges, {len(production)} file edges, "
                   f"resolution rate {resolution['rate'] * 100:.1f}%")
        ctx.emit(ctx.note("code.dependency_graph", summary, [subject("repo", ctx.repo.name)], payload,
                          attachment=attachment), sources=[symbols_note, module_map])
        ctx.log(summary)
