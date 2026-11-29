"""Extract JSON from messy LLM text and repair common breakage.

Selection, when several values are present:

1. Prefer a value that satisfies ``schema``, when one was given.
2. Prefer a value that was fully closed (not truncated).
3. Prefer the longer source span.
4. Prefer a value taken from a markdown code fence.
5. Prefer an object or array over a scalar.
6. Prefer the earlier value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional

_FENCE_RE = re.compile(
    r"```[ \t]*([A-Za-z0-9_+-]*)[ \t]*\r?\n?(.*?)```",
    re.DOTALL,
)

_JSON_LITERALS = {"true": True, "false": False, "null": None}
_PYTHON_LITERALS = {"True": True, "False": False, "None": None}

_DOUBLE_OPEN = {'"', "\u201c", "\u201e"}
_SINGLE_OPEN = {"'", "\u2018", "\u201a"}
_DOUBLE_CLOSE = {'"', "\u201d"}
_SINGLE_CLOSE = {"'", "\u2018", "\u2019", "\u201a"}
_SMART = {"\u201c", "\u201d", "\u2018", "\u2019", "\u201e", "\u201a"}
_ESCAPES = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "b": "\b",
    "f": "\f",
    '"': '"',
    "'": "'",
    "\\": "\\",
    "/": "/",
}


class _ParseAbort(Exception):
    """The text at this position is not a JSON value."""


@dataclass
class _Candidate:
    value: Any
    repairs: list[str]
    truncated: bool
    content_start: int
    content_end: int
    cover_start: int
    cover_end: int
    from_fence: bool
    schema_ok: Optional[bool] = None

    @property
    def consumed(self) -> int:
        return self.content_end - self.content_start


class _Parser:
    def __init__(self, text: str, limit: Optional[int] = None) -> None:
        self.s = text
        self.n = len(text) if limit is None else max(0, min(limit, len(text)))
        self.i = 0
        self.repairs: list[str] = []
        self.truncated = False

    def _at_ellipsis(self) -> bool:
        return self.i + 3 <= self.n and self.s.startswith("...", self.i)

    def note(self, name: str) -> None:
        if name not in self.repairs:
            self.repairs.append(name)

    def mark_truncated(self) -> None:
        self.truncated = True
        self.note("truncated")

    def eof(self) -> bool:
        return self.i >= self.n

    def peek(self) -> str:
        if self.i >= self.n:
            return ""
        return self.s[self.i]

    def skip(self) -> None:
        s = self.s
        n = self.n
        while self.i < n:
            c = s[self.i]
            if c in " \t\r\n":
                self.i += 1
                continue
            if c == "/" and self.i + 1 < n and s[self.i + 1] == "/":
                self.note("comments")
                self.i += 2
                while self.i < n and s[self.i] not in "\r\n":
                    self.i += 1
                continue
            if c == "/" and self.i + 1 < n and s[self.i + 1] == "*":
                self.note("comments")
                self.i += 2
                closed = False
                while self.i < n:
                    if s[self.i] == "*" and self.i + 1 < n and s[self.i + 1] == "/":
                        self.i += 2
                        closed = True
                        break
                    self.i += 1
                if not closed:
                    self.mark_truncated()
                continue
            if c == "#":
                self.note("comments")
                self.i += 1
                while self.i < n and s[self.i] not in "\r\n":
                    self.i += 1
                continue
            break

    def parse_value(self, *, top: bool) -> Any:
        self.skip()
        if self.eof():
            self.mark_truncated()
            return None
        c = self.peek()
        if c == "{":
            try:
                return self.parse_object()
            except _ParseAbort:
                if top:
                    raise
                self.mark_truncated()
                return None
        if c == "[":
            return self.parse_array()
        if c in _DOUBLE_OPEN or c in _SINGLE_OPEN:
            return self.parse_string()
        if c == "-" or c.isdigit():
            return self.parse_number()
        if c == "." and self._at_ellipsis():
            self.mark_truncated()
            self.i += 3
            return None
        return self.parse_word(top=top)

    def parse_object(self) -> dict[str, Any]:
        self.i += 1
        obj: dict[str, Any] = {}
        while True:
            self.skip()
            if self.eof():
                self.mark_truncated()
                return obj
            c = self.peek()
            if c == "}":
                self.i += 1
                return obj
            if c == "]":
                self.mark_truncated()
                return obj
            if c == ",":
                self.i += 1
                self.note("trailing_commas")
                continue
            if c == "." and self._at_ellipsis():
                self._consume_ellipsis("}")
                return obj
            key_start = self.i
            try:
                key = self.parse_key()
            except _ParseAbort:
                if not obj:
                    raise
                self.mark_truncated()
                return obj
            self.skip()
            if self.peek() != ":":
                # `{not json}` has no key/value pairs. A bare `{` at end of
                # input is still a truncated object and is handled above.
                if not obj:
                    raise _ParseAbort()
                if self.eof():
                    self.mark_truncated()
                    return obj
                if self.peek() == "}":
                    self.i += 1
                    return obj
                if self.peek() in "],":
                    self.mark_truncated()
                    return obj
                self.i = key_start
                self.mark_truncated()
                return obj
            self.i += 1
            obj[key] = self.parse_value(top=False)
            self.skip()
            if self.eof():
                self.mark_truncated()
                return obj
            if self.peek() == ",":
                self.i += 1
                self.skip()
                if self.eof() or self.peek() in "}]":
                    self.note("trailing_commas")
                continue
            if self.peek() == "}":
                self.i += 1
                return obj
            if self.peek() == "]":
                self.mark_truncated()
                return obj
            self.note("missing_commas")

    def parse_array(self) -> list[Any]:
        self.i += 1
        arr: list[Any] = []
        while True:
            self.skip()
            if self.eof():
                self.mark_truncated()
                return arr
            c = self.peek()
            if c == "]":
                self.i += 1
                return arr
            if c == "}":
                self.mark_truncated()
                return arr
            if c == ",":
                self.i += 1
                self.note("trailing_commas")
                continue
            if c == "." and self._at_ellipsis():
                self._consume_ellipsis("]")
                return arr
            arr.append(self.parse_value(top=False))
            self.skip()
            if self.eof():
                self.mark_truncated()
                return arr
            if self.peek() == ",":
                self.i += 1
                self.skip()
                if self.eof() or self.peek() in "]}":
                    self.note("trailing_commas")
                continue
            if self.peek() == "]":
                self.i += 1
                return arr
            if self.peek() == "}":
                self.mark_truncated()
                return arr
            self.note("missing_commas")

    def _consume_ellipsis(self, closer: str) -> None:
        self.mark_truncated()
        self.i += 3
        self.skip()
        if self.peek() == closer:
            self.i += 1

    def parse_key(self) -> str:
        self.skip()
        if self.eof():
            self.mark_truncated()
            return ""
        c = self.peek()
        if c in _DOUBLE_OPEN or c in _SINGLE_OPEN:
            text = self.parse_string()
            if not isinstance(text, str):
                return str(text)
            return text
        start = self.i
        while self.i < self.n and self.s[self.i] not in " \t\r\n,{}[]:":
            self.i += 1
        if self.i == start:
            raise _ParseAbort()
        self.note("unquoted_keys")
        return self.s[start : self.i]

    def parse_string(self) -> str:
        opener = self.peek()
        single = opener in _SINGLE_OPEN
        if opener in _SMART:
            self.note("smart_quotes")
        if single:
            self.note("single_quotes")
        self.i += 1
        chars: list[str] = []
        closed = False
        saw_newline = False
        while not self.eof():
            c = self.peek()
            if c == "\\":
                self.i += 1
                if self.eof():
                    self.mark_truncated()
                    break
                esc = self.peek()
                if esc == "u":
                    hexpart = self.s[self.i + 1 : self.i + 5]
                    if len(hexpart) == 4 and all(ch in "0123456789abcdefABCDEF" for ch in hexpart):
                        chars.append(chr(int(hexpart, 16)))
                        self.i += 5
                        continue
                    chars.append("\\u")
                    self.i += 1
                    continue
                chars.append(_ESCAPES.get(esc, esc))
                self.i += 1
                continue
            if (not single and c in _DOUBLE_CLOSE) or (
                single and c in _SINGLE_CLOSE and self._single_quote_closes()
            ):
                if c in _SMART:
                    self.note("smart_quotes")
                closed = True
                self.i += 1
                break
            if c in "\r\n" and self.s[self.i : self.n].strip() == "":
                # A raw newline with nothing after it is the end of a cut-off
                # string, not a blank line the model meant to keep.
                self.mark_truncated()
                self.i = self.n
                break
            if c in "\r\n":
                saw_newline = True
            chars.append(c)
            self.i += 1
        if not closed:
            self.mark_truncated()
        elif saw_newline:
            self.note("multiline_strings")
        return "".join(chars)

    def _single_quote_closes(self) -> bool:
        j = self.i + 1
        s = self.s
        n = self.n
        while j < n and s[j] in " \t":
            j += 1
        if j >= n:
            return True
        return s[j] in ",}]:/\r\n"

    def parse_number(self) -> Any:
        start = self.i
        if self.peek() == "-":
            self.i += 1
        if self.eof() or not self.peek().isdigit():
            self.i = start
            return self.parse_word(top=False)
        while self.i < self.n and self.s[self.i].isdigit():
            self.i += 1
        is_float = False
        if (
            self.i < self.n
            and self.s[self.i] == "."
            and not self._at_ellipsis()
            and self.i + 1 < self.n
            and self.s[self.i + 1].isdigit()
        ):
            is_float = True
            self.i += 1
            while self.i < self.n and self.s[self.i].isdigit():
                self.i += 1
        if self.i < self.n and self.s[self.i] in "eE":
            exp = self.i
            self.i += 1
            if self.i < self.n and self.s[self.i] in "+-":
                self.i += 1
            if self.i < self.n and self.s[self.i].isdigit():
                is_float = True
                while self.i < self.n and self.s[self.i].isdigit():
                    self.i += 1
            else:
                self.i = exp
        token = self.s[start : self.i]
        if is_float:
            return float(token)
        return int(token)

    def parse_word(self, *, top: bool) -> Any:
        start = self.i
        while self.i < self.n and self.s[self.i] not in " \t\r\n,{}[]:":
            self.i += 1
        if self.i == start:
            raise _ParseAbort()
        word = self.s[start : self.i]
        if word in _JSON_LITERALS:
            return _JSON_LITERALS[word]
        if word in _PYTHON_LITERALS:
            self.note("python_literals")
            return _PYTHON_LITERALS[word]
        if top:
            raise _ParseAbort()
        self.note("unquoted_values")
        return word


def extract_and_repair(
    text: str, schema: Optional[dict[str, Any]] = None
) -> Optional[tuple[Any, list[str]]]:
    """Return ``(value, repairs)`` or ``None`` when no JSON can be recovered."""

    if text.startswith("\ufeff"):
        text = text[1:]
    if not text.strip():
        return None

    candidates = _collect(text)
    if not candidates:
        return None
    if schema is not None:
        from jsonmend.validate import validate

        for candidate in candidates:
            candidate.schema_ok = not validate(candidate.value, schema)
    candidates = _prune(candidates)
    if not candidates:
        return None

    best = candidates[0]
    best_rank = _rank(best)
    for candidate in candidates[1:]:
        rank = _rank(candidate)
        if rank > best_rank:
            best = candidate
            best_rank = rank

    repairs: list[str] = []
    if best.from_fence:
        repairs.append("markdown_fence")
    if _has_outside(text, best):
        repairs.append("extracted_json")
    if _side_by_side(candidates):
        repairs.append("multiple_candidates")
    for name in best.repairs:
        if name not in repairs:
            repairs.append(name)
    return best.value, repairs


def _collect(text: str) -> list[_Candidate]:
    fences = _fences(text)
    candidates: list[_Candidate] = []

    for fence in fences:
        parsed = _parse_at(text, fence.body_start, fence.body_limit)
        cover_end = fence.cover_end if fence.closed else None
        _add(
            candidates,
            parsed,
            from_fence=True,
            cover_start=fence.cover_start,
            cover_end=cover_end,
        )

    for start in _container_starts(text):
        fence = _fence_at(fences, start)
        limit = fence.body_limit if fence is not None else None
        parsed = _parse_at(text, start, limit)
        _add(candidates, parsed, from_fence=False, cover_start=None, cover_end=None)

    if not candidates:
        start = _first_non_ws(text)
        if start < len(text):
            _add(
                candidates,
                _parse_at(text, start),
                from_fence=False,
                cover_start=None,
                cover_end=None,
            )
    return [
        candidate for candidate in candidates if not _is_prose_array(text, candidate)
    ]


def _is_prose_array(text: str, candidate: _Candidate) -> bool:
    """Drop ``[word]`` fragments that are brackets in a sentence."""

    if candidate.from_fence or not isinstance(candidate.value, list):
        return False
    if "unquoted_values" not in candidate.repairs:
        return False
    span = text[candidate.content_start : candidate.content_end]
    if any(ch in span for ch in "\"'0123456789\u201c\u201d\u2018\u2019\u201e\u201a"):
        return False
    outside = text[: candidate.cover_start] + text[candidate.cover_end :]
    return bool(outside.strip())


def _add(
    candidates: list[_Candidate],
    parsed: Optional[tuple[int, int, Any, list[str], bool]],
    *,
    from_fence: bool,
    cover_start: Optional[int],
    cover_end: Optional[int],
) -> None:
    if parsed is None:
        return
    value_start, value_end, value, repairs, truncated = parsed
    if value_end <= value_start:
        return
    resolved_cover_end = value_end if cover_end is None else cover_end
    resolved_cover_start = value_start if cover_start is None else cover_start
    for existing in candidates:
        if existing.content_start == value_start and existing.content_end == value_end:
            if from_fence and not existing.from_fence:
                existing.from_fence = True
                existing.cover_start = resolved_cover_start
                existing.cover_end = resolved_cover_end
                existing.repairs = repairs
                existing.truncated = truncated
                existing.value = value
            return
    candidates.append(
        _Candidate(
            value=value,
            repairs=repairs,
            truncated=truncated,
            content_start=value_start,
            content_end=value_end,
            cover_start=resolved_cover_start,
            cover_end=resolved_cover_end,
            from_fence=from_fence,
        )
    )


@dataclass
class _Fence:
    cover_start: int
    cover_end: int
    body_start: int
    body_limit: int
    closed: bool


def _fences(text: str) -> list[_Fence]:
    found: list[_Fence] = []
    occupied = [False] * len(text)
    for match in _FENCE_RE.finditer(text):
        found.append(
            _Fence(
                cover_start=match.start(),
                cover_end=match.end(),
                body_start=match.start(2),
                body_limit=match.end(2),
                closed=True,
            )
        )
        for index in range(match.start(), match.end()):
            occupied[index] = True
    search = 0
    while True:
        opening = text.find("```", search)
        if opening < 0:
            break
        if opening < len(occupied) and not occupied[opening]:
            rest = text[opening:]
            lang = re.match(r"```[ \t]*([A-Za-z0-9_+-]*)[ \t]*\r?\n?", rest)
            body_offset = lang.end() if lang else 3
            found.append(
                _Fence(
                    cover_start=opening,
                    cover_end=len(text),
                    body_start=opening + body_offset,
                    body_limit=len(text),
                    closed=False,
                )
            )
            break
        search = opening + 3
    return found


def _fence_at(fences: list[_Fence], start: int) -> Optional[_Fence]:
    for fence in fences:
        if fence.body_start <= start < fence.body_limit:
            return fence
    return None


def _parse_at(
    text: str, start: int, limit: Optional[int] = None
) -> Optional[tuple[int, int, Any, list[str], bool]]:
    parser = _Parser(text, limit=limit)
    parser.i = start
    if parser.i >= parser.n:
        return None
    try:
        parser.skip()
        if parser.eof():
            return None
        value_start = parser.i
        value = parser.parse_value(top=True)
    except _ParseAbort:
        return None
    return value_start, parser.i, value, list(parser.repairs), parser.truncated


def _container_starts(text: str) -> list[int]:
    starts: list[int] = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in "\"'\u201c\u2018\u201e\u201a" and _looks_like_string(text, i):
            i = _scan_string_end(text, i)
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            i += 2
            while i < n and text[i] not in "\r\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i = i + 2 if i + 1 < n else n
            continue
        if c == "#":
            while i < n and text[i] not in "\r\n":
                i += 1
            continue
        if c in "{[":
            starts.append(i)
        i += 1
    return starts


def _looks_like_string(text: str, index: int) -> bool:
    j = index - 1
    while j >= 0 and text[j] in " \t":
        j -= 1
    if j < 0:
        return True
    return text[j] in "{[:,\r\n"


def _scan_string_end(text: str, index: int) -> int:
    opener = text[index]
    single = opener in _SINGLE_OPEN
    i = index + 1
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c in "\r\n":
            return i
        if not single and c in _DOUBLE_CLOSE:
            return i + 1
        if single and c in _SINGLE_CLOSE:
            j = i + 1
            while j < n and text[j] in " \t":
                j += 1
            if j >= n or text[j] in ",}]:/\r\n":
                return i + 1
        i += 1
    return n


def _first_non_ws(text: str) -> int:
    i = 0
    while i < len(text) and text[i] in " \t\r\n":
        i += 1
    return i


def _contains(outer: _Candidate, inner: _Candidate) -> bool:
    if (
        outer.content_start == inner.content_start
        and outer.content_end == inner.content_end
    ):
        return False
    return (
        outer.content_start <= inner.content_start
        and outer.content_end >= inner.content_end
    )


def _prune(candidates: list[_Candidate]) -> list[_Candidate]:
    kept: list[_Candidate] = []
    for candidate in candidates:
        drop = False
        for other in candidates:
            if other is candidate or other.truncated:
                continue
            if not _contains(other, candidate):
                continue
            # Keep a nested value when it is the one that satisfies the schema.
            if candidate.schema_ok and not other.schema_ok:
                continue
            drop = True
            break
        if not drop:
            kept.append(candidate)
    return kept


def _side_by_side(candidates: list[_Candidate]) -> bool:
    for index, left in enumerate(candidates):
        for right in candidates[index + 1 :]:
            if not _contains(left, right) and not _contains(right, left):
                return True
    return False


def _has_outside(text: str, candidate: _Candidate) -> bool:
    outside = text[: candidate.cover_start] + text[candidate.cover_end :]
    return bool(outside.strip())


def _rank(candidate: _Candidate) -> tuple[int, int, int, int, int, int]:
    schema_rank = 1 if candidate.schema_ok else 0
    return (
        schema_rank,
        0 if candidate.truncated else 1,
        candidate.consumed,
        1 if candidate.from_fence else 0,
        1 if isinstance(candidate.value, (dict, list)) else 0,
        -candidate.content_start,
    )
