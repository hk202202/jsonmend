"""Public mend() result shape."""

import pytest

from jsonmend import MendError, Result, mend


def test_result_exposes_value_repairs_and_errors():
    result = mend("{'a': 1,}")
    assert isinstance(result, Result)
    assert result.ok is True
    assert result.value == {"a": 1}
    assert result.repairs == ["single_quotes", "trailing_commas"]
    assert result.errors == []
    payload = result.to_dict()
    assert payload["ok"] is True
    assert payload["value"] == {"a": 1}
    assert payload["repairs"] == ["single_quotes", "trailing_commas"]
    assert payload["errors"] == []


def test_null_is_a_successful_value():
    result = mend("null")
    assert result.ok is True
    assert result.value is None
    assert result.errors == []


def test_validation_failure_keeps_the_repaired_value():
    result = mend(
        "{name: 'Ada', age: 'nope'}",
        schema={
            "type": "object",
            "required": ["name", "age"],
            "properties": {"name": {"type": "string"}, "age": {"type": "integer"}},
        },
    )
    assert result.ok is False
    assert result.value == {"name": "Ada", "age": "nope"}
    assert isinstance(result.errors[0], MendError)
    assert result.errors[0].path == "$.age"
    assert result.to_dict()["errors"][0]["keyword"] == "type"


def test_text_and_schema_must_have_the_right_types():
    with pytest.raises(TypeError):
        mend(None)
    with pytest.raises(TypeError):
        mend("{}", schema=["nope"])
