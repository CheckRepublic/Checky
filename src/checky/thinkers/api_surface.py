"""Read HTTP routes from Java annotations and API descriptions."""

import json
import re
from collections import Counter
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


def _literal(node: Node | None) -> str | None:
    if node is None:
        return None
    if node.type == "string_literal":
        raw = _text(node)
        if not raw.startswith('"""'):
            value = _JAVA_ESCAPE.sub(_unescape, raw[1:-1])
            # Combine surrogate escapes into their Unicode character.
            return value.encode("utf-16", "surrogatepass").decode("utf-16", errors="replace")
    if node.type == "parenthesized_expression":
        return _literal(next(iter(_children(node)), None))
    if node.type == "binary_expression" and _text(node.child_by_field_name("operator")) == "+":
        left = _literal(node.child_by_field_name("left"))
        right = _literal(node.child_by_field_name("right"))
        if left is not None and right is not None:
            return left + right
    return None


def _paths(args: dict[str, Node]) -> list[tuple[str, bool]]:
    paths = []
    for node in _items(args.get("path", args.get("value"))):
        value = _literal(node)
        paths.append((_text(node), True) if value is None else (value, False))
    return paths or [("", False)]


def _join(prefix: tuple[str, bool], suffix: tuple[str, bool]) -> tuple[str, bool]:
    base, base_unresolved = prefix
    path, path_unresolved = suffix
    if base_unresolved or path_unresolved:
        expressions = [value if unresolved else json.dumps(value, ensure_ascii=False)
                       for value, unresolved in (prefix, suffix) if value or unresolved]
        return " + ".join(expressions), True
    if base.strip("/") and path:
        return "/" + base.strip("/") + "/" + path.lstrip("/"), False
    return "/" + (base or path).lstrip("/"), False


def _routes(method: Node, class_annotations: dict[str, Node]):
    annotations = _annotations(method)
    for name, node in annotations.items():
        if name in _SPRING:
            verbs = [_SPRING[name]]
        elif name == "RequestMapping":
            args = _arguments(node)
            verbs = [_text(item).rsplit(".", 1)[-1] for item in _items(args.get("method"))]
            verbs = [verb for verb in verbs if verb in _HTTP] or ["ANY"]
        elif name in _JAX_RS:
            yield name, class_annotations.get("Path"), annotations.get("Path"), node
            continue
        else:
            continue
        for verb in verbs:
            yield verb, class_annotations.get("RequestMapping"), node, node


def _java_endpoints(container: Node, file: dict[str, Any]):
    for declaration in _children(container):
        if declaration.type not in _TYPES:
            continue
        body = declaration.child_by_field_name("body")
        if body is None:
            continue
        class_annotations = _annotations(declaration)
        for method in body.named_children:
            if method.type != "method_declaration":
                continue
            handler = _text(method.child_by_field_name("name"))
            for verb, parent, local, annotation in _routes(method, class_annotations):
                for prefix, suffix in product(_paths(_arguments(parent)), _paths(_arguments(local))):
                    path, unresolved = _join(prefix, suffix)
                    endpoint = {"method": verb, "path": path, "file": file["path"],
                                "line": annotation.start_point.row + 1, "handler": handler,
                                "module": file["module"], "source": "annotation"}
                    if unresolved:
                        endpoint["unresolved_path"] = True
                    yield endpoint
        yield from _java_endpoints(body, file)


def _may_have_routes(blob: bytes) -> bool:
    return (b"Mapping(" in blob or b"@Path" in blob or b"Mapping\n" in blob
            or ((b"Mapping" in blob or b"Path" in blob) and _ROUTE_MARKER.search(blob) is not None))


class ApiSurface(Thinker):
    id = "api.surface"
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
        for file in files:
            if file["language"] != "java" or file["role"] != "production":
                continue
            blob = ctx.git.read_blob(file["blob"])
            if _may_have_routes(blob):
                endpoints.extend(_java_endpoints(parser.parse(blob).root_node, file))

        modules = {file["path"]: file["module"] for file in files}
        specs = [n for n in ctx.inputs("api.spec") if n.payload["commit"] == ctx.frame.commit]
        for spec in specs:
            file = spec.payload["path"]
            for endpoint in ctx.attachment(spec)["endpoints"]:
                endpoints.append({"method": endpoint["method"].upper(), "path": endpoint["path"], "file": file,
                                  "line": endpoint.get("line") or (spec.locator or {}).get("start"),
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
