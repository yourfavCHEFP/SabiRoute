"""P-8 slice 1 (phase 56) — the append-only credit ledger.

Per ``docs/planning/parking-lot/P-8_credits_payments.md`` §1 and §4:

* Append-only per tenant: grant, spend, refund, adjustment.
* Corrections supersede, never overwrite (FS-011 pattern).
* Balance is computed at read time, never stored.
* No payment processing anywhere (D-P8-A); no credit row ever authorises
  a request — the ledger records, budgets decide.
"""

from __future__ import annotations

import pytest

from sabiroute.credits import CreditLedger, EntryKind, LedgerError


def test_grant_spend_refund_balance_at_read_time() -> None:
    ledger = CreditLedger()
    ledger.append(tenant_id="acme", kind=EntryKind.GRANT, amount_micro_usd=1_000_000)
    ledger.append(
        tenant_id="acme",
        kind=EntryKind.SPEND,
        amount_micro_usd=250_000,
        reference="req-1",
    )
    ledger.append(tenant_id="acme", kind=EntryKind.REFUND, amount_micro_usd=50_000)
    assert ledger.balance_micro_usd("acme") == 800_000


def test_balance_of_unknown_tenant_is_zero() -> None:
    assert CreditLedger().balance_micro_usd("nobody") == 0


def test_tenants_do_not_share_a_balance() -> None:
    ledger = CreditLedger()
    ledger.append(tenant_id="acme", kind=EntryKind.GRANT, amount_micro_usd=100)
    ledger.append(tenant_id="globex", kind=EntryKind.GRANT, amount_micro_usd=7)
    assert ledger.balance_micro_usd("acme") == 100
    assert ledger.balance_micro_usd("globex") == 7


def test_negative_balance_is_reported_not_hidden() -> None:
    ledger = CreditLedger()
    ledger.append(tenant_id="acme", kind=EntryKind.SPEND, amount_micro_usd=5)
    assert ledger.balance_micro_usd("acme") == -5


def test_adjustment_carries_its_own_sign() -> None:
    ledger = CreditLedger()
    ledger.append(tenant_id="acme", kind=EntryKind.GRANT, amount_micro_usd=100)
    ledger.append(tenant_id="acme", kind=EntryKind.ADJUSTMENT, amount_micro_usd=-30)
    ledger.append(tenant_id="acme", kind=EntryKind.ADJUSTMENT, amount_micro_usd=10)
    assert ledger.balance_micro_usd("acme") == 80


@pytest.mark.parametrize("amount", [0, -1, 1.5, True, "100"])
def test_non_positive_or_non_int_amounts_are_refused(amount: object) -> None:
    ledger = CreditLedger()
    with pytest.raises(LedgerError) as excinfo:
        ledger.append(
            tenant_id="acme",
            kind=EntryKind.GRANT,
            amount_micro_usd=amount,  # type: ignore[arg-type]
        )
    assert excinfo.value.kind == "invalid_amount"
    assert ledger.entries("acme") == []


def test_zero_adjustment_is_refused() -> None:
    with pytest.raises(LedgerError):
        CreditLedger().append(tenant_id="acme", kind=EntryKind.ADJUSTMENT, amount_micro_usd=0)


def test_blank_tenant_is_refused() -> None:
    with pytest.raises(LedgerError) as excinfo:
        CreditLedger().append(tenant_id="  ", kind=EntryKind.GRANT, amount_micro_usd=1)
    assert excinfo.value.kind == "invalid_tenant"


def test_correction_supersedes_and_retains_the_original() -> None:
    ledger = CreditLedger()
    original = ledger.append(
        tenant_id="acme",
        kind=EntryKind.SPEND,
        amount_micro_usd=400,
        reference="req-9",
    )
    corrected = ledger.correct(original.entry_id, amount_micro_usd=-250)

    # Original retained, untouched.
    retained = ledger.get(original.entry_id)
    assert retained is not None
    assert retained.amount_micro_usd == 400
    assert ledger.is_superseded(original.entry_id)
    assert corrected.supersedes is not None
    # Net effect is the corrected spend of 250.
    assert ledger.balance_micro_usd("acme") == -250
    assert len(ledger.entries("acme")) == 3


def test_double_correction_is_refused() -> None:
    ledger = CreditLedger()
    entry = ledger.append(tenant_id="acme", kind=EntryKind.GRANT, amount_micro_usd=10)
    ledger.correct(entry.entry_id, amount_micro_usd=20)
    with pytest.raises(LedgerError) as excinfo:
        ledger.correct(entry.entry_id, amount_micro_usd=30)
    assert excinfo.value.kind == "already_superseded"


def test_correction_of_unknown_entry_is_refused() -> None:
    with pytest.raises(LedgerError) as excinfo:
        CreditLedger().correct("nope", amount_micro_usd=1)
    assert excinfo.value.kind == "unknown_entry"


def test_supersedes_must_name_a_row_of_the_same_tenant() -> None:
    ledger = CreditLedger()
    entry = ledger.append(tenant_id="acme", kind=EntryKind.GRANT, amount_micro_usd=10)
    with pytest.raises(LedgerError) as excinfo:
        ledger.append(
            tenant_id="globex",
            kind=EntryKind.ADJUSTMENT,
            amount_micro_usd=-10,
            supersedes=entry.entry_id,
        )
    assert excinfo.value.kind == "unknown_entry"


def test_ledger_is_bounded_per_tenant() -> None:
    ledger = CreditLedger(max_entries_per_tenant=2)
    ledger.append(tenant_id="acme", kind=EntryKind.GRANT, amount_micro_usd=1)
    ledger.append(tenant_id="acme", kind=EntryKind.GRANT, amount_micro_usd=1)
    with pytest.raises(LedgerError) as excinfo:
        ledger.append(tenant_id="acme", kind=EntryKind.GRANT, amount_micro_usd=1)
    assert excinfo.value.kind == "ledger_full"
    # The bound is per tenant: another tenant still appends.
    ledger.append(tenant_id="globex", kind=EntryKind.GRANT, amount_micro_usd=1)


def test_entry_dict_round_trips_the_row() -> None:
    ledger = CreditLedger()
    entry = ledger.append(
        tenant_id="acme",
        kind=EntryKind.SPEND,
        amount_micro_usd=25,
        reference="req-3",
    )
    row = entry.as_dict()
    assert row["kind"] == "spend"
    assert row["signed_amount_micro_usd"] == -25
    assert row["reference"] == "req-3"
    assert row["tenant_id"] == "acme"
