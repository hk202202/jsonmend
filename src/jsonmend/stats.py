"""Repair counts and success rates for a batch of documents."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Optional

from jsonmend.api import mend
from jsonmend.result import Result


@dataclass
class BatchStats:
    """Aggregate outcome of running mend across many texts.

    ``success_rate`` is ``success / total``, or ``0.0`` when ``total`` is 0.
    ``repair_counts`` maps each repair id to the number of documents that
    used it. A document that applies a repair more than once counts once.
    """

    total: int
    success: int
    failed: int
    repair_counts: dict[str, int]

    @property
    def success_rate(self) -> float:
        if self.total == 0:
            return 0.0
        return self.success / self.total

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "success": self.success,
            "failed": self.failed,
            "success_rate": self.success_rate,
            "repair_counts": dict(self.repair_counts),
        }


def summarize(results: Iterable[Result]) -> BatchStats:
    """Summarize results that were already produced."""

    total = 0
    success = 0
    counts: dict[str, int] = {}
    for result in results:
        total += 1
        if result.ok:
            success += 1
        for repair in result.repairs:
            counts[repair] = counts.get(repair, 0) + 1
    ordered = dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))
    return BatchStats(
        total=total,
        success=success,
        failed=total - success,
        repair_counts=ordered,
    )


def collect_stats(
    texts: Iterable[str], schema: Optional[dict[str, Any]] = None
) -> BatchStats:
    """Mend each text and return batch statistics."""

    return summarize(mend(text, schema=schema) for text in texts)
