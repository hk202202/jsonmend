"""Public ``mend`` entry point."""

from __future__ import annotations

from typing import Any, Optional

from jsonmend.repair import extract_and_repair
from jsonmend.result import MendError, Result
from jsonmend.validate import validate


def mend(text: str, schema: Optional[dict[str, Any]] = None) -> Result:
    """Repair ``text`` and, when ``schema`` is given, validate the result.

    ``text`` is the raw model output. ``schema`` is a JSON Schema subset
    (see :func:`jsonmend.validate`). The returned :class:`Result` always
    carries the recovered value when parsing succeeded, including when
    validation failed.
    """

    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if schema is not None and not isinstance(schema, dict):
        raise TypeError("schema must be a dict or None")

    found = extract_and_repair(text, schema)
    if found is None:
        return Result(
            value=None,
            repairs=[],
            errors=[MendError("$", "could not extract JSON", "parse")],
            ok=False,
        )
    value, repairs = found
    errors = validate(value, schema) if schema is not None else []
    return Result(value=value, repairs=repairs, errors=errors, ok=not errors)
