# jsonmend

jsonmend repairs JSON that language models almost got right, then checks it
against a small schema. It is a zero-dependency Python 3.9+ library and a
command-line tool.

## Why

Models wrap JSON in markdown, leave trailing commas, write `True` and `None`,
and stop halfway through a string. Callers should get a normal Python value
back, plus a record of what was repaired. When a schema still fails, jsonmend
writes the re-ask prompt for you. Nothing in the library imports a model SDK.

## Install

From a checkout of this repository:

```bash
pip install .
```

That installs the `jsonmend` command. There are no runtime dependencies.

## Usage

```python
from jsonmend import mend

result = mend(text, schema=None)
```

`result.value` is the parsed Python object. `result.repairs` lists the repair
ids that were applied, in order. `result.errors` is empty when the value
parsed and fits the schema. `result.ok` is true only in that case.

JSON `null` is a successful value, so `value is None` with `ok` true means
null. A document that could not be parsed has `ok` false, `value is None`,
and a `parse` error. A schema failure keeps the repaired value and sets `ok`
to false.

```bash
jsonmend fix file.txt
jsonmend fix --schema schema.json file.txt
jsonmend validate file.json --schema schema.json
jsonmend stats dir/
```

`fix` and `validate` read stdin when the file is omitted or is `-`. `stats`
accepts `-` for a single stdin document, or a directory of `.txt`, `.json`,
`.md`, and `.jsonl` files (one document per line in `.jsonl`). `--json` prints
a machine-readable result and may appear before or after the subcommand.

Exit status is `0` on success, `1` when parsing or validation fails, and `2`
when the invocation itself is wrong, such as a missing file or a schema that
is not a JSON object.

## Demo

`examples/messy_llm.txt` is a model reply. Prose surrounds a fenced object
that has an unquoted key, single quotes, a smart quote, `True`, a comment,
and a trailing comma.

```bash
jsonmend fix examples/messy_llm.txt
```

```json
{
  "name": "Ada Lovelace",
  "active": true,
  "tags": [
    "math",
    "code"
  ],
  "email": "ada@example.com"
}
```

```bash
jsonmend validate examples/messy_llm.txt --schema examples/schema.json
```

```text
ok
```

The same call from Python:

```python
import json
from pathlib import Path
from jsonmend import mend

raw = Path("examples/messy_llm.txt").read_text(encoding="utf-8")
schema = json.loads(Path("examples/schema.json").read_text(encoding="utf-8"))
result = mend(raw, schema)
```

`result.ok` is true. `result.repairs` is:

```text
markdown_fence, extracted_json, unquoted_keys, single_quotes,
smart_quotes, python_literals, trailing_commas, comments
```

A reply that stops mid-string (`examples/truncated.txt`) is closed and parsed:

```bash
jsonmend fix examples/truncated.txt
```

```json
{
  "name": "Grace Hopper",
  "notes": "cut off mid sent"
}
```

`examples/batch/` holds three files. One of them is not JSON:

```bash
jsonmend stats examples/batch
```

```text
total: 3
success: 2
failed: 1
success_rate: 66.7%
repairs:
  python_literals: 1
  trailing_commas: 1
```

That command exits `1` because one document failed. Each repair id is counted
once per document, not once per occurrence.

## Repairs

Surrounding prose and markdown fences are stripped away. When several JSON
values appear, jsonmend prefers, in order:

1. a value that satisfies `schema`, when one was given
2. a value that did not have to be closed early
3. the longer value
4. a value taken from a markdown fence
5. an object or array, ahead of a scalar
6. the earlier value

The structural fixes are:

- trailing commas
- single quotes, including an apostrophe inside a single-quoted string
- unquoted keys
- Python literals `True`, `False`, and `None` (`true`, `false`, and `null` are already JSON)
- `//`, `/* */`, and `#` comments outside strings
- truncated output: unclosed strings, arrays, and objects, including a trailing `...`
- smart quotes (`“ ”` and `‘ ’`)

Missing commas, unquoted string values, and a raw newline inside a string are
repaired as well. Comments and braces inside strings are left alone.

## Schema

The validator understands a JSON Schema subset:

- `type` — `string`, `number`, `integer`, `boolean`, `null`, `object`, `array`, or a list of those
- `required`
- `properties`
- `items` — one schema, applied to every array element
- `enum`
- `minimum` and `maximum` — inclusive
- `minLength` and `maxLength`
- `minItems` and `maxItems`
- `additionalProperties` — `true`, `false`, or a schema

Other keywords are ignored. Errors carry a path such as `$.users[0].age` and
the keyword that failed. `True` is a boolean, not an integer, and it does not
match `enum: [1]`.

## Re-ask

`mend_with_retry(call_llm, prompt, schema, max_retries=1)` calls
`call_llm(prompt) -> str` and repairs the reply. `max_retries` is the number
of extra attempts after the first call. The first valid reply is returned.
If every attempt fails, the last `Result` is returned.

```python
from jsonmend import mend_with_retry

schema = {
    "type": "object",
    "required": ["name", "age"],
    "properties": {
        "name": {"type": "string"},
        "age": {"type": "integer", "minimum": 0},
    },
}

# Stand-in for a real client. The second string is the reply after the re-ask.
replies = iter([
    '{"name": "Ada", "age": "thirty"}',
    '{"name": "Ada", "age": 36}',
])

def call_llm(prompt):
    return next(replies)

result = mend_with_retry(call_llm, "Return a user as JSON.", schema, max_retries=2)
assert result.ok
assert result.value == {"name": "Ada", "age": 36}
```

`build_reask_prompt(prompt, raw, errors, schema)` returns that follow-up text
if you want to send it yourself. The prompt names each error path, repeats
the schema and the original request, and asks for JSON only.

## Development

```bash
pip install -e ".[dev]"
pytest
```

GitHub Actions runs the suite on Python 3.9, 3.10, 3.11, and 3.12.

## License

MIT. See [LICENSE](LICENSE).
