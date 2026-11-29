"""JSON Schema subset."""

import pytest

from jsonmend import mend
from jsonmend.validate import validate


def test_type_success_and_mismatch():
    schema = {"type": "object"}
    assert validate({"a": 1}, schema) == []
    errors = validate([1], schema)
    assert errors[0].path == "$"
    assert errors[0].keyword == "type"
    assert errors[0].message == "expected type object, got array"


def test_bool_is_not_an_integer_or_number():
    assert validate(True, {"type": "integer"})[0].message == "expected type integer, got boolean"
    assert validate(False, {"type": "number"})[0].message == "expected type number, got boolean"
    assert validate(True, {"type": "boolean"}) == []


def test_integer_and_number():
    assert validate(1, {"type": "integer"}) == []
    assert validate(1, {"type": "number"}) == []
    assert validate(1.5, {"type": "number"}) == []
    error = validate(1.5, {"type": "integer"})[0]
    assert error.message == "expected type integer, got number"


def test_type_union():
    schema = {"type": ["string", "null"]}
    assert validate(None, schema) == []
    assert validate("a", schema) == []
    error = validate(1, schema)[0]
    assert error.message == "expected type string or null, got integer"


def test_required_property_path():
    errors = validate({"a": 1}, {"type": "object", "required": ["name", "a"]})
    assert len(errors) == 1
    assert errors[0].path == "$.name"
    assert errors[0].keyword == "required"
    assert errors[0].message == "missing required property 'name'"


def test_nested_property_path():
    schema = {
        "type": "object",
        "properties": {"user": {"type": "object", "properties": {"name": {"type": "string"}}}},
    }
    errors = validate({"user": {"name": 1}}, schema)
    assert errors[0].path == "$.user.name"
    assert errors[0].keyword == "type"


def test_items_and_index_path():
    schema = {"type": "array", "items": {"type": "integer"}}
    errors = validate([1, "x", 3], schema)
    assert len(errors) == 1
    assert errors[0].path == "$[1]"
    assert "integer" in errors[0].message


def test_enum():
    schema = {"enum": ["a", "b"]}
    assert validate("a", schema) == []
    error = validate("nope", schema)[0]
    assert error.keyword == "enum"
    assert error.path == "$"
    assert "nope" in error.message


def test_enum_does_not_treat_bool_as_one():
    errors = validate(True, {"enum": [1]})
    assert errors[0].keyword == "enum"


def test_minimum_and_maximum_are_inclusive():
    schema = {"type": "number", "minimum": 0, "maximum": 10}
    assert validate(0, schema) == []
    assert validate(10, schema) == []
    low = validate(-1, schema)[0]
    high = validate(11, schema)[0]
    assert low.keyword == "minimum"
    assert low.message == "value -1 is less than minimum 0"
    assert high.keyword == "maximum"
    assert high.message == "value 11 is greater than maximum 10"


def test_min_length_and_max_length():
    schema = {"type": "string", "minLength": 2, "maxLength": 4}
    assert validate("ab", schema) == []
    assert validate("abcd", schema) == []
    assert validate("a", schema)[0].keyword == "minLength"
    assert validate("abcde", schema)[0].message == "length 5 is greater than maxLength 4"


def test_min_items_and_max_items():
    schema = {"type": "array", "minItems": 1, "maxItems": 2}
    assert validate([1], schema) == []
    assert validate([], schema)[0].keyword == "minItems"
    assert validate([1, 2, 3], schema)[0].message == "item count 3 is greater than maxItems 2"


def test_additional_properties_false():
    schema = {
        "type": "object",
        "properties": {"a": {"type": "integer"}},
        "additionalProperties": False,
    }
    assert validate({"a": 1}, schema) == []
    error = validate({"a": 1, "extra": 2}, schema)[0]
    assert error.path == "$.extra"
    assert error.keyword == "additionalProperties"
    assert error.message == "additional property 'extra' is not allowed"


def test_additional_properties_schema():
    schema = {
        "type": "object",
        "properties": {"a": {"type": "integer"}},
        "additionalProperties": {"type": "integer"},
    }
    assert validate({"a": 1, "b": 2}, schema) == []
    error = validate({"a": 1, "b": "x"}, schema)[0]
    assert error.path == "$.b"
    assert error.keyword == "type"


def test_additional_properties_default_allows_extras():
    assert validate({"a": 1, "b": "x"}, {"type": "object", "properties": {"a": {"type": "integer"}}}) == []


def test_empty_schema_matches_anything():
    assert validate("nope", {}) == []
    assert validate(None, {}) == []


def test_nested_error_paths():
    schema = {
        "type": "object",
        "properties": {
            "users": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["age"],
                    "properties": {"age": {"type": "integer", "minimum": 0}},
                },
            }
        },
    }
    errors = validate({"users": [{"age": -1}, {}]}, schema)
    paths = [(error.path, error.keyword) for error in errors]
    assert paths == [("$.users[0].age", "minimum"), ("$.users[1].age", "required")]


def test_type_mismatch_does_not_cascade():
    errors = validate("nope", {"type": "object", "required": ["name"]})
    assert len(errors) == 1
    assert errors[0].keyword == "type"


def test_schema_must_be_a_dict():
    with pytest.raises(TypeError):
        validate({}, ["type"])


def test_mend_reports_validation_errors_and_keeps_the_value():
    result = mend('{"age": "x",}', {"type": "object", "properties": {"age": {"type": "integer"}}})
    assert result.ok is False
    assert result.value == {"age": "x"}
    assert result.repairs == ["trailing_commas"]
    assert result.errors[0].path == "$.age"
