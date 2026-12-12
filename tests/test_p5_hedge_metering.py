"""P-5 slice 3 (phase 53) — metering and the per-request / per-window cap.

Per ``docs/planning/parking-lot/P-5_hedged_requests.md`` §2-§3:

* Both branches are metered, including the cancelled loser.
* The cap is checked before the hedge is sent, with a named refusal.
* An unpriced branch is never charged as zero.
* Money is integer micro-USD.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from sabiroute.routing.hedge_metering import CapRefusal, HedgeMeter, to_micro_usd
from sabiroute.routing.hedge_race import BranchOutcome, BranchReport, RaceResult


def _race(*branches: tuple[str, BranchOutcome]) -> RaceResult[str]:
    return RaceResult(
        result="ok",
        winner=branches[0][0] if branches else None,
        branches=[
            BranchReport(deployment=name, outcome=outcome, latency_ms=1.0)
            for name, outcome in branches
        ],
        hedged=len(branches) > 1,
    )


# --- money -----------------------------------------------------------------


def test_micro_usd_is_exact_and_rounds_half_up() -> None:
    assert to_micro_usd(Decimal("0.10")) == 100_000
    assert to_micro_usd("0.0000005") == 1
    assert to_micro_usd(1) == 1_000_000


@pytest.mark.parametrize("value", [None, True, "x", Decimal("-1"), float("nan")])
def test_an_unreal_cost_is_none(value: object) -> None:
    assert to_micro_usd(value) is None


# --- the cap ---------------------------------------------------------------


def test_a_priced_hedge_under_both_caps_is_allowed() -> None:
    meter = HedgeMeter()
    decision = meter.check(
        "chat",
        hedge_cost_usd=Decimal("0.02"),
        max_extra_cost_usd=Decimal("0.05"),
        max_window_extra_cost_usd=Decimal("1.00"),
    )

    assert decision.allowed is True
    assert decision.reason is None
    assert decision.hedge_cost_micro_usd == 20_000


def test_an_unpriced_hedge_is_refused() -> None:
    meter = HedgeMeter()
    decision = meter.check(
        "chat",
        hedge_cost_usd=None,
        max_extra_cost_usd=Decimal("0.05"),
        max_window_extra_cost_usd=None,
    )

    assert decision.allowed is False
    assert decision.reason is CapRefusal.UNPRICED


def test_the_per_request_cap_refuses_an_expensive_hedge() -> None:
    meter = HedgeMeter()
    decision = meter.check(
        "chat",
        hedge_cost_usd=Decimal("0.10"),
        max_extra_cost_usd=Decimal("0.05"),
        max_window_extra_cost_usd=None,
    )

    assert decision.allowed is False
    assert decision.reason is CapRefusal.REQUEST_CAP


def test_the_window_cap_refuses_once_the_route_has_spent() -> None:
    meter = HedgeMeter()
    meter.charge(
        "chat",
        _race(("primary", BranchOutcome.WON), ("backup", BranchOutcome.CANCELLED)),
        costs_usd={"primary": Decimal("0.04"), "backup": Decimal("0.04")},
        now=100.0,
    )

    decision = meter.check(
        "chat",
        hedge_cost_usd=Decimal("0.03"),
        max_extra_cost_usd=None,
        max_window_extra_cost_usd=Decimal("0.10"),
        now=101.0,
    )

    assert decision.allowed is False
    assert decision.reason is CapRefusal.WINDOW_CAP
    assert decision.window_spent_micro_usd == 80_000


def test_the_window_rolls_over() -> None:
    meter = HedgeMeter(window_seconds=60.0)
    meter.charge(
        "chat",
        _race(("primary", BranchOutcome.WON)),
        costs_usd={"primary": Decimal("0.50")},
        now=100.0,
    )

    assert meter.window_spent("chat", now=120.0) == 500_000
    assert meter.window_spent("chat", now=200.0) == 0


def test_windows_are_per_route() -> None:
    meter = HedgeMeter()
    meter.charge(
        "chat",
        _race(("primary", BranchOutcome.WON)),
        costs_usd={"primary": Decimal("0.10")},
        now=10.0,
    )

    assert meter.window_spent("chat", now=11.0) == 100_000
    assert meter.window_spent("embed", now=11.0) == 0


# --- charging --------------------------------------------------------------


def test_both_branches_are_charged_including_the_cancelled_loser() -> None:
    meter = HedgeMeter()
    charge = meter.charge(
        "chat",
        _race(("primary", BranchOutcome.WON), ("backup", BranchOutcome.CANCELLED)),
        costs_usd={"primary": Decimal("0.03"), "backup": Decimal("0.01")},
        now=5.0,
    )

    assert [branch.deployment for branch in charge.branches] == ["primary", "backup"]
    assert charge.total_micro_usd == 40_000
    assert charge.fully_priced is True
    assert meter.window_spent("chat", now=6.0) == 40_000


def test_an_unpriced_branch_is_reported_and_not_charged() -> None:
    meter = HedgeMeter()
    charge = meter.charge(
        "chat",
        _race(("primary", BranchOutcome.WON), ("backup", BranchOutcome.CANCELLED)),
        costs_usd={"primary": Decimal("0.03")},
        now=5.0,
    )

    assert charge.unpriced_branches == 1
    assert charge.fully_priced is False
    assert charge.total_micro_usd == 30_000
    assert meter.window_spent("chat", now=6.0) == 30_000


def test_a_charge_carries_no_prompt_or_body() -> None:
    meter = HedgeMeter()
    charge = meter.charge(
        "chat",
        _race(("primary", BranchOutcome.WON)),
        costs_usd={"primary": Decimal("0.03")},
        now=5.0,
    )

    assert set(charge.as_dict()) == {
        "route",
        "branches",
        "total_micro_usd",
        "unpriced_branches",
        "fully_priced",
    }


def test_a_non_positive_window_is_refused() -> None:
    with pytest.raises(ValueError, match="window_seconds"):
        HedgeMeter(window_seconds=0)
