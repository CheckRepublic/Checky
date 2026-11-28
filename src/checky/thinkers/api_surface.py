"""Read HTTP routes from Java annotations and API descriptions."""

import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from functools import cache
from itertools import product
from typing import Any

import tree_sitter_java
from tree_sitter import Language, Node, Parser

from checky.board.model import subject
from checky.runner.manifest import RunContext, Thinker, needs, optional

_SPRING = {f"{verb.title()}Mapping": verb for verb in ("GET", "POST", "PUT", "DELETE", "PATCH")}
_JAX_RS = {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD"}
_HTTP = _JAX_RS | {"OPTIONS", "TRACE"}
_TYPES = {"class_declaration", "interface_declaration", "record_declaration", "enum_declaration"}
_ANNOTATIONS = {"annotation", "marker_annotation"}
_ROUTE_MARKER = re.compile(rb"@(?:[\w$.]+\.)?(?:Path|(?:Request|Get|Post|Put|Delete|Patch)Mapping)\b")
_JAVA_ESCAPE = re.compile(r"\\(u+[0-9a-fA-F]{4}|[0-3][0-7]{0,2}|[4-7][0-7]?|[btnfrs\\\"'])")
_JAVA_ESCAPES = dict(zip("btnfrs\\\"'", "\b\t\n\f\r \\\"'", strict=True))


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8", errors="replace") if node is not None else ""


def _children(node: Node) -> list[Node]:
    return [child for child in node.named_children if not child.is_extra]


def _annotations(node: Node) -> dict[str, Node]:
    modifiers = next((n for n in node.named_children if n.type == "modifiers"), None)
    if modifiers is None:
        return {}
    return {_text(n.child_by_field_name("name")).rsplit(".", 1)[-1]: n
            for n in modifiers.named_children if n.type in _ANNOTATIONS}


def _arguments(annotation: Node | None) -> dict[str, Node]:
    if annotation is None:
        return {}
    args = annotation.child_by_field_name("arguments")
    if args is None:
        return {}
    result = {}
    for child in _children(args):
        if child.type == "element_value_pair":
            result[_text(child.child_by_field_name("key"))] = child.child_by_field_name("value")
        else:
            result["value"] = child
    return result


def _items(node: Node | None) -> list[Node]:
    if node is None:
        return []
    return _children(node) if node.type == "element_value_array_initializer" else [node]


def _unescape(match: re.Match) -> str:
    code = match[1]
    if code.startswith("u"):
        return chr(int(code.lstrip("u"), 16))
    if code.isdigit():
        return chr(int(code, 8))
    return _JAVA_ESCAPES[code]


def _literal(node: Node | None, resolve: Callable[[str], str | None] | None = None) -> str | None:
    if node is None:
        return None
    if node.type == "string_literal":
        raw = _text(node)
        if not raw.startswith('"""'):
            value = _JAVA_ESCAPE.sub(_unescape, raw[1:-1])
            # Combine surrogate escapes into their Unicode character.
            return value.encode("utf-16", "surrogatepass").decode("utf-16", errors="replace")
    if resolve is not None and node.type in {"identifier", "field_access"}:
        return resolve("".join(_text(node).split()))
    if node.type == "parenthesized_expression":
        return _literal(next(iter(_children(node)), None), resolve)
    if node.type == "binary_expression" and _text(node.child_by_field_name("operator")) == "+":
        left = _literal(node.child_by_field_name("left"), resolve)
        right = _literal(node.child_by_field_name("right"), resolve)
        if left is not None and right is not None:
            return left + right
    return None


def _constant_fields(body: Node) -> dict[str, Node]:
    fields = {}
    for field in _children(body):
        if field.type != "field_declaration" or _text(field.child_by_field_name("type")) not in {"String", "java.lang.String"}:
            continue
        modifiers = next((n for n in field.named_children if n.type == "modifiers"), None)
        if modifiers is None or not {"static", "final"}.issubset(n.type for n in modifiers.children):
            continue
        for decl in field.children_by_field_name("declarator"):
            value = decl.child_by_field_name("value")
            if value is not None:
                fields[_text(decl.child_by_field_name("name"))] = value
    return fields


def _constant_resolver(declaration: Node, body: Node, external: Callable[[str], str | None]) -> Callable[[str], str | None]:
    owner = _text(declaration.child_by_field_name("name"))
    fields = _constant_fields(body)

    def resolve(reference: str, seen: frozenset[str] = frozenset()) -> str | None:
        name = reference.removeprefix(f"{owner}.")
        if name not in fields:
            return external(reference)
        if name in seen:
            return None
        return _literal(fields[name], lambda other: resolve(other, seen | {name}))

    return resolve


def _top_level_types(root: Node) -> dict[str, tuple[Node, Node]]:
    types = {}
    for declaration in _children(root):
        if declaration.type in _TYPES and (body := declaration.child_by_field_name("body")) is not None:
            types[_text(declaration.child_by_field_name("name"))] = (declaration, body)
    return types


def _scope(root: Node) -> tuple[str, dict[str, str]]:
    package = ""
    imports = {}
    for entry in _children(root):
        if entry.type == "package_declaration":
            package = _text(next(iter(_children(entry)), None))
        elif entry.type == "import_declaration" and not any(n.type in {"static", "asterisk"} for n in entry.children):
            name = _text(next(iter(_children(entry)), None))
            imports[name.rsplit(".", 1)[-1]] = name
    return package, imports


def _file_resolver(root: Node, external_class: Callable[[str], Callable[[str], str | None] | None]):
    package, imports = _scope(root)
    local_classes = _top_level_types(root)

    @cache
    def local_class(owner: str) -> Callable[[str], str | None] | None:
        declaration = local_classes.get(owner)
        return _constant_resolver(*declaration, lambda _ref: None) if declaration else None

    def resolve(reference: str) -> str | None:
        owner, dot, member = reference.rpartition(".")
        if not dot:
            return None
        qualified = owner if "." in owner else imports.get(owner, f"{package}.{owner}" if package else owner)
        local_owner = qualified.removeprefix(f"{package}.") if package else qualified
        constants = local_class(local_owner) or external_class(qualified)
        return constants(member) if constants is not None else None

    return resolve


def _paths(args: dict[str, Node], resolve: Callable[[str], str | None]) -> list[tuple[str, bool]]:
    paths = []
    for node in _items(args.get("path", args.get("value"))):
        value = _literal(node, resolve)
        paths.append((_text(node), True) if value is None else (value, False))
    return paths or [("", False)]


def _join(prefix: tuple[str, bool], suffix: tuple[str, bool]) -> tuple[str, bool]:
    base, base_unresolved = prefix
    path, path_unresolved = suffix
    if base_unresolved or path_unresolved:
        expressions = [value if unresolved else json.dumps(value, ensure_ascii=False)
                       for value, unresolved in (prefix, suffix) if value or unresolved]
        return " + ".join(expressions), True
    normalized = base.strip("/")
    if normalized and path:
        return "/" + normalized + "/" + path.lstrip("/"), False
    return "/" + (base if normalized else path).lstrip("/"), False


def _request_methods(mapping: Node | None) -> set[str]:
    return {_text(item).rsplit(".", 1)[-1] for item in _items(_arguments(mapping).get("method"))} & _HTTP


def _routes(method: Node, class_annotations: dict[str, Node]):
    annotations = _annotations(method)
    controller = class_annotations.get("RequestMapping")
    controller_methods = _request_methods(controller)
    for name, node in annotations.items():
        if name in _SPRING:
            verbs = controller_methods | {_SPRING[name]}
        elif name == "RequestMapping":
            verbs = controller_methods | _request_methods(node)
        elif name in _JAX_RS:
            yield name, class_annotations.get("Path"), annotations.get("Path"), node
            continue
        else:
            continue
        for verb in sorted(verbs) or ["ANY"]:
            yield verb, controller, node, node


def _java_endpoints(container: Node, file: dict[str, Any], resolve_outer: Callable[[str], str | None]):
    for declaration in _children(container):
        if declaration.type not in _TYPES:
            continue
        body = declaration.child_by_field_name("body")
        if body is None:
            continue
        class_annotations = _annotations(declaration)
        resolve = _constant_resolver(declaration, body, resolve_outer)
        for method in body.named_children:
            if method.type != "method_declaration":
                continue
            handler = _text(method.child_by_field_name("name"))
            for verb, parent, local, annotation in _routes(method, class_annotations):
                for prefix, suffix in product(_paths(_arguments(parent), resolve), _paths(_arguments(local), resolve)):
                    path, unresolved = _join(prefix, suffix)
                    endpoint = {"method": verb, "path": path, "file": file["path"],
                                "line": annotation.start_point.row + 1, "handler": handler,
                                "module": file["module"], "source": "annotation"}
                    if unresolved:
                        endpoint["unresolved_path"] = True
                    yield endpoint
        yield from _java_endpoints(body, file, resolve)


def _may_have_routes(blob: bytes) -> bool:
    return (b"Mapping(" in blob or b"@Path" in blob or b"Mapping\n" in blob
            or ((b"Mapping" in blob or b"Path" in blob) and _ROUTE_MARKER.search(blob) is not None))


class ApiSurface(Thinker):
    id = "api.surface"
    version = "1.3.0"
    stage = 3
    consumes = needs("repo.snapshot") + optional("api.spec")
    produces = ("api.surface",)

    def run(self, ctx: RunContext) -> None:
        snapshot = ctx.one("repo.snapshot")
        if snapshot is None:
            return
        files = ctx.attachment(snapshot)["files"]
        parser = Parser(Language(tree_sitter_java.language()))
        endpoints = []
        java_files = [f for f in files if f["language"] == "java" and f["role"] == "production"]
        by_name = defaultdict(list)
        for file in java_files:
            by_name[file["path"].rsplit("/", 1)[-1]].append(file)

        @cache
        def external_class(qualified: str) -> Callable[[str], str | None] | None:
            package, _, owner = qualified.rpartition(".")
            path = qualified.replace(".", "/") + ".java"
            candidates = [f for f in by_name[owner + ".java"]
                          if f["path"] == path or f["path"].endswith("/" + path)]
            if len(candidates) != 1:
                return None
            root = parser.parse(ctx.git.read_blob(candidates[0]["blob"])).root_node
            if _scope(root)[0] != package:
                return None
            declaration = _top_level_types(root).get(owner)
            return _constant_resolver(*declaration, lambda _ref: None) if declaration else None

        for file in java_files:
            blob = ctx.git.read_blob(file["blob"])
            if not _may_have_routes(blob):
                continue
            root = parser.parse(blob).root_node
            endpoints.extend(_java_endpoints(root, file, _file_resolver(root, external_class)))

        modules = {file["path"]: file["module"] for file in files}
        specs = [n for n in ctx.inputs("api.spec") if n.payload["commit"] == ctx.frame.commit]
        for spec in specs:
            file = spec.payload["path"]
            for endpoint in ctx.attachment(spec)["endpoints"]:
                endpoints.append({"method": endpoint["method"].upper(), "path": endpoint["path"], "file": file,
                                  "line": endpoint.get("line"),
                                  "handler": endpoint.get("operation_id") or "",
                                  "module": modules.get(file), "source": "spec"})

        endpoints.sort(key=lambda e: (e["path"], e["method"], e["file"], e["line"] or 0, e["handler"]))
        ctx.emit(ctx.note(
            "api.surface",
            f"This snapshot exposes {len(endpoints)} HTTP endpoint entries.",
            [subject("repo", ctx.repo.name)],
            {"commit": ctx.frame.commit, "endpoints": len(endpoints),
             "by_module": dict(sorted(Counter(e["module"] or "" for e in endpoints).items())),
             "by_source": dict(sorted(Counter(e["source"] for e in endpoints).items()))},
            attachment={"endpoints": endpoints},
        ), sources=[snapshot, *specs])
