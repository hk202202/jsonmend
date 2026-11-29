"""Result types returned by jsonmend."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class MendError:
    """One parse or validation failure.

    ``path`` is a JSONPath-like location (``$``, ``$.user.name``, ``$.tags[0]``).
    ``keyword`` is the rule that failed (``parse``, ``type``, ``required``, ...).
    """

    path: str
    message: str
    keyword: str

    def to_dict(self) -> dict[str, str]:
        return {"path": self.path, "message": self.message, "keyword": self.keyword}


@dataclass
class Result:
    """Outcome of :func:`jsonmend.mend`.

    ``value`` is the recovered Python object. It is ``None`` both when the
    JSON value is null and when nothing could be parsed; check ``ok`` and
    ``errors`` to tell those apart. ``repairs`` lists the repair ids that
    were applied, in the order they were recorded. ``errors`` is empty when
    the value parsed and satisfies the schema.
    """

    value: Any = None
    repairs: list[str] = field(default_factory=list)
    errors: list[MendError] = field(default_factory=list)
    ok: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "value": self.value,
            "repairs": list(self.repairs),
            "errors": [error.to_dict() for error in self.errors],
        }
