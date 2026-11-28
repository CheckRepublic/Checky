"""A small JSON Schema check for model answers.

It covers the keywords the note schemas use: type, enum, const, properties, required,
additionalProperties, items, minItems, maxItems, minimum, maximum, minLength, maxLength,
anyOf, oneOf, allOf and local ``$ref``. Unknown keywords are ignored.
"""

from __future__ import annotations

from typing import Any

_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,), "array": (list,), "string": (str,), "boolean": (bool,), "null": (type(None),),
    "integer": (int,), "number": (int, float),
}


def validate(value: Any, schema: dict[str, Any], root: dict[str, Any] | None = None, path: str = "$") -> str | None:
    """The first problem of ``value`` against ``schema`` as a short sentence, or None when it fits."""
    root = schema if root is None else root
    if "$ref" in schema:
        target: Any = root
        for part in schema["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        return validate(value, target, root, path)
    if "const" in schema and value != schema["const"]:
        return f"{path} must be {schema['const']!r}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{path} must be one of {schema['enum']!r}"
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, name) for name in names):
            return f"{path} must be of type {' or '.join(names)}"
    for key in ("anyOf", "oneOf"):
        if key in schema and all(validate(value, option, root, path) for option in schema[key]):
            return f"{path} matches none of the allowed forms"
    for option in schema.get("allOf", []):
        if problem := validate(value, option, root, path):
            return problem
    if isinstance(value, dict):
        return _check_object(value, schema, root, path)
    if isinstance(value, list):
        return _check_array(value, schema, root, path)
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            return f"{path} is shorter than {schema['minLength']} characters"
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            return f"{path} is longer than {schema['maxLength']} characters"
    elif isinstance(value, int | float) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            return f"{path} is below {schema['minimum']}"
        if "maximum" in schema and value > schema["maximum"]:
            return f"{path} is above {schema['maximum']}"
    return None


def _is_type(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return name == "boolean"
    if name == "integer" and isinstance(value, float):
        return value.is_integer()
    return isinstance(value, _TYPES.get(name, ()))


def _check_object(value: dict[str, Any], schema: dict[str, Any], root: dict[str, Any], path: str) -> str | None:
    properties = schema.get("properties", {})
    for key in schema.get("required", []):
        if key not in value:
            return f"{path}.{key} is missing"
    extra = schema.get("additionalProperties", True)
    for key in sorted(value):
        if key in properties:
            problem = validate(value[key], properties[key], root, f"{path}.{key}")
        elif extra is False:
            problem = f"{path}.{key} is not allowed"
        elif isinstance(extra, dict):
            problem = validate(value[key], extra, root, f"{path}.{key}")
        else:
            problem = None
        if problem:
            return problem
    return None


def _check_array(value: list[Any], schema: dict[str, Any], root: dict[str, Any], path: str) -> str | None:
    if len(value) < schema.get("minItems", 0):
        return f"{path} has fewer than {schema['minItems']} items"
    if "maxItems" in schema and len(value) > schema["maxItems"]:
        return f"{path} has more than {schema['maxItems']} items"
    if isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            if problem := validate(item, schema["items"], root, f"{path}[{index}]"):
                return problem
    return None
