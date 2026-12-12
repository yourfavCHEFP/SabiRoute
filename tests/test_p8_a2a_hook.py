"""P-8 slice 3 (phase 56) — the A2A hook: off by default, review-gated.

Per ``docs/planning/parking-lot/P-8_credits_payments.md`` §3-§4:

* The hook is off by default and a test proves it.
* No payment processor is called; the hook refuses without a review record.
* A settlement that is allowed lands in the append-only ledger.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from sabiroute.credits import CreditLedger, EntryKind
from sabiroute.payments import A2AHook, A2AHookSettings, A2ARefusal, ReviewRecord

REVIEW = ReviewRecord(
    review_id="REV-2026-12-11",
    reviewer="owner",
    reviewed_on=date(2026, 12, 11),
)


def _hook(**overrides: object) -> A2AHook:
    settings: dict[str, object] = {"enabled": True, "review": REVIEW}
    settings.update(overrides)
    return A2AHook(A2AHookSettings(**settings))  # type: ignore[arg-type]


# --- off by default -------------------------------------------------------


def test_the_hook_is_off_by_default() -> None:
    hook = A2AHook()

    assert hook.enabled is False
    assert hook.status()["enabled"] is False
    assert hook.status()["processor_configured"] is False


def test_a_disabled_hook_refuses_and_touches_no_ledger() -> None:
    ledger = CreditLedger()
    result = A2AHook().settle(ledger, tenant_id="acme", amount_usd=Decimal("10"))

    assert result.settled is False
    assert result.refusal is A2ARefusal.DISABLED
    assert ledger.balance_micro_usd("acme") == 0
    assert ledger.entries("acme") == []


# --- the review gate ------------------------------------------------------


def test_an_enabled_hook_without_a_review_is_refused() -> None:
    ledger = CreditLedger()
    result = _hook(review=None).settle(ledger, tenant_id="acme", amount_usd=Decimal("10"))

    assert result.settled is False
    assert result.refusal is A2ARefusal.REVIEW_REQUIRED
    assert ledger.entries("acme") == []


@pytest.mark.parametrize(
    "review",
    [
        ReviewRecord(review_id="", reviewer="owner", reviewed_on=date(2026, 12, 11)),
        ReviewRecord(review_id="R", reviewer="  ", reviewed_on=date(2026, 12, 11)),
        ReviewRecord(review_id="R", reviewer="owner", reviewed_on=date(2026, 12, 11), scope="tax"),
    ],
)
def test_an_incomplete_review_is_refused(review: ReviewRecord) -> None:
    ledger = CreditLedger()
    result = _hook(review=review).settle(ledger, tenant_id="acme", amount_usd=Decimal("10"))

    assert result.settled is False
    assert result.refusal is A2ARefusal.REVIEW_INVALID
    assert ledger.entries("acme") == []


def test_a_complete_review_covers_contracts_tax_and_fraud() -> None:
    assert REVIEW.is_complete() is True
    assert _hook().status()["review_complete"] is True


# --- amounts --------------------------------------------------------------


@pytest.mark.parametrize("amount", [None, 0, Decimal("0"), "-1", "x", True, float("nan")])
def test_an_unreal_amount_is_refused(amount: object) -> None:
    ledger = CreditLedger()
    result = _hook().settle(ledger, tenant_id="acme", amount_usd=amount)

    assert result.settled is False
    assert result.refusal is A2ARefusal.INVALID_AMOUNT
    assert ledger.entries("acme") == []


@pytest.mark.parametrize("tenant", ["", "   ", None, 42])
def test_an_invalid_tenant_is_refused(tenant: object) -> None:
    ledger = CreditLedger()
    result = _hook().settle(ledger, tenant_id=tenant, amount_usd=Decimal("10"))

    assert result.settled is False
    assert result.refusal is A2ARefusal.INVALID_TENANT


# --- settlement -----------------------------------------------------------


def test_an_allowed_settlement_appends_one_spend() -> None:
    ledger = CreditLedger()
    ledger.append(tenant_id="acme", kind=EntryKind.GRANT, amount_micro_usd=50_000_000)

    result = _hook().settle(
        ledger, tenant_id="acme", amount_usd=Decimal("12.50"), reference="a2a-1"
    )

    assert result.settled is True
    assert result.refusal is None
    assert result.amount_micro_usd == 12_500_000
    assert result.entry_id is not None
    assert ledger.balance_micro_usd("acme") == 50_000_000 - 12_500_000
    assert [entry.kind for entry in ledger.entries("acme")] == [
        EntryKind.GRANT,
        EntryKind.SPEND,
    ]


def test_a_settlement_result_carries_no_secret() -> None:
    ledger = CreditLedger()
    result = _hook().settle(ledger, tenant_id="acme", amount_usd=Decimal("1"))
    assert set(result.as_dict()) == {
        "settled",
        "refusal",
        "detail",
        "entry_id",
        "amount_micro_usd",
    }
