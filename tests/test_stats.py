"""Batch repair statistics."""

from jsonmend import collect_stats, mend, summarize
from jsonmend.stats import BatchStats


def test_stats_count_each_repair_once_per_document():
    stats = collect_stats(['{"a": 1,}', "nope", "{a: True, b: False}"])
    assert stats.total == 3
    assert stats.success == 2
    assert stats.failed == 1
    assert stats.success_rate == pytest_rate(2, 3)
    assert stats.repair_counts["trailing_commas"] == 1
    assert stats.repair_counts["python_literals"] == 1
    assert stats.repair_counts["unquoted_keys"] == 1
    assert "nope" not in stats.repair_counts


def test_schema_failures_count_as_failed():
    schema = {"type": "object", "required": ["name"]}
    stats = collect_stats(['{"name": "Ada"}', '{"age": 1}'], schema=schema)
    assert stats.success == 1
    assert stats.failed == 1
    assert stats.success_rate == 0.5


def test_empty_batch():
    stats = collect_stats([])
    assert stats == BatchStats(total=0, success=0, failed=0, repair_counts={})
    assert stats.success_rate == 0.0
    assert stats.to_dict()["success_rate"] == 0.0


def test_summarize_orders_repairs_by_count_then_name():
    results = [
        mend('{"a": 1,}'),
        mend('{"b": 1,}'),
        mend("{a: True}"),
    ]
    stats = summarize(results)
    assert list(stats.repair_counts) == ["trailing_commas", "python_literals", "unquoted_keys"]


def pytest_rate(success, total):
    return success / total
