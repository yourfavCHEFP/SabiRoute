"""P-8 (phase 56) slice 3 — the A2A payment hook: interface only, off by default.

D-P8-C: the hook stays off until a recorded contracts / tax / fraud review
exists. This module is the interface that review would unlock, and nothing
more:

* **Off by default.** ``A2AHookSettings.enabled`` is ``False``; a disabled
  hook refuses every call with ``disabled`` and never touches a ledger.
* **A review record is required.** Even when enabled, a call without a
  recorded review (an id, a reviewer, a date) is refused with
  ``review_required``. The hook does not accept "trust me" as a review.
* **No processor is called.** There is no HTTP client here, no SDK, no
  credentials. ``settle`` records the *intent* to settle and returns a
  refusal or a plan; a real integration is a separate, reviewed change.
* **Money is integer micro-USD**, and a settlement never invents an amount:
  an unknown or non-positive amount is refused, not rounded to zero.

The ledger stays the source of truth: a settlement that is allowed appends
one ``SPEND`` entry through the slice-1 ``CreditLedger``, so the balance is
still computed at read time from an append-only trail.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from ..credits import CreditLedger, EntryKind

MICRO = Decimal(1_000_000)


class A2ARefusal(StrEnum):
    """Closed set of reasons the hook will not settle."""

    #: The hook is off (the default).
    DISABLED = "disabled"
    #: No recorded contracts / tax / fraud review.
    REVIEW_REQUIRED = "review_required"
    #: The review record is present but incomplete or malformed.
    REVIEW_INVALID = "review_invalid"
    #: The amount is missing, unparseable, or not positive.
    INVALID_AMOUNT = "invalid_amount"
    #: The tenant is missing or malformed.
    INVALID_TENANT = "invalid_tenant"


@dataclass(frozen=True)
class ReviewRecord:
    """The recorded review D-P8-C requires before the hook may settle."""

    review_id: str
    reviewer: str
    reviewed_on: date
    scope: str = "contracts,tax,fraud"

    def is_complete(self) -> bool:
        """A review is complete only when every field is present and real."""
        if not self.review_id.strip() or not self.reviewer.strip():
            return False
        if not isinstance(self.reviewed_on, date):
            return False
        required = {"contracts", "tax", "fraud"}
        covered = {part.strip() for part in self.scope.split(",") if part.strip()}
        return required <= covered

    def as_dict(self) -> dict[str, Any]:
        return {
            "review_id": self.review_id,
            "reviewer": self.reviewer,
            "reviewed_on": self.reviewed_on.isoformat(),
            "scope": self.scope,
        }


@dataclass(frozen=True)
class A2AHookSettings:
    """Off by default. ``enabled`` alone is not enough to settle."""

    enabled: bool = False
    review: ReviewRecord | None = None


@dataclass(frozen=True)
class SettlementResult:
    """A refusal, or the ledger entry a settlement appended."""

    settled: bool
    refusal: A2ARefusal | None = None
    detail: str | None = None
    entry_id: str | None = None
    amount_micro_usd: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "settled": self.settled,
            "refusal": self.refusal.value if self.refusal is not None else None,
            "detail": self.detail,
            "entry_id": self.entry_id,
            "amount_micro_usd": self.amount_micro_usd,
        }


def _micro(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount <= 0:
        return None
    return int((amount * MICRO).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


class A2AHook:
    """The interface a reviewed integration would implement. Refuses by default."""

    def __init__(self, settings: A2AHookSettings | None = None) -> None:
        self.settings = settings or A2AHookSettings()

    @property
    def enabled(self) -> bool:
        return self.settings.enabled

    def status(self) -> dict[str, Any]:
        """What the hook would do right now, and why. Never a secret."""
        review = self.settings.review
        return {
            "enabled": self.settings.enabled,
            "review": review.as_dict() if review is not None else None,
            "review_complete": review.is_complete() if review is not None else False,
            "processor_configured": False,
        }

    def settle(
        self,
        ledger: CreditLedger,
        *,
        tenant_id: Any,
        amount_usd: Any,
        reference: str | None = None,
    ) -> SettlementResult:
        """Settle one A2A payment, or refuse with a named reason.

        The order of checks is deliberate: the hook is off unless enabled,
        and even enabled it will not settle without a complete review. Only
        then is the amount examined, so a disabled hook never reports an
        amount-shaped error that could be mistaken for a near-miss.
        """
        if not self.settings.enabled:
            return SettlementResult(settled=False, refusal=A2ARefusal.DISABLED)
        review = self.settings.review
        if review is None:
            return SettlementResult(settled=False, refusal=A2ARefusal.REVIEW_REQUIRED)
        if not review.is_complete():
            return SettlementResult(
                settled=False,
                refusal=A2ARefusal.REVIEW_INVALID,
                detail="the review record is incomplete",
            )
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            return SettlementResult(settled=False, refusal=A2ARefusal.INVALID_TENANT)
        amount = _micro(amount_usd)
        if amount is None:
            return SettlementResult(
                settled=False,
                refusal=A2ARefusal.INVALID_AMOUNT,
                detail="the amount must be a positive, exact decimal",
            )
        entry = ledger.append(
            tenant_id=tenant_id.strip(),
            kind=EntryKind.SPEND,
            amount_micro_usd=amount,
            reference=reference,
        )
        return SettlementResult(
            settled=True,
            entry_id=entry.entry_id,
            amount_micro_usd=amount,
        )


__all__ = [
    "A2AHook",
    "A2AHookSettings",
    "A2ARefusal",
    "ReviewRecord",
    "SettlementResult",
]
