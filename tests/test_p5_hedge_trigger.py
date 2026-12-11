"""P-5 slice 1 (phase 53) — the hedge trigger and eligibility rules.

Decision-only, per ``docs/planning/parking-lot/P-5_hedged_requests.md`` §1:
the trigger answers whether a hedge may be sent, to which deployment, and
after what delay. Nothing here sends anything; slice 2 races the branches
and slice 3 meters them.

Acceptance covered here (§3): off by default, per-route, idempotent-only,
healthy second deployment required, and a refusal reason for every decline.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from typing import Any

import pytest

from sabiroute.config.models import HedgingConfig
from sabiroute.routing.hedging import (
    HedgePlan,
    HedgeReason,
    HedgeRequest,
    measured_p95_ms,
    plan_hedge,
)

PRICE = Decimal("0.01")


def _config(**overrides: Any) -> HedgingConfig:
    base: dict[str, Any] = {"enabled": True, "routes": ("fast",)}
    base.update(overrides)
    return HedgingConfig(**base)


def _plan(config: HedgingConfig, **overrides: Any) -> HedgePlan:
    kwargs: dict[str, Any] = {
        "route": "fast",
        "request": HedgeRequest(),
        "candidates": ["primary", "secondary"],
        "healthy": lambda name: True,
        "latency_samples": {},
        "priced": lambda name: PRICE,
    }
    kwargs.update(overrides)
    return plan_hedge(config, **kwargs)


def _healthy_only(*names: str) -> Callable[[str], bool]:
    return lambda name: name in names


def _priced_only(
    *names: str,
) -> Callable[[str], Decimal | None]:
    return lambda name: PRICE if name in names else None


def _samples(**model_samples: Sequence[float]) -> Mapping[str, Sequence[float]]:
    return dict(model_samples)


# ---------------------------------------------------------------------------
# Off by default (D-P5-A, §3)
# ---------------------------------------------------------------------------


def test_default_config_refuses_everything() -> None:
    plan = _plan(HedgingConfig())
    assert plan.refused
    assert plan.reason is HedgeReason.DISABLED


def test_route_not_named_is_never_hedged() -> None:
    plan = _plan(_config(), route="other")
    assert plan.reason is HedgeReason.DISABLED
    assert plan.second_deployment is None


def test_enabled_without_a_route_is_a_config_fault() -> None:
    with pytest.raises(ValueError, match="requires at least one route"):
        HedgingConfig(enabled=True)


def test_duplicate_routes_are_deduped_and_blank_rejected() -> None:
    assert _config(routes=("fast", "fast")).routes == ("fast",)
    with pytest.raises(ValueError, match="empty id"):
        _config(routes=("fast", ""))


# ---------------------------------------------------------------------------
# Idempotency (D-P5-B, §1/§3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "hedge_request",
    [
        HedgeRequest(tools=True),
        HedgeRequest(streaming=True),
        HedgeRequest(write=True),
    ],
)
def test_non_idempotent_requests_are_never_hedged(hedge_request: HedgeRequest) -> None:
    plan = _plan(_config(delay_ms=100.0), request=hedge_request)
    assert plan.reason is HedgeReason.NON_IDEMPOTENT
    assert plan.second_deployment is None


# ---------------------------------------------------------------------------
# Second deployment (§1, health)
# ---------------------------------------------------------------------------


def test_single_candidate_cannot_hedge() -> None:
    plan = _plan(_config(delay_ms=100.0), candidates=["primary"])
    assert plan.reason is HedgeReason.NO_SECOND_DEPLOYMENT


def test_empty_candidates_cannot_hedge() -> None:
    plan = _plan(_config(delay_ms=100.0), candidates=[])
    assert plan.reason is HedgeReason.NO_SECOND_DEPLOYMENT


def test_duplicate_of_the_primary_is_not_a_second_branch() -> None:
    plan = _plan(_config(delay_ms=100.0), candidates=["primary", "primary"])
    assert plan.reason is HedgeReason.NO_SECOND_DEPLOYMENT


def test_unhealthy_second_is_skipped_for_the_next_healthy_one() -> None:
    plan = _plan(
        _config(delay_ms=100.0),
        candidates=["primary", "sick", "well"],
        healthy=_healthy_only("well"),
    )
    assert plan.armed
    assert plan.second_deployment == "well"


def test_no_healthy_second_refuses() -> None:
    plan = _plan(
        _config(delay_ms=100.0),
        candidates=["primary", "sick"],
        healthy=_healthy_only(),
    )
    assert plan.reason is HedgeReason.NO_SECOND_DEPLOYMENT


# ---------------------------------------------------------------------------
# Delay estimate (§1)
# ---------------------------------------------------------------------------


def test_fixed_delay_arms_without_any_samples() -> None:
    plan = _plan(_config(delay_ms=250.0))
    assert plan.armed
    assert plan.delay_ms == 250.0
    assert plan.second_deployment == "secondary"


def test_measured_delay_needs_min_samples() -> None:
    config = _config(min_samples=20)
    plan = _plan(config, latency_samples=_samples(primary=[100.0] * 19))
    assert plan.reason is HedgeReason.NO_DELAY_ESTIMATE


def test_measured_delay_is_the_primary_p95() -> None:
    config = _config(min_samples=20)
    samples = _samples(primary=[float(n) for n in range(1, 101)])
    plan = _plan(config, latency_samples=samples)
    assert plan.armed
    assert plan.delay_ms == 95.0


def test_other_deployments_samples_do_not_count() -> None:
    config = _config(min_samples=20)
    plan = _plan(config, latency_samples=_samples(secondary=[100.0] * 50))
    assert plan.reason is HedgeReason.NO_DELAY_ESTIMATE


def test_p95_nearest_rank() -> None:
    assert measured_p95_ms([]) is None
    assert measured_p95_ms([42.0]) == 42.0
    assert measured_p95_ms([float(n) for n in range(1, 21)]) == 19.0
    assert measured_p95_ms([float(n) for n in range(1, 101)]) == 95.0


# ---------------------------------------------------------------------------
# Cost cap gate (D-P5-C, §2 — accumulator lands in slice 3)
# ---------------------------------------------------------------------------


def test_cap_set_and_second_unpriced_refuses() -> None:
    config = _config(delay_ms=100.0, max_extra_cost_usd=Decimal("0.50"))
    plan = _plan(config, priced=_priced_only())
    assert plan.reason is HedgeReason.UNPRICED_SECOND


def test_cap_set_and_second_priced_arms() -> None:
    config = _config(delay_ms=100.0, max_extra_cost_usd=Decimal("0.50"))
    plan = _plan(config, priced=_priced_only("secondary"))
    assert plan.armed


def test_no_cap_does_not_consult_price() -> None:
    calls: list[str] = []

    def priced(name: str) -> Decimal | None:
        calls.append(name)
        return None

    plan = _plan(_config(delay_ms=100.0), priced=priced)
    assert plan.armed
    assert calls == []


# ---------------------------------------------------------------------------
# Refusal order: first reason wins
# ---------------------------------------------------------------------------


def test_disabled_beats_non_idempotent() -> None:
    plan = _plan(HedgingConfig(), request=HedgeRequest(tools=True))
    assert plan.reason is HedgeReason.DISABLED


def test_non_idempotent_beats_no_second_deployment() -> None:
    plan = _plan(
        _config(delay_ms=100.0),
        request=HedgeRequest(tools=True),
        candidates=["primary"],
    )
    assert plan.reason is HedgeReason.NON_IDEMPOTENT


def test_no_second_beats_no_delay_estimate() -> None:
    plan = _plan(_config(min_samples=20), candidates=["primary"])
    assert plan.reason is HedgeReason.NO_SECOND_DEPLOYMENT
