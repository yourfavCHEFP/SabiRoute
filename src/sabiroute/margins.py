"""P-8 (phase 56) slice 2 — reseller margin over cost provenance.

Slice 1 is the ledger. This slice prices a resale: given the cost SabiRoute
recorded for a request and the margin the reseller configured, it computes
what the tenant is billed.

Rules:

* **Margin is billing-only (D-P8-B).** Nothing here touches routing; the
  function takes an already-recorded cost and returns a billable amount.
* **Unknown cost is never billed as zero.** A request whose cost provenance
  is unknown raises rather than producing a $0 line, because a silent zero
  reads as "free" and understates what the operator is owed.
* **The cost basis travels with the result.** Every result names whether the
  cost was actual or estimated, so a bill can be audited back to provenance.
* **Rounding is named, not hidden.** Money is integer micro-USD; the
  remainder from applying a fractional margin is reported, never dropped
  into a neighbour's line.
* **A negative margin is a refusal, not a subsidy.** A reseller price below
  cost is a business decision that must be made explicitly, not by a sign
  error.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from .credits import CreditLedger, EntryKind

#: The two values the recorded cost provenance uses.
COST_BASIS_ACTUAL = "actual"
COST_BASIS_ESTIMATED = "estimated"
KNOWN_COST_BASES = frozenset({COST_BASIS_ACTUAL, COST_BASIS_ESTIMATED})


class MarginError(RuntimeError):
    """A refused margin computation. Carries a stable kind, never an amount."""

    def __init__(self, kind: str, detail: str = "") -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


def _parse_rate(raw: Any) -> Decimal:
    """A margin rate as an exact Decimal, or a refusal.

    Floats are refused rather than converted: a rate of 0.1 cannot be
    represented exactly, and silently using 0.1000000000000000055 would bill
    money nobody agreed to.
    """
    if isinstance(raw, bool):
        raise MarginError("invalid_rate", "bool")
    if isinstance(raw, Decimal):
        rate = raw
    elif isinstance(raw, int):
        rate = Decimal(raw)
    elif isinstance(raw, str):
        try:
            rate = Decimal(raw)
        except InvalidOperation as exc:
            raise MarginError("invalid_rate", "string") from exc
    else:
        raise MarginError("invalid_rate", type(raw).__name__)
    if not rate.is_finite():
        raise MarginError("invalid_rate", "non_finite")
    if rate < 0:
        raise MarginError("negative_margin")
    return rate


def _to_micro(cost_usd: Any) -> int:
    """A recorded cost in USD -> integer micro-USD, half-up.

    A float cost is refused: the recorded cost must arrive as Decimal, int or
    string, so the conversion is exact up to the stated rounding.
    """
    if isinstance(cost_usd, bool):
        raise MarginError("unknown_cost", "bool")
    if isinstance(cost_usd, Decimal):
        value = cost_usd
    elif isinstance(cost_usd, int):
        value = Decimal(cost_usd)
    elif isinstance(cost_usd, str):
        try:
            value = Decimal(cost_usd)
        except InvalidOperation as exc:
            raise MarginError("unknown_cost", "string") from exc
    else:
        raise MarginError("unknown_cost", type(cost_usd).__name__)
    if not value.is_finite():
        raise MarginError("unknown_cost", "non_finite")
    if value < 0:
        raise MarginError("negative_cost")
    return int((value * Decimal(1_000_000)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class MarginResult:
    """A priced resale line. Every field is provenance, never a guess."""

    tenant_id: str
    cost_micro_usd: int
    margin_micro_usd: int
    billable_micro_usd: int
    cost_basis: str
    margin_rate: Decimal
    rounding_remainder_micro_usd: Decimal

    @property
    def basis_known(self) -> bool:
        return self.cost_basis in KNOWN_COST_BASES

    def as_dict(self) -> dict[str, Any]:
        return {
            "tenant_id": self.tenant_id,
            "cost_micro_usd": self.cost_micro_usd,
            "margin_micro_usd": self.margin_micro_usd,
            "billable_micro_usd": self.billable_micro_usd,
            "cost_basis": self.cost_basis,
            "margin_rate": str(self.margin_rate),
            "rounding_remainder_micro_usd": str(self.rounding_remainder_micro_usd),
        }


def price_with_margin(
    *,
    tenant_id: str,
    cost_usd: Any,
    margin_rate: Any,
    cost_basis: str,
) -> MarginResult:
    """Price one resale line.

    ``cost_basis`` must be ``actual`` or ``estimated`` — the two values the
    cost provenance records. Anything else is an unknown cost and is refused
    rather than billed as zero.
    """
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise MarginError("invalid_tenant", "tenant_id")
    if cost_basis not in KNOWN_COST_BASES:
        raise MarginError("unknown_cost", str(cost_basis))
    cost_micro = _to_micro(cost_usd)
    rate = _parse_rate(margin_rate)
    exact = Decimal(cost_micro) * rate
    margin_micro = int(exact.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    remainder = exact - Decimal(margin_micro)
    return MarginResult(
        tenant_id=tenant_id.strip(),
        cost_micro_usd=cost_micro,
        margin_micro_usd=margin_micro,
        billable_micro_usd=cost_micro + margin_micro,
        cost_basis=cost_basis,
        margin_rate=rate,
        rounding_remainder_micro_usd=remainder,
    )


def bill_resale(
    ledger: CreditLedger,
    *,
    tenant_id: str,
    cost_usd: Any,
    margin_rate: Any,
    cost_basis: str,
    reference: str | None = None,
) -> MarginResult:
    """Price a resale line and append it to the ledger as a SPEND.

    The billable amount is what the tenant owes: cost plus margin. The entry
    is appended only after pricing succeeds, so a refused computation never
    leaves a partial line in the ledger.
    """
    priced = price_with_margin(
        tenant_id=tenant_id,
        cost_usd=cost_usd,
        margin_rate=margin_rate,
        cost_basis=cost_basis,
    )
    ledger.append(
        tenant_id=priced.tenant_id,
        kind=EntryKind.SPEND,
        amount_micro_usd=priced.billable_micro_usd,
        reference=reference,
        note=(
            f"resale: cost {priced.cost_micro_usd} + margin "
            f"{priced.margin_micro_usd} ({priced.cost_basis})"
        ),
    )
    return priced


__all__ = [
    "COST_BASIS_ACTUAL",
    "COST_BASIS_ESTIMATED",
    "KNOWN_COST_BASES",
    "MarginError",
    "MarginResult",
    "bill_resale",
    "price_with_margin",
]
