"""P-8 slice 2 (phase 56) — margin over cost provenance.

Per ``docs/planning/parking-lot/P-8_credits_payments.md`` §2 and §4:

* Margin is applied to billing, not routing.
* An unknown cost is never billed as zero.
* The cost basis travels with the result.
* Rounding is named, never hidden.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from sabiroute.credits import CreditLedger, EntryKind
from sabiroute.margins import MarginError, bill_resale, price_with_margin


def _price(**overrides: object):
    base: dict[str, object] = {
        "tenant_id": "acme",
        "cost_usd": Decimal("0.10"),
        "margin_rate": Decimal("0.20"),
        "cost_basis": "actual",
    }
    base.update(overrides)
    return price_with_margin(**base)  # type: ignore[arg-type]


# --- pricing --------------------------------------------------------------


def test_margin_is_added_to_the_recorded_cost() -> None:
    result = _price()

    assert result.cost_micro_usd == 100_000
    assert result.margin_micro_usd == 20_000
    assert result.billable_micro_usd == 120_000


def test_a_zero_margin_bills_the_cost_exactly() -> None:
    result = _price(margin_rate=Decimal("0"))

    assert result.margin_micro_usd == 0
    assert result.billable_micro_usd == result.cost_micro_usd


def test_the_cost_basis_travels_with_the_result() -> None:
    assert _price(cost_basis="estimated").cost_basis == "estimated"
    assert _price().cost_basis == "actual"
    assert _price().basis_known is True


def test_string_and_int_costs_are_accepted_exactly() -> None:
    assert _price(cost_usd="0.25").cost_micro_usd == 250_000
    assert _price(cost_usd=1).cost_micro_usd == 1_000_000


def test_a_fractional_cent_rounds_half_up() -> None:
    result = _price(cost_usd=Decimal("0.0000015"), margin_rate=Decimal("0"))

    assert result.cost_micro_usd == 2


def test_the_margin_remainder_is_reported_not_dropped() -> None:
    # 3 micro-USD at 33% = 0.99 -> 1, remainder -0.01.
    result = _price(cost_usd=Decimal("0.000003"), margin_rate=Decimal("0.33"))

    assert result.margin_micro_usd == 1
    assert result.rounding_remainder_micro_usd == Decimal("-0.01")
    assert result.billable_micro_usd == 4


# --- refusals -------------------------------------------------------------


@pytest.mark.parametrize("basis", ["unknown", "", None, "ACTUAL"])
def test_an_unknown_cost_basis_is_refused_not_billed_as_zero(basis: object) -> None:
    with pytest.raises(MarginError) as excinfo:
        _price(cost_basis=basis)

    assert excinfo.value.kind == "unknown_cost"


@pytest.mark.parametrize("rate", [Decimal("-0.1"), "-0.5", -1])
def test_a_negative_margin_is_refused(rate: object) -> None:
    with pytest.raises(MarginError) as excinfo:
        _price(margin_rate=rate)

    assert excinfo.value.kind == "negative_margin"


@pytest.mark.parametrize("rate", [0.2, 0.0, float("nan"), True, None])
def test_an_inexact_or_missing_rate_is_refused(rate: object) -> None:
    with pytest.raises(MarginError) as excinfo:
        _price(margin_rate=rate)

    assert excinfo.value.kind == "invalid_rate"


@pytest.mark.parametrize("cost", [0.1, None, True, "not-a-number"])
def test_an_inexact_or_missing_cost_is_refused(cost: object) -> None:
    with pytest.raises(MarginError) as excinfo:
        _price(cost_usd=cost)

    assert excinfo.value.kind == "unknown_cost"


def test_a_negative_cost_is_refused() -> None:
    with pytest.raises(MarginError) as excinfo:
        _price(cost_usd=Decimal("-0.01"))

    assert excinfo.value.kind == "negative_cost"


@pytest.mark.parametrize("tenant", ["", "   ", None, 42])
def test_an_invalid_tenant_is_refused(tenant: object) -> None:
    with pytest.raises(MarginError) as excinfo:
        _price(tenant_id=tenant)

    assert excinfo.value.kind == "invalid_tenant"


# --- ledger integration ---------------------------------------------------


def test_billing_appends_the_billable_amount_as_a_spend() -> None:
    ledger = CreditLedger()
    ledger.append(tenant_id="acme", kind=EntryKind.GRANT, amount_micro_usd=1_000_000)

    result = bill_resale(
        ledger,
        tenant_id="acme",
        cost_usd=Decimal("0.10"),
        margin_rate=Decimal("0.20"),
        cost_basis="actual",
        reference="req-1",
    )

    assert result.billable_micro_usd == 120_000
    assert ledger.balance_micro_usd("acme") == 1_000_000 - 120_000


def test_a_refused_pricing_leaves_no_ledger_line() -> None:
    ledger = CreditLedger()

    with pytest.raises(MarginError):
        bill_resale(
            ledger,
            tenant_id="acme",
            cost_usd=Decimal("0.10"),
            margin_rate=Decimal("-0.1"),
            cost_basis="actual",
        )

    assert ledger.balance_micro_usd("acme") == 0
    assert ledger.entries("acme") == []
