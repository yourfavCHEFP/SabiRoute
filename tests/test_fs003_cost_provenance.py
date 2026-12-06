"""FS-003 cost provenance: the labelling matrix and the migration.

Behaviour under test: ``sabiroute.cost.resolve_actual_cost`` and the
``sabiroute_request_usage`` column additions in ``sabiroute.security.store``.

The load-bearing assertions are the ones that stop an unknown becoming a zero:
a missing price, unknown usage or currency disagreement must yield a null cost
labelled ``unknown``, while a *measured* zero keeps a real source.

Existing coverage: ``tests/test_fs003_cost_reconciliation.py`` covers the read
surface; nothing covered the labelling matrix or the backfill.

User's verbatim instruction: "Unknown price stays unknown, never zero. USD only,
provider_reported unused, owner-supplied price_version label."
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from sabiroute.cost import (
    COST_SOURCE_ACTUAL_CONFIG_PRICE,
    COST_SOURCE_UNKNOWN,
    REASON_CURRENCY_MISMATCH,
    REASON_MISSING_INPUT_PRICE,
    REASON_MISSING_OUTPUT_PRICE,
    REASON_UNKNOWN_USAGE,
    effective_currency,
    resolve_actual_cost,
)
from sabiroute.security.store import _REQUEST_USAGE, ensure_schema


def _parts(
    *,
    input_price=None,
    output_price=None,
    prompt=10,
    completion=5,
    currency=None,
    version="prices-2026-12-v1",
):
    return [("primary", input_price, output_price, prompt, completion, currency, version)]


def test_known_prices_label_actual_config_price() -> None:
    result = resolve_actual_cost(
        _parts(input_price=Decimal("1"), output_price=Decimal("2")),
        has_unknown_usage=False,
        config_currency="usd",
    )
    assert result.cost_source == COST_SOURCE_ACTUAL_CONFIG_PRICE
    assert result.currency == "USD"
    assert result.price_version == "prices-2026-12-v1"
    assert result.cost_usd == (Decimal(10) * Decimal(1) + Decimal(5) * Decimal(2)) / Decimal(
        1_000_000
    )


def test_missing_input_price_is_unknown_not_zero() -> None:
    result = resolve_actual_cost(
        _parts(input_price=None, output_price=Decimal("2")),
        has_unknown_usage=False,
        config_currency=None,
    )
    assert result.cost_usd is None
    assert result.cost_source == COST_SOURCE_UNKNOWN
    assert result.reason == REASON_MISSING_INPUT_PRICE


def test_missing_output_price_is_unknown_not_zero() -> None:
    result = resolve_actual_cost(
        _parts(input_price=Decimal("1"), output_price=None),
        has_unknown_usage=False,
        config_currency=None,
    )
    assert result.cost_usd is None
    assert result.reason == REASON_MISSING_OUTPUT_PRICE


def test_unknown_usage_is_unknown_not_zero() -> None:
    result = resolve_actual_cost(
        _parts(input_price=Decimal("1"), output_price=Decimal("2")),
        has_unknown_usage=True,
        config_currency=None,
    )
    assert result.cost_usd is None
    assert result.reason == REASON_UNKNOWN_USAGE


def test_measured_zero_keeps_a_real_source() -> None:
    """A real zero-token request is a measurement, not an absence."""
    result = resolve_actual_cost(
        _parts(input_price=Decimal("1"), output_price=Decimal("2"), prompt=0, completion=0),
        has_unknown_usage=False,
        config_currency="usd",
    )
    assert result.cost_usd == Decimal("0")
    assert result.cost_source == COST_SOURCE_ACTUAL_CONFIG_PRICE


def test_currency_disagreement_is_unknown_and_flagged() -> None:
    result = resolve_actual_cost(
        [
            ("a", Decimal("1"), Decimal("2"), 1, 1, "USD", None),
            ("b", Decimal("1"), Decimal("2"), 1, 1, "EUR", None),
        ],
        has_unknown_usage=False,
        config_currency=None,
    )
    assert result.cost_usd is None
    assert result.reason == REASON_CURRENCY_MISMATCH
    assert result.currency_mismatch is True


def test_null_currency_is_never_implied_usd() -> None:
    result = resolve_actual_cost(
        _parts(input_price=Decimal("1"), output_price=Decimal("2"), currency=None),
        has_unknown_usage=False,
        config_currency=None,
    )
    assert result.cost_source == COST_SOURCE_ACTUAL_CONFIG_PRICE
    assert result.currency is None


def test_invalid_currency_is_treated_as_unknown() -> None:
    assert effective_currency(config_default="dollars", deployment_currency=None) is None


def test_new_columns_default_to_unknown_and_leave_existing_columns_untouched() -> None:
    """Rows written after the migration default to unknown with no currency."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    ensure_schema(engine, groups="full")

    now = datetime.now(UTC)
    with engine.begin() as connection:
        connection.execute(
            _REQUEST_USAGE.insert().values(
                request_id="legacy-1",
                key_id="k",
                project_id="p",
                created_at=now,
                actual_cost_usd=Decimal("0.25"),
                estimated_cost_usd=Decimal("0.30"),
            )
        )
        connection.execute(
            _REQUEST_USAGE.insert().values(
                request_id="legacy-2",
                key_id="k",
                project_id="p",
                created_at=now,
                actual_cost_usd=None,
                estimated_cost_usd=Decimal("0.30"),
            )
        )

    with engine.connect() as connection:
        rows = {row.request_id: row for row in connection.execute(select(_REQUEST_USAGE)).all()}

    # The backfill runs when the column is created, which is before these rows
    # exist, so a fresh insert keeps the column default 'unknown'.
    assert rows["legacy-1"].cost_source == COST_SOURCE_UNKNOWN
    assert rows["legacy-2"].cost_source == COST_SOURCE_UNKNOWN
    # The pre-existing cost columns are untouched by the migration.
    assert rows["legacy-1"].actual_cost_usd == Decimal("0.25")
    assert rows["legacy-1"].estimated_cost_usd == Decimal("0.30")
    assert rows["legacy-1"].currency is None


def test_backfill_labels_only_rows_with_a_real_actual_cost() -> None:
    """The one-time backfill flips only actual_cost rows, and only on cost_source."""
    from sabiroute.security.store import _backfill_cost_source

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    ensure_schema(engine, groups="full")
    now = datetime.now(UTC)
    with engine.begin() as connection:
        connection.execute(
            _REQUEST_USAGE.insert().values(
                request_id="bf-1",
                key_id="k",
                project_id="p",
                created_at=now,
                actual_cost_usd=Decimal("0.25"),
                estimated_cost_usd=Decimal("0.30"),
                cost_source=COST_SOURCE_UNKNOWN,
            )
        )
        connection.execute(
            _REQUEST_USAGE.insert().values(
                request_id="bf-2",
                key_id="k",
                project_id="p",
                created_at=now,
                actual_cost_usd=None,
                estimated_cost_usd=Decimal("0.30"),
                cost_source=COST_SOURCE_UNKNOWN,
            )
        )

    with engine.begin() as connection:
        _backfill_cost_source(connection)

    with engine.connect() as connection:
        rows = {r.request_id: r for r in connection.execute(select(_REQUEST_USAGE)).all()}

    assert rows["bf-1"].cost_source == COST_SOURCE_ACTUAL_CONFIG_PRICE
    assert rows["bf-2"].cost_source == COST_SOURCE_UNKNOWN  # null stays unknown
    assert rows["bf-1"].actual_cost_usd == Decimal("0.25")  # cost column untouched
    assert rows["bf-2"].actual_cost_usd is None  # never zeroed
