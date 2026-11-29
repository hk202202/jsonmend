"""The files under examples/ are the documented demo."""

import json
from pathlib import Path

from jsonmend import collect_stats, mend

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def test_messy_llm_example_matches_the_readme_demo():
    raw = (EXAMPLES / "messy_llm.txt").read_text(encoding="utf-8")
    schema = json.loads((EXAMPLES / "schema.json").read_text(encoding="utf-8"))
    result = mend(raw, schema=schema)
    assert result.ok
    assert result.value == {
        "name": "Ada Lovelace",
        "active": True,
        "tags": ["math", "code"],
        "email": "ada@example.com",
    }
    assert result.repairs == [
        "markdown_fence",
        "extracted_json",
        "unquoted_keys",
        "single_quotes",
        "smart_quotes",
        "python_literals",
        "trailing_commas",
        "comments",
    ]
    assert result.errors == []


def test_truncated_example():
    raw = (EXAMPLES / "truncated.txt").read_text(encoding="utf-8")
    result = mend(raw)
    assert result.ok
    assert result.value == {"name": "Grace Hopper", "notes": "cut off mid sent"}
    assert "truncated" in result.repairs


def test_multiple_example_keeps_the_longer_record():
    raw = (EXAMPLES / "multiple.txt").read_text(encoding="utf-8")
    result = mend(raw)
    assert result.value == {"id": 2, "name": "Lin"}
    assert "multiple_candidates" in result.repairs


def test_comments_example():
    raw = (EXAMPLES / "comments.txt").read_text(encoding="utf-8")
    result = mend(raw)
    assert result.value == {"ok": True, "n": 1}
    assert result.repairs == ["comments"]


def test_batch_stats_example():
    folder = EXAMPLES / "batch"
    texts = [path.read_text(encoding="utf-8") for path in sorted(folder.glob("*"))]
    stats = collect_stats(texts)
    assert stats.total == 3
    assert stats.success == 2
    assert stats.failed == 1
    assert round(stats.success_rate * 100, 1) == 66.7
