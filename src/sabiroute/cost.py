"""FS-003: cost provenance and budget reconciliation.

Three different quantities exist in this system and are easy to confuse: the
byte-based worst-case quote used for admission (``estimated_config``), the
config-price calculation from actual tokens (``actual_config_price``), and a
reservation/settlement ledger. This module labels every stored cost with its
provenance and keeps unknown as unknown.

The rules it enforces, from the accepted spec (``FS-003_cost_provenance.md``):

* ``cost_usd = 0`` only ever means a *measured* zero-token or zero-price
  request. Null means unknown. Nothing here defaults a null cost to zero.
* The three figures are never summed, ratioed or tiled together.
* A currency disagreement makes the cost unknown rather than silently
  comparing two units.
* ``provider_reported`` is defined but never written: no verified source
  exists at the pinned LiteLLM version (spec Q2).

The module is pure: it takes prices and token counts and returns a label. No
database, no clock, no I/O, so every branch is reachable in a unit test.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

#: Cost came from the worst-case admission quote. Written at admission.
COST_SOURCE_ESTIMATED_CONFIG = "estimated_config"
#: Cost came from tokens multiplied by explicit per-deployment config prices.
COST_SOURCE_ACTUAL_CONFIG_PRICE = "actual_config_price"
#: A cost the provider itself reported. Defined for the vocabulary, never
#: written: spec Q2 keeps it unused until a verified source exists.
COST_SOURCE_PROVIDER_REPORTED = "provider_reported"
#: Explicitly not known. Any null cost carries this label.
COST_SOURCE_UNKNOWN = "unknown"
#: FS-010 phase 41: the call ran on a local model, so it carries no provider
#: cost. This is a real zero, not an unknown, and it is deliberately its own
#: source: summing it into cloud spend would understate what the cloud cost,
#: and calling it a free cloud call would overstate local capacity (spec §7).
COST_SOURCE_LOCAL = "local"

COST_SOURCES: tuple[str, ...] = (
    COST_SOURCE_ESTIMATED_CONFIG,
    COST_SOURCE_ACTUAL_CONFIG_PRICE,
    COST_SOURCE_PROVIDER_REPORTED,
    COST_SOURCE_UNKNOWN,
    COST_SOURCE_LOCAL,
)

#: Why an actual cost could not be computed. Recorded for operators rather than
#: collapsed into a bare NULL, because "no price configured" and "usage unknown"
#: are different problems with different fixes.
REASON_PRICES_KNOWN = "prices_known"
REASON_NO_ATTEMPTS = "no_attempts"
REASON_UNKNOWN_USAGE = "unknown_usage"
REASON_MISSING_INPUT_PRICE = "missing_input_price"
REASON_MISSING_OUTPUT_PRICE = "missing_output_price"
REASON_CURRENCY_MISMATCH = "currency_mismatch"


@dataclass(frozen=True)
class CostProvenance:
    """One cost figure together with where it came from.

    ``cost_usd`` is ``None`` exactly when ``cost_source`` is
    :data:`COST_SOURCE_UNKNOWN`. ``reason`` explains a null so the operator can
    tell a missing price from unknown usage.
    """

    cost_usd: Decimal | None
    cost_source: str
    currency: str | None = None
    price_version: str | None = None
    reason: str = REASON_PRICES_KNOWN
    #: True when this request's attempts disagreed about currency.
    currency_mismatch: bool = False

    def __post_init__(self) -> None:
        if (self.cost_usd is None) != (self.cost_source == COST_SOURCE_UNKNOWN):
            raise ValueError(
                "a null cost must carry cost_source='unknown' and a known cost "
                "must carry a real source"
            )
        if self.cost_source not in COST_SOURCES:
            raise ValueError(f"unknown cost_source: {self.cost_source!r}")


def _normalise_currency(value: Any) -> str | None:
    """Return an upper-case 3-letter code, or None when unknown.

    Anything that is not a plausible currency code becomes ``None`` rather than
    being coerced: a malformed unit is an unknown unit, not USD.
    """
    if value is None:
        return None
    text = str(value).strip().upper()
    if len(text) != 3 or not text.isalpha():
        return None
    return text


def _price(value: Any) -> Decimal | None:
    """Parse a config price, rejecting non-finite and negative values."""
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except Exception:
        return None
    if not parsed.is_finite() or parsed < 0:
        return None
    return parsed


def effective_currency(
    *,
    config_default: str | None,
    deployment_currency: str | None,
) -> str | None:
    """The unit one deployment's prices are quoted in.

    The per-deployment value wins over the account default. Null at both levels
    means unknown, never USD.
    """
    return _normalise_currency(deployment_currency) or _normalise_currency(
        config_default
    )


def known_cost(
    cost_usd: Decimal | None,
    *,
    cost_source: str,
    currency: str | None,
    price_version: str | None = None,
) -> CostProvenance:
    """Label a cost that was computed from a real source."""
    return CostProvenance(
        cost_usd=cost_usd,
        cost_source=cost_source,
        currency=_normalise_currency(currency),
        price_version=price_version,
    )


def unknown_cost(
    reason: str,
    *,
    currency: str | None = None,
    price_version: str | None = None,
    currency_mismatch: bool = False,
) -> CostProvenance:
    """Label a cost that is not known, keeping the reason and never zeroing it."""
    return CostProvenance(
        cost_usd=None,
        cost_source=COST_SOURCE_UNKNOWN,
        currency=_normalise_currency(currency),
        price_version=price_version,
        reason=reason,
        currency_mismatch=currency_mismatch,
    )


def resolve_actual_cost(
    parts: Iterable[
        tuple[str, Any, Any, int | None, int | None, Any, Any]
    ],
    *,
    has_unknown_usage: bool,
    config_currency: str | None,
) -> CostProvenance:
    """Compute actual cost from tokens and explicit config prices.

    ``parts`` yields ``(deployment, input_price, output_price, prompt_tokens,
    completion_tokens, deployment_currency, price_version)`` per attempted
    deployment.

    Returns a labelled :class:`CostProvenance`. A missing price, unknown usage
    or currency disagreement yields ``cost_usd=None`` with
    :data:`COST_SOURCE_UNKNOWN` — never zero.
    """
    if has_unknown_usage:
        return unknown_cost(REASON_UNKNOWN_USAGE)

    total = Decimal(0)
    seen = 0
    currencies: set[str | None] = set()
    versions: set[str | None] = set()

    for (
        _deployment,
        raw_input_price,
        raw_output_price,
        prompt,
        completion,
        deployment_currency,
        price_version,
    ) in parts:
        seen += 1
        input_price = _price(raw_input_price)
        output_price = _price(raw_output_price)
        if input_price is None:
            return unknown_cost(REASON_MISSING_INPUT_PRICE)
        if output_price is None:
            return unknown_cost(REASON_MISSING_OUTPUT_PRICE)
        if prompt is None or completion is None:
            return unknown_cost(REASON_UNKNOWN_USAGE)
        total += (
            Decimal(prompt) * input_price + Decimal(completion) * output_price
        ) / Decimal(1_000_000)
        resolved = effective_currency(
            config_default=config_currency,
            deployment_currency=deployment_currency,
        )
        # Spec line 132: a deployment priced in a unit other than the deployment
        # default cannot be recorded as a single figure. Compare the two names
        # directly rather than letting the deployment silently win.
        declared = _normalise_currency(config_currency)
        if declared is not None and resolved is not None and declared != resolved:
            return unknown_cost(REASON_CURRENCY_MISMATCH, currency_mismatch=True)
        currencies.add(resolved)
        versions.add(price_version)

    if seen == 0:
        return unknown_cost(REASON_NO_ATTEMPTS)

    if len(currencies) > 1:
        # Two units cannot be added. The row's cost becomes unknown and the
        # caller increments the mismatch counter, per spec line 132.
        return unknown_cost(REASON_CURRENCY_MISMATCH, currency_mismatch=True)

    currency = next(iter(currencies))
    version = next(iter(versions)) if len(versions) == 1 else None
    return known_cost(
        total,
        cost_source=COST_SOURCE_ACTUAL_CONFIG_PRICE,
        currency=currency,
        price_version=version,
    )


__all__ = [
    "COST_SOURCES",
    "COST_SOURCE_ACTUAL_CONFIG_PRICE",
    "COST_SOURCE_ESTIMATED_CONFIG",
    "COST_SOURCE_LOCAL",
    "COST_SOURCE_PROVIDER_REPORTED",
    "COST_SOURCE_UNKNOWN",
    "CostProvenance",
    "REASON_CURRENCY_MISMATCH",
    "REASON_MISSING_INPUT_PRICE",
    "REASON_MISSING_OUTPUT_PRICE",
    "REASON_NO_ATTEMPTS",
    "REASON_PRICES_KNOWN",
    "REASON_UNKNOWN_USAGE",
    "effective_currency",
    "known_cost",
    "resolve_actual_cost",
    "unknown_cost",
]
