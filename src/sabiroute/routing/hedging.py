"""P-5 (phase 53) slice 1: the hedge trigger and its eligibility rules.

A hedge sends the same request to a second deployment after a delay and
takes the first answer. Slice 1 builds only the *decision* — whether a
hedge may be sent, to which deployment, and after what delay — so the
answer is testable without a network, a provider, or a request handler.
The parallel send, first-wins race and cancellation land in slice 2; the
metering and cost-cap accumulator in slice 3.

Every refusal is a named reason, because a hedge that silently never
fires is indistinguishable from a hedge that fired and lost. Refusals are
checked in a fixed order and the first one wins:

1. ``disabled`` — hedging is off, or this route is not named. Off by
   default; a route not in ``hedging.routes`` is never hedged (D-P5-A).
2. ``non_idempotent`` — tools, streaming, or an explicit write: a second
   send could double-apply a side effect (D-P5-B).
3. ``no_second_deployment`` — fewer than two distinct, healthy candidates.
4. ``no_delay_estimate`` — no fixed delay configured and the primary has
   too few latency samples for a measured p95.
5. ``unpriced_second`` — the second branch has no known price, so its
   spend cannot be capped (D-P5-C).

Nothing here sends, retries, or falls back. ``plan_hedge`` only ever
*adds* a branch to a request that is already being served normally.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from ..config.models import HedgingConfig


class HedgeReason(StrEnum):
    """Closed set of reasons a hedge decision carries."""

    #: The hedge may be sent to ``second_deployment`` after ``delay_ms``.
    ARMED = "armed"
    #: Hedging is switched off, or this route is not named in the config.
    DISABLED = "disabled"
    #: The request may not be sent twice: it carries tools, streams, or is
    #: otherwise flagged as a write.
    NON_IDEMPOTENT = "non_idempotent"
    #: Fewer than two distinct, healthy candidate deployments exist.
    NO_SECOND_DEPLOYMENT = "no_second_deployment"
    #: No fixed delay is configured and the primary has too few latency
    #: samples for a measured p95.
    NO_DELAY_ESTIMATE = "no_delay_estimate"
    #: The second branch has no known price, so its spend cannot be capped.
    UNPRICED_SECOND = "unpriced_second"


@dataclass(frozen=True, slots=True)
class HedgeRequest:
    """What the request needs, read from the request itself.

    Declared, never inferred: ``tools`` and ``streaming`` mirror the
    fields the router already sees, and ``write`` is the caller's explicit
    statement that repeating this request is not safe.
    """

    tools: bool = False
    streaming: bool = False
    write: bool = False

    @property
    def idempotent(self) -> bool:
        """True only when sending the request twice cannot double-apply."""
        return not (self.tools or self.streaming or self.write)


@dataclass(frozen=True, slots=True)
class HedgePlan:
    """The decision: whether to hedge, to which deployment, and when.

    ``armed`` is False for every refusal, so a caller can branch on one
    field. ``second_deployment`` and ``delay_ms`` are present only when
    ``armed`` is True.
    """

    armed: bool
    reason: HedgeReason
    route: str
    second_deployment: str | None = None
    delay_ms: float | None = None

    @property
    def refused(self) -> bool:
        """True when the hedge was considered and declined."""
        return not self.armed


def measured_p95_ms(samples: Sequence[float]) -> float | None:
    """The 95th-percentile latency in ms, or ``None`` for an empty list.

    Nearest-rank, no interpolation: with few samples an interpolated
    percentile would invent a precision the data does not have.
    """
    if not samples:
        return None
    ordered = sorted(samples)
    rank = max(1, -(-95 * len(ordered) // 100))
    return ordered[rank - 1]


def plan_hedge(
    config: HedgingConfig,
    *,
    route: str,
    request: HedgeRequest,
    candidates: Sequence[str],
    healthy: Callable[[str], bool],
    latency_samples: Mapping[str, Sequence[float]],
    priced: Callable[[str], Decimal | None],
) -> HedgePlan:
    """Decide whether this request may be hedged, and to which deployment.

    ``candidates`` is the router's ordered candidate list; the first entry
    is the primary. The hedge branch is the first later candidate that is
    distinct from the primary and is reported healthy by ``healthy``.

    ``latency_samples`` maps deployment name to recent latency samples in
    ms; only the primary's samples are consulted, for the delay estimate.
    ``priced`` returns the second branch's known price, or ``None`` when
    unknown; it is consulted only when a per-request cost cap is set.
    """
    if not config.enabled or route not in config.routes:
        return HedgePlan(armed=False, reason=HedgeReason.DISABLED, route=route)

    if not request.idempotent:
        return HedgePlan(armed=False, reason=HedgeReason.NON_IDEMPOTENT, route=route)

    if not candidates:
        return HedgePlan(armed=False, reason=HedgeReason.NO_SECOND_DEPLOYMENT, route=route)
    primary = candidates[0]
    second: str | None = None
    for candidate in candidates[1:]:
        if candidate == primary:
            continue
        if not healthy(candidate):
            continue
        second = candidate
        break
    if second is None:
        return HedgePlan(armed=False, reason=HedgeReason.NO_SECOND_DEPLOYMENT, route=route)

    delay_ms = config.delay_ms
    if delay_ms is None:
        samples = latency_samples.get(primary, [])
        if len(samples) < config.min_samples:
            return HedgePlan(armed=False, reason=HedgeReason.NO_DELAY_ESTIMATE, route=route)
        delay_ms = measured_p95_ms(samples)
        if delay_ms is None:
            return HedgePlan(armed=False, reason=HedgeReason.NO_DELAY_ESTIMATE, route=route)

    if config.max_extra_cost_usd is not None and priced(second) is None:
        return HedgePlan(armed=False, reason=HedgeReason.UNPRICED_SECOND, route=route)

    return HedgePlan(
        armed=True,
        reason=HedgeReason.ARMED,
        route=route,
        second_deployment=second,
        delay_ms=delay_ms,
    )


__all__ = [
    "HedgePlan",
    "HedgeReason",
    "HedgeRequest",
    "measured_p95_ms",
    "plan_hedge",
]
