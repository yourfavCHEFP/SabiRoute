"""P-4 slice 2 (phase 52) — the read-only, chronological distillation export.

Per ``docs/planning/parking-lot/P-4_traffic_distillation.md`` §2 and §4:

* The export is read-only and chronological.
* No labels, no propensities, no invented timestamps.
* No content fields, ever.
* ``training_authorized`` stays ``False`` (D-P4-C).
* A disabled config exports nothing.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sabiroute.config.models import DistillationSettings
from sabiroute.intelligence.distillation import CAPTURE_SOURCE
from sabiroute.intelligence.distillation_export import (
    EXPORT_FIELDS,
    EXPORT_FORMAT,
    ExportError,
    build_export,
    export_distillation,
    export_document,
    write_export,
)

_GENERATED_AT = datetime(2026, 12, 11, 12, 0, 0, tzinfo=UTC)


def _enabled(**overrides: Any) -> DistillationSettings:
    base: dict[str, Any] = {"enabled": True, "capture_routes": ("acme:fast",)}
    base.update(overrides)
    return DistillationSettings(**base)


def _row(
    outcome_id: str,
    recorded_at: str,
    *,
    source: str = CAPTURE_SOURCE,
    **extra: Any,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "outcome_id": outcome_id,
        "logical_request_id": f"req-{outcome_id}",
        "source": source,
        "outcome": "success",
        "error_class": None,
        "latency_ms": 12,
        "attempts": 1,
        "tokens": {"prompt": 3, "completion": 5},
        "cost_usd": 0.0001,
        "cost_basis": "actual",
        "fallback_used": False,
        "user_signal": None,
        "recorded_at": recorded_at,
        "created_at": recorded_at,
    }
    row.update(extra)
    return row


# --- gating ---------------------------------------------------------------


def test_a_disabled_config_exports_nothing() -> None:
    result = export_distillation(
        DistillationSettings(), [_row("a", "2026-12-01T00:00:00Z")]
    )

    assert result.exported is False
    assert result.reason == "disabled"
    assert result.rows == []


def test_an_enabled_config_with_no_rows_writes_no_file(tmp_path: Path) -> None:
    target = tmp_path / "export.json"

    result = export_distillation(_enabled(), [], path=target)

    assert result.reason == "no_rows"
    assert not target.exists()


def test_an_enabled_config_exports_captured_rows(tmp_path: Path) -> None:
    target = tmp_path / "export.json"

    result = export_distillation(
        _enabled(),
        [_row("a", "2026-12-01T00:00:00Z")],
        path=target,
        generated_at=_GENERATED_AT,
    )

    assert result.exported is True
    assert result.path == target
    assert target.exists()


# --- chronological order --------------------------------------------------


def test_rows_are_exported_in_chronological_order() -> None:
    rows = [
        _row("c", "2026-12-03T00:00:00Z"),
        _row("a", "2026-12-01T00:00:00Z"),
        _row("b", "2026-12-02T00:00:00Z"),
    ]

    exported = build_export(rows)

    assert [row.values["outcome_id"] for row in exported] == ["a", "b", "c"]


def test_an_undated_row_sorts_last_not_first() -> None:
    rows = [
        _row("undated", ""),
        _row("dated", "2026-12-01T00:00:00Z"),
    ]

    exported = build_export(rows)

    assert [row.values["outcome_id"] for row in exported] == ["dated", "undated"]


def test_created_at_breaks_a_recorded_at_tie() -> None:
    rows = [
        _row("second", "2026-12-01T00:00:00Z", created_at="2026-12-01T00:00:02Z"),
        _row("first", "2026-12-01T00:00:00Z", created_at="2026-12-01T00:00:01Z"),
    ]

    exported = build_export(rows)

    assert [row.values["outcome_id"] for row in exported] == ["first", "second"]


# --- selection ------------------------------------------------------------


def test_only_captured_rows_are_exported() -> None:
    rows = [
        _row("captured", "2026-12-01T00:00:00Z"),
        _row("gateway", "2026-12-02T00:00:00Z", source="gateway"),
    ]

    exported = build_export(rows)

    assert [row.values["outcome_id"] for row in exported] == ["captured"]


@pytest.mark.parametrize(
    "field", ["prompt", "messages", "completion", "content", "tool_args"]
)
def test_a_row_carrying_content_is_refused_not_stripped(field: str) -> None:
    row = _row("a", "2026-12-01T00:00:00Z", **{field: "secret text"})

    with pytest.raises(ExportError) as excinfo:
        build_export([row])

    assert excinfo.value.kind == "content_not_permitted"
    assert excinfo.value.detail == field


# --- document -------------------------------------------------------------


def test_the_document_carries_no_labels_and_no_propensities() -> None:
    document = export_document(
        build_export([_row("a", "2026-12-01T00:00:00Z")]), generated_at=_GENERATED_AT
    )

    assert document["labels"] is None
    assert document["propensities"] is None
    assert document["format"] == EXPORT_FORMAT


def test_the_document_never_authorizes_training() -> None:
    document = export_document([], generated_at=_GENERATED_AT)

    assert document["training_authorized"] is False


def test_every_exported_row_carries_exactly_the_store_fields() -> None:
    document = export_document(
        build_export([_row("a", "2026-12-01T00:00:00Z")]), generated_at=_GENERATED_AT
    )

    assert set(document["rows"][0]) == set(EXPORT_FIELDS)


def test_a_missing_field_is_null_not_a_default() -> None:
    row = _row("a", "2026-12-01T00:00:00Z")
    del row["user_signal"]

    document = export_document(build_export([row]), generated_at=_GENERATED_AT)

    assert document["rows"][0]["user_signal"] is None


def test_the_document_is_deterministic_for_a_given_input() -> None:
    rows = [_row("a", "2026-12-01T00:00:00Z")]

    first = export_document(build_export(rows), generated_at=_GENERATED_AT)
    second = export_document(build_export(rows), generated_at=_GENERATED_AT)

    assert first == second


# --- file -----------------------------------------------------------------


def test_the_written_file_is_valid_json_with_the_rows(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "export.json"

    write_export(
        build_export([_row("a", "2026-12-01T00:00:00Z")]),
        target,
        generated_at=_GENERATED_AT,
    )

    document = json.loads(target.read_text(encoding="utf-8"))
    assert document["rows"][0]["outcome_id"] == "a"
    assert document["generated_at"] == "2026-12-11T12:00:00+00:00"


def test_no_partial_file_is_left_behind(tmp_path: Path) -> None:
    target = tmp_path / "export.json"

    write_export(
        build_export([_row("a", "2026-12-01T00:00:00Z")]),
        target,
        generated_at=_GENERATED_AT,
    )

    assert list(tmp_path.glob("*.partial")) == []


def test_the_export_never_mutates_the_rows_it_reads() -> None:
    """The export takes rows and returns rows; it holds no store handle."""
    rows = [_row("a", "2026-12-01T00:00:00Z")]
    before = json.dumps(rows, sort_keys=True)

    build_export(rows)

    assert json.dumps(rows, sort_keys=True) == before
