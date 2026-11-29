"""A small JSON Schema subset.

Supported keywords: ``type``, ``required``, ``properties``, ``items``,
``enum``, ``minimum``, ``maximum``, ``minLength``, ``maxLength``,
``minItems``, ``maxItems``, and ``additionalProperties``.
"""

from __future__ import annotations

import json
import re
from typing import Any

from jsonmend.result import MendError

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def validate(value: Any, schema: dict[str, Any], path: str = "$") -> list[MendError]:
    """Return validation errors for ``value`` against a schema subset.

    An empty list means the value is valid. Error paths point at the failing
    location, including missing required properties.
    """

    if not isinstance(schema, dict):
        raise TypeError("schema must be a dict")
    return _validate(value, schema, path)


def _validate(value: Any, schema: dict[str, Any], path: str) -> list[MendError]:
    errors: list[MendError] = []

    if "type" in schema and not _type_matches(value, schema["type"]):
        expected = _format_type(schema["type"])
        errors.append(
            MendError(
                path,
                f"expected type {expected}, got {describe_type(value)}",
                "type",
            )
        )
        return errors

    if "enum" in schema and not _in_enum(value, schema["enum"]):
        errors.append(
            MendError(
                path,
                f"value {value!r} is not one of {list(schema['enum'])!r}",
                "enum",
            )
        )

    if _is_number(value):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(
                MendError(
                    path,
                    f"value {value} is less than minimum {schema['minimum']}",
                    "minimum",
                )
            )
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(
                MendError(
                    path,
                    f"value {value} is greater than maximum {schema['maximum']}",
                    "maximum",
                )
            )

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(
                MendError(
                    path,
                    f"length {len(value)} is less than minLength {schema['minLength']}",
                    "minLength",
                )
            )
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(
                MendError(
                    path,
                    f"length {len(value)} is greater than maxLength {schema['maxLength']}",
                    "maxLength",
                )
            )

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(
                MendError(
                    path,
                    f"item count {len(value)} is less than minItems {schema['minItems']}",
                    "minItems",
                )
            )
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(
                MendError(
                    path,
                    f"item count {len(value)} is greater than maxItems {schema['maxItems']}",
                    "maxItems",
                )
            )
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                errors.extend(_validate(item, items, f"{path}[{index}]"))

    if isinstance(value, dict):
        required = schema.get("required") or []
        for key in required:
            if isinstance(key, str) and key not in value:
                errors.append(
                    MendError(
                        _property_path(path, key),
                        f"missing required property {key!r}",
                        "required",
                    )
                )
        properties = schema.get("properties") or {}
        if not isinstance(properties, dict):
            properties = {}
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            child = _property_path(path, key)
            if key in properties and isinstance(properties[key], dict):
                errors.extend(_validate(item, properties[key], child))
            elif key not in properties:
                if additional is False:
                    errors.append(
                        MendError(
                            child,
                            f"additional property {key!r} is not allowed",
                            "additionalProperties",
                        )
                    )
                elif isinstance(additional, dict):
                    errors.extend(_validate(item, additional, child))

    return errors


def describe_type(value: Any) -> str:
    """Return the JSON type name of a Python value."""

    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def _format_type(expected: Any) -> str:
    if isinstance(expected, str):
        return expected
    if isinstance(expected, list):
        names = [str(item) for item in expected]
        if not names:
            return "(none)"
        if len(names) == 1:
            return names[0]
        return ", ".join(names[:-1]) + " or " + names[-1]
    return str(expected)


def _type_matches(value: Any, expected: Any) -> bool:
    if isinstance(expected, list):
        return any(_type_matches(value, item) for item in expected)
    if not isinstance(expected, str):
        return False
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return _is_number(value)
    return False


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _in_enum(value: Any, options: Any) -> bool:
    if not isinstance(options, list):
        return False
    return any(_enum_equal(value, option) for option in options)


def _enum_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    return left == right


def _property_path(path: str, key: str) -> str:
    if _IDENT.fullmatch(key):
        return f"{path}.{key}"
    return f"{path}[{json.dumps(key, ensure_ascii=False)}]"
