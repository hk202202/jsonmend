"""Re-ask prompts and the retry helper."""

import pytest

from jsonmend import build_reask_prompt, mend, mend_with_retry

SCHEMA = {
    "type": "object",
    "required": ["name", "age"],
    "properties": {
        "name": {"type": "string"},
        "age": {"type": "integer", "minimum": 0},
    },
}


def test_reask_prompt_lists_errors_schema_and_request():
    result = mend('{"name": "Ada", "age": "nope"}', schema=SCHEMA)
    prompt = build_reask_prompt("Return a user", '{"name": "Ada", "age": "nope"}', result.errors, SCHEMA)
    assert "JSON only" in prompt
    assert "$.age" in prompt
    assert "Return a user" in prompt
    assert '"age"' in prompt
    assert "Previous response:" in prompt


def test_retry_succeeds_on_the_second_call():
    calls = []

    def call_llm(prompt):
        calls.append(prompt)
        if len(calls) == 1:
            return '{"name": "Ada", "age": "nope"}'
        return '{"name": "Ada", "age": 36}'

    result = mend_with_retry(call_llm, "Return a user", SCHEMA, max_retries=2)
    assert result.ok
    assert result.value == {"name": "Ada", "age": 36}
    assert len(calls) == 2
    assert "$.age" in calls[1]


def test_retry_stops_when_the_first_reply_is_valid():
    calls = []

    def call_llm(prompt):
        calls.append(prompt)
        return '{"name": "Ada", "age": 36}'

    result = mend_with_retry(call_llm, "Return a user", SCHEMA, max_retries=3)
    assert result.ok
    assert len(calls) == 1


def test_retry_returns_the_last_failure():
    calls = []

    def call_llm(prompt):
        calls.append(prompt)
        return '{"name": "Ada", "age": "nope"}'

    result = mend_with_retry(call_llm, "Return a user", SCHEMA, max_retries=1)
    assert result.ok is False
    assert result.value["age"] == "nope"
    assert len(calls) == 2
    assert result.errors[0].path == "$.age"


def test_max_retries_zero_calls_once():
    calls = []

    def call_llm(prompt):
        calls.append(prompt)
        return "nope"

    result = mend_with_retry(call_llm, "Return a user", SCHEMA, max_retries=0)
    assert result.ok is False
    assert len(calls) == 1


def test_max_retries_must_be_a_non_negative_integer():
    with pytest.raises(ValueError):
        mend_with_retry(lambda prompt: "{}", "hi", SCHEMA, max_retries=-1)
    with pytest.raises(ValueError):
        mend_with_retry(lambda prompt: "{}", "hi", SCHEMA, max_retries=True)


def test_call_llm_must_return_a_string():
    with pytest.raises(TypeError):
        mend_with_retry(lambda prompt: {"a": 1}, "hi", SCHEMA, max_retries=0)
