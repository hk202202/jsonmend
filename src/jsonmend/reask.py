"""Build a re-ask prompt and retry a caller-supplied model function."""

from __future__ import annotations

import json
from typing import Any, Callable, Optional, Sequence

from jsonmend.api import mend
from jsonmend.result import MendError, Result


def build_reask_prompt(
    prompt: str,
    raw: str,
    errors: Sequence[MendError],
    schema: dict[str, Any],
) -> str:
    """Return a short follow-up prompt that lists what was wrong.

    The prompt asks for JSON only, repeats the original request, and includes
    the schema plus the previous response so the model can correct it.
    """

    if not isinstance(prompt, str) or not isinstance(raw, str):
        raise TypeError("prompt and raw must be strings")
    if not isinstance(schema, dict):
        raise TypeError("schema must be a dict")

    lines = [
        "Your previous response was not valid JSON for the schema.",
        "Return JSON only, with no markdown and no commentary.",
        "",
        "Errors:",
    ]
    if errors:
        for error in errors:
            lines.append(f"- {error.path}: {error.message}")
    else:
        lines.append("- $: the response could not be used")
    lines.extend(
        [
            "",
            "Schema:",
            json.dumps(schema, indent=2, ensure_ascii=False),
            "",
            "Original request:",
            prompt.strip(),
            "",
            "Previous response:",
            raw.strip(),
        ]
    )
    return "\n".join(lines)


def mend_with_retry(
    call_llm: Callable[[str], str],
    prompt: str,
    schema: dict[str, Any],
    max_retries: int = 1,
) -> Result:
    """Call ``call_llm`` and repair the reply, retrying while it is invalid.

    ``call_llm`` takes the prompt and returns the raw model text. It can wrap
    any SDK or a test double. ``max_retries`` is the number of extra attempts
    after the first call. The result is the first valid reply, or the last
    reply if every attempt fails.
    """

    if not callable(call_llm):
        raise TypeError("call_llm must be callable")
    if not isinstance(prompt, str):
        raise TypeError("prompt must be a string")
    if not isinstance(schema, dict):
        raise TypeError("schema must be a dict")
    if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
        raise ValueError("max_retries must be a non-negative integer")

    current = prompt
    result: Optional[Result] = None
    for attempt in range(max_retries + 1):
        raw = call_llm(current)
        if not isinstance(raw, str):
            raise TypeError("call_llm must return a string")
        result = mend(raw, schema=schema)
        if result.ok or attempt == max_retries:
            return result
        current = build_reask_prompt(prompt, raw, result.errors, schema)
    assert result is not None
    return result
