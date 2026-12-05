"""The phase 23 completeness figure must be able to fall below 1.0.

review-r1 rejected the first measurement because its definition could not move:
every resolution carries a reason code, so "granted or explained" was true by
construction and the ratio was structurally 1.0. The replacement scores rows
read back out of the store, so these tests pin that a missing row and a short
event chain each lower the ratio instead of shrinking the denominator.

Behaviour under test: ``_completeness_ratio`` in
``scripts/phase23_evidence_benchmark.py``.

Existing coverage: none — the benchmark printed the figure, but nothing asserted
it could fail before this file.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime
from pathlib import Path

_SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "scripts"
    / "phase23_evidence_benchmark.py"
)


def _module():
    spec = importlib.util.spec_from_file_location("phase23_benchmark", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # dataclasses with slots=True resolve the defining module through
    # sys.modules during class creation, so register before executing.
    sys.modules["phase23_benchmark"] = module
    spec.loader.exec_module(module)
    return module


def _row(logical_request_id: str, *, version: int | None = 1) -> tuple:
    now = datetime.now(UTC)
    return (logical_request_id, version, now, [{"deployment": "d"}])


def test_all_rows_present_scores_one() -> None:
    bench = _module()
    result = bench._completeness_ratio(
        [_row("req-0"), _row("req-1")],
        [("req-0", 0), ("req-1", 0)],
        2,
    )
    assert result["ratio"] == 1.0
    assert result["denominator_decisions_attempted"] == 2


def test_missing_row_lowers_the_ratio_and_stays_in_the_sample() -> None:
    bench = _module()
    result = bench._completeness_ratio(
        [_row("req-0")],
        [("req-0", 0)],
        2,
    )
    assert result["ratio"] == 0.5
    assert result["denominator_decisions_attempted"] == 2
    assert result["missing_rows"] == 1


def test_short_event_chain_lowers_the_ratio() -> None:
    bench = _module()
    result = bench._completeness_ratio(
        [_row("req-0")],
        [],  # row written, no events at all
        1,
    )
    assert result["ratio"] == 0.0
    assert result["incomplete_event_chains"] == 1


def test_null_required_column_is_incomplete() -> None:
    bench = _module()
    result = bench._completeness_ratio(
        [_row("req-0", version=None)],
        [("req-0", 0)],
        1,
    )
    assert result["ratio"] == 0.0
