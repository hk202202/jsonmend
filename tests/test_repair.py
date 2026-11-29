"""Repair and extraction behavior."""

import json

import pytest

from jsonmend import mend

_CASES = [
    ('{"a": 1,}', {"a": 1}, "trailing_commas"),
    ("[1, 2, 3,]", [1, 2, 3], "trailing_commas"),
    ("{'a': 'b'}", {"a": "b"}, "single_quotes"),
    ("{a: 1, b: 2}", {"a": 1, "b": 2}, "unquoted_keys"),
    (
        '{"ok": True, "n": None, "f": False}',
        {"ok": True, "n": None, "f": False},
        "python_literals",
    ),
    ('{"a": [1, 2, "hi"', {"a": [1, 2, "hi"]}, "truncated"),
    ("{“name”: “Ada”}", {"name": "Ada"}, "smart_quotes"),
    ("{‘name’: ‘Ada’}", {"name": "Ada"}, "smart_quotes"),
    ('{"a": 1 "b": 2}', {"a": 1, "b": 2}, "missing_commas"),
    ("{a: hello}", {"a": "hello"}, "unquoted_values"),
    ('{"a": 1, ...}', {"a": 1}, "truncated"),
    ("[1, 2, ...]", [1, 2], "truncated"),
    ("{", {}, "truncated"),
    ("[", [], "truncated"),
    ("True", True, "python_literals"),
    ("[True, False, None,]", [True, False, None], "python_literals"),
]


@pytest.mark.parametrize("raw,expected,repair", _CASES)
def test_repair_type(raw, expected, repair):
    result = mend(raw)
    assert result.ok
    assert result.value == expected
    assert repair in result.repairs
    assert result.errors == []
    assert json.loads(json.dumps(result.value)) == result.value


def test_valid_object_needs_no_repairs():
    result = mend(' { "b": 1, "a": [true, false, null] } ')
    assert result.ok
    assert result.repairs == []
    assert result.value == {"b": 1, "a": [True, False, None]}


def test_json_literals_are_not_flagged():
    result = mend('{"ok": true, "n": null, "f": false}')
    assert result.repairs == []
    assert result.value == {"ok": True, "n": None, "f": False}


def test_python_literal_inside_a_string_is_kept():
    result = mend('{"a": "True"}')
    assert result.repairs == []
    assert result.value == {"a": "True"}


def test_line_block_and_hash_comments():
    raw = '{\n  // c\n  "a": 1, /* x */\n  "b": 2 # z\n}'
    result = mend(raw)
    assert result.value == {"a": 1, "b": 2}
    assert result.repairs == ["comments"]


def test_comment_before_closing_brace_with_trailing_comma():
    raw = '{\n  "a": 1,\n  // comment\n}\n'
    result = mend(raw)
    assert result.value == {"a": 1}
    assert result.repairs == ["comments", "trailing_commas"]


def test_comments_inside_strings_are_preserved():
    raw = '{"url": "http://x.com", "note": "a // b /* c */ # d"}'
    result = mend(raw)
    assert result.repairs == []
    assert result.value["note"] == "a // b /* c */ # d"


def test_comment_does_not_expose_json_hidden_inside_it():
    raw = '{ /* {"secret": 9} */ "a": 1 }'
    result = mend(raw)
    assert result.value == {"a": 1}
    assert "multiple_candidates" not in result.repairs


def test_truncated_string_is_closed():
    result = mend('{"name": "Grace", "notes": "cut off')
    assert result.ok
    assert result.value == {"name": "Grace", "notes": "cut off"}
    assert result.repairs == ["truncated"]


def test_markdown_fence():
    result = mend('```json\n{"a": 1}\n```')
    assert result.value == {"a": 1}
    assert result.repairs == ["markdown_fence"]


def test_markdown_fence_without_language():
    result = mend("```\n[1, 2,]\n```")
    assert result.value == [1, 2]
    assert result.repairs == ["markdown_fence", "trailing_commas"]


def test_unclosed_fence_still_parses():
    result = mend('```json\n{"a": 1}\n')
    assert result.value == {"a": 1}
    assert "markdown_fence" in result.repairs
    assert "truncated" not in result.repairs


def test_fenced_scalar():
    result = mend('```json\n"hello"\n```')
    assert result.value == "hello"
    assert result.repairs == ["markdown_fence"]


def test_leading_and_trailing_prose():
    result = mend('The answer is {"ok": true}.')
    assert result.value == {"ok": True}
    assert result.repairs == ["extracted_json"]


def test_multiple_candidates_prefer_the_longer_complete_value():
    result = mend('before {"a": 1} after {"bb": 22}')
    assert result.value == {"bb": 22}
    assert result.repairs == ["extracted_json", "multiple_candidates"]


def test_schema_selects_the_candidate_that_validates():
    schema = {
        "type": "object",
        "required": ["a"],
        "properties": {"a": {"type": "integer"}, "bb": {"type": "integer"}},
    }
    result = mend('before {"a": 1} after {"bb": 22}', schema=schema)
    assert result.ok
    assert result.value == {"a": 1}


def test_schema_can_select_a_nested_object():
    schema = {
        "type": "object",
        "required": ["name"],
        "additionalProperties": False,
        "properties": {"name": {"type": "string"}},
    }
    result = mend('wrapper {"result": {"name": "Ada"}}', schema=schema)
    assert result.ok
    assert result.value == {"name": "Ada"}


def test_fence_wins_a_length_tie():
    result = mend('{"a":1}\n```json\n{"b":2}\n```\n')
    assert result.value == {"b": 2}
    assert "markdown_fence" in result.repairs
    assert "multiple_candidates" in result.repairs


def test_nested_object_is_not_a_second_candidate():
    result = mend('{"a": {"b": 1}}')
    assert result.value == {"a": {"b": 1}}
    assert result.repairs == []


def test_complete_value_beats_a_longer_truncated_one():
    result = mend('{"a": 1}\n{"b": "this is longer but truncated')
    assert result.value == {"a": 1}
    assert "truncated" not in result.repairs


def test_single_quotes_keep_an_internal_apostrophe():
    result = mend("{'it's': 'fine'}")
    assert result.value == {"it's": "fine"}
    assert result.repairs == ["single_quotes"]


def test_escapes_and_unicode():
    result = mend('{"s": "a\\"b", "u": "caf\\u00e9"}')
    assert result.value == {"s": 'a"b', "u": "café"}
    assert result.repairs == []


def test_numbers():
    result = mend('{"n": -12.5, "e": 1e-2, "i": 10}')
    assert result.value == {"n": -12.5, "e": 0.01, "i": 10}
    assert result.repairs == []


def test_bom_is_ignored():
    result = mend('\ufeff{"a": 1}')
    assert result.value == {"a": 1}
    assert result.repairs == []


def test_multiline_string_is_repaired():
    result = mend('{"a": "hello\nworld"}')
    assert result.value == {"a": "hello\nworld"}
    assert result.repairs == ["multiline_strings"]


def test_nested_trailing_commas():
    result = mend('{"a": 1, "b": [1, 2,],}')
    assert result.value == {"a": 1, "b": [1, 2]}
    assert result.repairs == ["trailing_commas"]


def test_key_order_is_preserved():
    result = mend('{z: 1, a: 2, m: 3}')
    assert list(result.value) == ["z", "a", "m"]


def test_crlf_trailing_comma():
    result = mend('{\r\n  "a": 1,\r\n}\r\n')
    assert result.value == {"a": 1}
    assert result.repairs == ["trailing_commas"]


def test_prose_with_a_brace_is_not_json():
    assert not mend("Here is {not really").ok
    assert not mend("use {braces} today").ok
    assert not mend("use [braces] today").ok


def test_array_of_numbers_in_prose_is_extracted():
    result = mend("The ids are [1, 2, 3].")
    assert result.value == [1, 2, 3]
    assert result.repairs == ["extracted_json"]


def test_empty_and_plain_prose_fail():
    for raw in ("", "   ", "hello there", "no braces here"):
        result = mend(raw)
        assert result.ok is False
        assert result.value is None
        assert result.errors[0].keyword == "parse"
        assert result.errors[0].path == "$"


def test_null_document_is_success():
    result = mend("null")
    assert result.ok
    assert result.value is None
    assert result.repairs == []


def test_combined_repairs_on_one_payload():
    raw = """
Sure, the payload follows.

```json
{
  name: 'Ada',
  “active”: True,
  "tags": ["a", "b",],
}
```
"""
    result = mend(raw)
    assert result.value == {"name": "Ada", "active": True, "tags": ["a", "b"]}
    assert result.repairs == [
        "markdown_fence",
        "extracted_json",
        "unquoted_keys",
        "single_quotes",
        "smart_quotes",
        "python_literals",
        "trailing_commas",
    ]


def test_repairs_are_unique():
    result = mend("{'a': 'b', 'c': 'd',}")
    assert result.repairs.count("single_quotes") == 1
    assert result.repairs.count("trailing_commas") == 1
