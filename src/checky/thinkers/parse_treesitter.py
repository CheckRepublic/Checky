"""parse.treesitter: imports, types and functions of every source file of a snapshot.

Reads production and test files of the configured languages (Java, TypeScript, Go, PHP). Generated
and other files are skipped. Everything comes from tree-sitter queries, so the tree is
walked in C and Python only sees the captured nodes.

Numbers, as this thinker defines them:
- loc: lines that are not blank (comments count).
- complexity of a function: 1 + decision points inside it (if, loops, catch, ternary, case,
  ``&&``, ``||``, and ``??`` in TypeScript and PHP; in Go a case of a switch or a select; in PHP also
  ``elseif``, an arm of ``match``, ``and``, ``or``). A decision point belongs to the innermost function.
- complexity of a file: number of functions + all decision points in the file.
- line of an import: the line where the statement starts. A Java import that is split across
  lines also carries ``lines``, the line of each name segment, so the resolver can cite the
  line that names the type. A Java import whose type no code of the file names while a comment
  does (a Javadoc link) carries ``comment_only``: the resolver writes no edge for it.
- refs (Java only): capitalised names used as a type, as the target of a static call or field
  access, in a method reference or as an annotation, each with the first line. The resolver
  needs them for access inside a package, which has no import.

A file with syntax errors is still read (tree-sitter recovers) and counted in ``syntax_errors``.
``failed`` counts files that could not be read or parsed at all.

Speed: blobs are parsed in a process pool that lives for a round, each worker with its own Git reader. A blob is
parsed once per program run, also when two snapshots share it (``_CACHE``, keyed by the blob
hash, so the result depends on the content only). See docs/adr/0031.
"""

from __future__ import annotations

import atexit
import multiprocessing
import os
import re
from typing import Any

import tree_sitter_go
import tree_sitter_java
import tree_sitter_php
import tree_sitter_typescript
from tree_sitter import Language, Parser, Query, QueryCursor

from checky.board.model import subject
from checky.gitrepo import GitRepo
from checky.runner.manifest import RunContext, Thinker, own

POOL_MIN_BLOBS = 400  # below this the pool costs more than it saves
CHUNK = 100

JAVA_QUERY = """
(package_declaration [(scoped_identifier) (identifier)] @package)
(import_declaration) @import
[(class_declaration name: (identifier) @type)
 (interface_declaration name: (identifier) @type)
 (enum_declaration name: (identifier) @type)
 (record_declaration name: (identifier) @type)
 (annotation_type_declaration name: (identifier) @type)]
[(method_declaration name: (identifier) @function)
 (constructor_declaration name: (identifier) @function)
 (compact_constructor_declaration name: (identifier) @function)]
[(if_statement) (for_statement) (enhanced_for_statement) (while_statement) (do_statement)
 (catch_clause) (ternary_expression)] @decision
(switch_label "case") @decision
(binary_expression operator: ["&&" "||"]) @decision
(type_identifier) @ref
(type_parameter (type_identifier) @tparam)
(scoped_type_identifier (_) (type_identifier) @qualified)
(method_invocation object: (identifier) @ref)
(field_access object: (identifier) @ref)
(method_reference . (identifier) @ref)
(marker_annotation name: (identifier) @ref)
(annotation name: (identifier) @ref)
(marker_annotation name: (scoped_identifier scope: (identifier) @ref))
(annotation name: (scoped_identifier scope: (identifier) @ref))
[(line_comment) (block_comment)] @comment
"""

TYPESCRIPT_QUERY = """
(import_statement source: (string) @import)
(export_statement source: (string) @export)
(call_expression function: (import) arguments: (arguments . (string) @dynamic))
[(class_declaration name: (type_identifier) @type)
 (abstract_class_declaration name: (type_identifier) @type)
 (interface_declaration name: (type_identifier) @type)
 (enum_declaration name: (identifier) @type)
 (type_alias_declaration name: (type_identifier) @type)]
[(function_declaration name: (identifier) @function)
 (generator_function_declaration name: (identifier) @function)
 (method_definition name: (_) @function)
 (variable_declarator name: (identifier) @function value: [(arrow_function) (function_expression)])
 (public_field_definition name: (property_identifier) @function value: [(arrow_function) (function_expression)])]
[(if_statement) (for_statement) (for_in_statement) (while_statement) (do_statement)
 (catch_clause) (ternary_expression) (switch_case)] @decision
(binary_expression operator: ["&&" "||" "??"]) @decision
"""

GO_QUERY = """
(package_clause (package_identifier) @package)
(import_spec) @import
(type_spec name: (type_identifier) @type)
[(function_declaration name: (identifier) @function)
 (method_declaration name: (field_identifier) @function)]
[(if_statement) (for_statement) (expression_case) (type_case) (communication_case)] @decision
(binary_expression operator: ["&&" "||"]) @decision
(source_file [(const_declaration (const_spec name: (identifier) @name))
              (var_declaration (var_spec name: (identifier) @name))
              (function_declaration name: (identifier) @name)
              (type_declaration (type_spec name: (type_identifier) @name))])
(selector_expression operand: (identifier) field: (field_identifier)) @qualified
(qualified_type) @qualified
(type_identifier) @ref
(call_expression function: (identifier) @ref)
"""

PHP_QUERY = """
(namespace_definition name: (namespace_name) @package)
(namespace_use_declaration) @import
[(class_declaration name: (name) @type)
 (interface_declaration name: (name) @type)
 (trait_declaration name: (name) @type)
 (enum_declaration name: (name) @type)]
[(function_definition name: (name) @function)
 (method_declaration name: (name) @function)]
[(if_statement) (else_if_clause) (for_statement) (foreach_statement) (while_statement) (do_statement)
 (catch_clause) (conditional_expression) (case_statement) (match_conditional_expression)] @decision
(binary_expression operator: ["&&" "||" "and" "or" "??"]) @decision
[(named_type (name) @ref)
 (base_clause (name) @ref)
 (class_interface_clause (name) @ref)
 (use_declaration (name) @ref)
 (attribute (name) @ref)
 (object_creation_expression (name) @ref)
 (scoped_call_expression scope: (name) @ref)
 (class_constant_access_expression . (name) @ref)
 (scoped_property_access_expression scope: (name) @ref)]
(qualified_name) @qualified
"""

TYPE_KINDS = {
    "class_declaration": "class", "abstract_class_declaration": "class", "interface_declaration": "interface",
    "enum_declaration": "enum", "record_declaration": "record", "annotation_type_declaration": "annotation",
    "type_alias_declaration": "type", "trait_declaration": "trait", "type_spec": "type",
}

_WORD = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_ENGINES: dict[str, tuple[Parser, QueryCursor]] = {}
_CACHE: dict[tuple[str, str], dict[str, Any] | None] = {}  # (grammar, blob) -> symbols, None when it failed
_WORKER_GIT: GitRepo | None = None
_POOL: tuple[str, Any] | None = None  # (path of the clone, pool)


def grammar_of(path: str) -> str | None:
    suffix = path.rsplit(".", 1)[-1].lower()
    return {"java": "java", "ts": "typescript", "tsx": "tsx", "go": "go", "php": "php"}.get(suffix)


def _engine(grammar: str) -> tuple[Parser, QueryCursor]:
    if grammar not in _ENGINES:
        if grammar == "java":
            language, source = Language(tree_sitter_java.language()), JAVA_QUERY
        elif grammar == "go":
            language, source = Language(tree_sitter_go.language()), GO_QUERY
        elif grammar == "php":
            language, source = Language(tree_sitter_php.language_php()), PHP_QUERY
        elif grammar == "tsx":
            language, source = Language(tree_sitter_typescript.language_tsx()), TYPESCRIPT_QUERY
        else:
            language, source = Language(tree_sitter_typescript.language_typescript()), TYPESCRIPT_QUERY
        _ENGINES[grammar] = (Parser(language), QueryCursor(Query(language, source)))
    return _ENGINES[grammar]


def parse_source(grammar: str, data: bytes) -> dict[str, Any]:
    """The symbols of one file. Pure: the same bytes give the same result."""
    parser, cursor = _engine(grammar)
    tree = parser.parse(data)
    captures = cursor.captures(tree.root_node)
    java = grammar == "java"

    def line(node: Any) -> int:
        return node.start_point[0] + 1

    types = []
    for name in sorted(captures.get("type", []), key=lambda n: n.start_byte):
        decl = name.parent
        types.append({"name": name.text.decode("utf-8", "replace"), "kind": TYPE_KINDS.get(decl.type, "type"),
                      "start": line(decl), "end": decl.end_point[0] + 1, "_span": (decl.start_byte, decl.end_byte)})
    _qualify(types)

    spans = []
    functions = []
    for name in sorted(captures.get("function", []), key=lambda n: n.start_byte):
        decl = name.parent
        spans.append((decl.start_byte, decl.end_byte))
        functions.append({"name": name.text.decode("utf-8", "replace"), "start": line(decl),
                          "end": decl.end_point[0] + 1, "complexity": 1})
    decisions = sorted(n.start_byte for n in captures.get("decision", []))
    _count_decisions(spans, functions, decisions)

    imports: list[dict[str, Any]] = []
    package = ""
    refs: dict[str, int] = {}
    if java:
        for node in captures.get("package", []):
            package = "".join(node.text.decode("utf-8", "replace").split())
        for node in captures.get("import", []):
            imports.append(_java_import(node.text.decode("utf-8", "replace"), line(node)))
        qualified = {n.start_byte for n in captures.get("qualified", [])}
        # A type parameter such as <Item> is no reference to a class Item. It hides the name only inside
        # the class or method that declares it (the parent of its type_parameters list).
        type_params: list[tuple[str, int, int]] = []
        for node in captures.get("tparam", []):
            scope = node.parent.parent.parent if node.parent and node.parent.parent else None
            if scope is not None:
                type_params.append((node.text.decode("utf-8", "replace"), scope.start_byte, scope.end_byte))
        for node in captures.get("ref", []):
            start = node.start_byte
            if not 65 <= data[start] <= 90 or start in qualified:  # A-Z, and not the tail of "a.b.Name"
                continue
            name = data[start:node.end_byte].decode("utf-8", "replace")
            if any(name == bound and begin <= start < end for bound, begin, end in type_params):
                continue
            row = node.start_point[0] + 1
            if name not in refs or row < refs[name]:
                refs[name] = row
        if not tree.root_node.has_error:  # a syntax error may hide a use
            _mark_comment_only(imports, refs, captures.get("comment", []), data, captures.get("import", []))
    elif grammar == "go":
        return _go_symbols(captures, data, types, functions, len(decisions), tree.root_node.has_error)
    elif grammar == "php":
        package, imports, refs = _php_names(captures)
    else:
        for kind in ("import", "export", "dynamic"):
            for node in captures.get(kind, []):
                spec = node.text.decode("utf-8", "replace")[1:-1]
                imports.append({"name": spec, "line": line(node), "static": False, "wildcard": False, "kind": kind})
    imports.sort(key=lambda i: (i["line"], i["name"]))

    return {
        "package": package,
        "loc": sum(1 for row in data.splitlines() if row.strip()),
        "complexity": len(functions) + len(decisions),
        "imports": imports,
        "types": types,
        "functions": functions,
        "refs": [{"name": name, "line": refs[name]} for name in sorted(refs)],
        "syntax_error": tree.root_node.has_error,
    }


def _text(node: Any) -> str:
    return node.text.decode("utf-8", "replace")


def _go_symbols(captures: dict[str, list[Any]], data: bytes, types: list[dict[str, Any]],
                functions: list[dict[str, Any]], decisions: int, broken: bool) -> dict[str, Any]:
    """The symbols of a Go file. An import names a package, which is a folder, so the resolver needs more
    than the import to find a file: ``names`` are the names the file declares for its package, and ``refs``
    are the names it uses, "alias.Name" for a name of an imported package and "Name" for one of its own."""
    package = _text(captures["package"][0]) if captures.get("package") else ""
    imports = []
    for spec in captures.get("import", []):
        alias = spec.child_by_field_name("name")
        imports.append({"name": _text(spec.child_by_field_name("path")).strip('"`'), "line": spec.start_point[0] + 1,
                        "static": False, "wildcard": False, "alias": _text(alias) if alias is not None else None})
    refs: dict[str, int] = {}
    for kind in ("qualified", "ref"):
        for node in captures.get(kind, []):
            if kind == "ref" and node.parent.type == "qualified_type":
                continue  # the type of "pkg.Type" is no name of this package
            name = "".join(_text(node).split())
            row = node.start_point[0] + 1
            if name not in refs or row < refs[name]:
                refs[name] = row
    return {
        "package": package,
        "loc": sum(1 for row in data.splitlines() if row.strip()),
        "complexity": len(functions) + decisions,
        "imports": sorted(imports, key=lambda i: (i["line"], i["name"])),
        "types": types,
        "functions": functions,
        "refs": [{"name": name, "line": refs[name]} for name in sorted(refs)],
        "names": sorted({_text(node) for node in captures.get("name", [])}),
        "syntax_error": broken,
    }


def _php_names(captures: dict[str, list[Any]]) -> tuple[str, list[dict[str, Any]], dict[str, int]]:
    """Namespace, imports and refs of a PHP file, with "." in place of the backslash, so that a PHP name
    reads like a Java one for the resolver. A name written in full in code is an import of its own.
    shortcut: `use function` and `use const` are left out, and require and include are not read.
    Upgrade when a repository without namespaces shows too few edges."""
    dotted = lambda node: ".".join(part for part in "".join(_text(node).split()).split("\\") if part)  # noqa: E731
    package = dotted(captures["package"][0]) if captures.get("package") else ""
    imports: list[dict[str, Any]] = []
    inside: list[tuple[int, int]] = []
    for use in captures.get("import", []):
        inside.append((use.start_byte, use.end_byte))
        if any(child.type in ("function", "const") for child in use.children):
            continue
        prefix = next((dotted(c) for c in use.named_children if c.type == "namespace_name"), "")
        clauses = [c for c in use.named_children if c.type == "namespace_use_clause"]
        for group in (c for c in use.named_children if c.type == "namespace_use_group"):
            clauses += [c for c in group.named_children if c.type == "namespace_use_clause"]
        for clause in clauses:
            if any(child.type in ("function", "const") for child in clause.children):
                continue
            name = dotted(clause.named_children[0])
            imports.append({"name": f"{prefix}.{name}" if prefix else name, "line": clause.start_point[0] + 1,
                            "static": False, "wildcard": False})
    for node in captures.get("qualified", []):
        if any(start <= node.start_byte < end for start, end in inside):
            continue
        absolute = _text(node).lstrip().startswith("\\")
        name = dotted(node)
        # shortcut: a relative name counts from the namespace, not from an alias of a use clause
        imports.append({"name": name if absolute or not package else f"{package}.{name}",
                        "line": node.start_point[0] + 1, "static": False, "wildcard": False})
    refs: dict[str, int] = {}
    for node in captures.get("ref", []):
        name, row = _text(node), node.start_point[0] + 1
        if name[:1].isupper() and (name not in refs or row < refs[name]):
            refs[name] = row
    return package, imports, refs


def _mark_comment_only(imports: list[dict[str, Any]], refs: dict[str, int], comments: list[Any], data: bytes,
                       statements: list[Any]) -> None:
    """Mark an import whose type no code of the file names while a comment does: a Javadoc link.
    Such an import is no dependency. A static import names a member and a lower-case name is not
    among the refs, so both stay unmarked, and so does a dead import that no comment names.
    Code that writes the type with its full name uses it, although no ref holds the name: the refs
    leave out the tail of a qualified name. Such an import stays unmarked too."""
    open_imports = [imp for imp in imports if not imp["static"] and not imp["wildcard"]
                    and (simple := imp["name"].rsplit(".", 1)[-1])[:1].isupper() and simple not in refs]
    if not open_imports:
        return
    words = {m.group(0) for node in comments for m in _WORD.finditer(node.text.decode("utf-8", "replace"))}
    named = [imp for imp in open_imports if imp["name"].rsplit(".", 1)[-1] in words]
    if not named:
        return
    code = _blanked(data, [*comments, *statements])
    for imp in named:
        full = r"\s*\.\s*".join(re.escape(part) for part in imp["name"].split("."))
        if not re.search(rf"(?<![\w$.]){full}(?![\w$])", code):
            imp["comment_only"] = True


def _blanked(data: bytes, nodes: list[Any]) -> str:
    """The source with the given nodes replaced by spaces: what is left when comments and imports are gone."""
    text = bytearray(data)
    for node in nodes:
        text[node.start_byte:node.end_byte] = b" " * (node.end_byte - node.start_byte)
    return text.decode("utf-8", "replace")


def _java_import(text: str, line: int) -> dict[str, Any]:
    """``import static a.b.C.member;`` -> name "a.b.C.member", static. ``import a.b.*;`` -> name "a.b", wildcard."""
    body = text.strip().removeprefix("import").rstrip(";").strip()
    static = body.startswith("static") and body[6:7].isspace()
    if static:
        body = body[6:]
    name = "".join(body.split())
    wildcard = name.endswith(".*")
    entry = {"name": name[:-2] if wildcard else name, "line": line, "static": static, "wildcard": wildcard}
    if "\n" in text.strip():
        segments = [m for m in _WORD.finditer(text) if m.group(0) not in ("import", "static")]
        entry["lines"] = [line + text.count("\n", 0, m.start()) for m in segments]
    return entry


def _qualify(types: list[dict[str, Any]]) -> None:
    """Add ``qualified``: the name with the enclosing types in front (``Outer.Inner``)."""
    open_types: list[dict[str, Any]] = []
    for item in types:  # sorted by start
        start, _end = item["_span"]
        while open_types and open_types[-1]["_span"][1] <= start:
            open_types.pop()
        item["qualified"] = f"{open_types[-1]['qualified']}.{item['name']}" if open_types else item["name"]
        open_types.append(item)
    for item in types:
        del item["_span"]


def _count_decisions(spans: list[tuple[int, int]], functions: list[dict[str, Any]], decisions: list[int]) -> None:
    """Add every decision point to the innermost function that contains it."""
    open_functions: list[int] = []
    nxt = 0
    for position in decisions:
        while nxt < len(spans) and spans[nxt][0] <= position:
            while open_functions and spans[open_functions[-1]][1] <= spans[nxt][0]:
                open_functions.pop()
            open_functions.append(nxt)
            nxt += 1
        while open_functions and spans[open_functions[-1]][1] <= position:
            open_functions.pop()
        if open_functions:
            functions[open_functions[-1]]["complexity"] += 1


# ---- the pool ----

def _open_worker(repo_path: str) -> None:
    global _WORKER_GIT
    _WORKER_GIT = GitRepo(repo_path)


def _parse_chunk(chunk: list[tuple[str, str]]) -> list[tuple[str, str, dict[str, Any] | None]]:
    assert _WORKER_GIT is not None
    return [(grammar, blob, _parse_blob(_WORKER_GIT, grammar, blob)) for grammar, blob in chunk]


def _parse_blob(git: GitRepo, grammar: str, blob: str) -> dict[str, Any] | None:
    try:
        return parse_source(grammar, git.read_blob(blob))
    except Exception:  # one unreadable file must not stop the snapshot
        return None


def parse_blobs(git: GitRepo, todo: list[tuple[str, str]]) -> None:
    """Fill the cache for (grammar, blob) pairs that are not in it yet."""
    todo = sorted({key for key in todo if key not in _CACHE})
    if len(todo) < POOL_MIN_BLOBS:
        for grammar, blob in todo:
            _CACHE[(grammar, blob)] = _parse_blob(git, grammar, blob)
        return
    chunks = [todo[i:i + CHUNK] for i in range(0, len(todo), CHUNK)]
    try:
        for result in _pool(str(git.path)).imap_unordered(_parse_chunk, chunks):
            for grammar, blob, symbols in result:
                _CACHE[(grammar, blob)] = symbols
    except BaseException:
        # A time limit or an interrupt leaves the rest of the chunks queued in the workers. The next snapshot
        # would wait behind work whose results nobody reads, so it starts with a new pool.
        close_pool()
        raise


def _pool(repo_path: str) -> Any:
    """The worker pool of this process for one clone. It is kept between snapshots: a cold run over Kafka
    started a pool for 14 of its 29 snapshots, and starting and ending them took longer than the parsing."""
    global _POOL
    if _POOL is not None and _POOL[0] != repo_path:
        close_pool()
    if _POOL is None:
        workers = max(1, min(os.cpu_count() or 2, 12))
        pool = multiprocessing.get_context("spawn").Pool(workers, initializer=_open_worker, initargs=(repo_path,))
        _POOL = (repo_path, pool)
    return _POOL[1]


def close_pool() -> None:
    """End the workers. Called after a round, so `checky watch` holds no idle processes between rounds."""
    global _POOL
    if _POOL is not None:
        _POOL[1].terminate()
        _POOL[1].join()
        _POOL = None


atexit.register(close_pool)


class ParseTreesitter(Thinker):
    id = "parse.treesitter"
    version = "1.2.0"  # 1.2: Go and PHP. 1.1: an import that only a comment uses
    type = "deterministic"
    level = 1
    stage = 1
    frame = "snapshot"
    detail = "all"
    consumes = own("repo.snapshot")
    produces = ("code.symbols",)

    def after_round(self) -> None:
        close_pool()

    def run(self, ctx: RunContext) -> None:
        snapshot = next((n for n in ctx.inputs("repo.snapshot") if n.payload["commit"] == ctx.frame.commit), None)
        if snapshot is None:
            return
        wanted = []
        for entry in ctx.attachment(snapshot)["files"]:
            grammar = grammar_of(entry["path"])
            if entry["language"] and grammar and entry["role"] in ("production", "test"):
                wanted.append((entry, grammar))
        parse_blobs(ctx.git, [(grammar, entry["blob"]) for entry, grammar in wanted])

        files: dict[str, dict[str, Any]] = {}
        by_language: dict[str, dict[str, int]] = {}
        by_role: dict[str, dict[str, int]] = {}
        failed: list[str] = []
        with_errors: list[str] = []
        for entry, grammar in wanted:
            cached = _CACHE[(grammar, entry["blob"])]
            if cached is None:
                failed.append(entry["path"])
                continue
            symbols = {"language": entry["language"], **cached}
            if symbols.pop("syntax_error"):
                with_errors.append(entry["path"])
            files[entry["path"]] = symbols
            for bucket, key in ((by_language, entry["language"]), (by_role, entry["role"])):
                stats = bucket.setdefault(key, {"files": 0, "loc": 0, "functions": 0, "types": 0})
                stats["files"] += 1
                stats["loc"] += symbols["loc"]
                stats["functions"] += len(symbols["functions"])
                stats["types"] += len(symbols["types"])
        for path in failed[:20]:
            ctx.reject("file", "could not be read or parsed", "code.symbols", path)
        payload = {"commit": ctx.frame.commit, "files": len(wanted), "parsed": len(files), "failed": len(failed),
                   "by_language": dict(sorted(by_language.items())), "by_role": dict(sorted(by_role.items())),
                   "syntax_errors": len(with_errors), "syntax_error_files": with_errors[:50]}
        parts = ", ".join(f"{s['files']} {language}" for language, s in sorted(by_language.items()))
        summary = (f"Symbols of {ctx.repo.name} at {ctx.frame.label}: {len(files)} of {len(wanted)} files parsed "
                   f"({parts or 'none'}), {len(failed)} failed, "
                   f"{sum(s['loc'] for s in by_language.values())} lines, "
                   f"{sum(s['functions'] for s in by_language.values())} functions")
        ctx.emit(ctx.note("code.symbols", summary, [subject("repo", ctx.repo.name)], payload,
                          attachment={"files": files}), sources=[snapshot])
        ctx.log(summary)
