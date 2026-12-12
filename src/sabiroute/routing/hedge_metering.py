"""P-5 (phase 53) slice 3: metering and the per-request / per-window cost cap.

Slice 2 ran the race and reported both branches. This slice charges for it:

* **Both branches are metered.** A hedge buys a second provider call, so the
  winner and the loser are both recorded — a cancelled branch that already
  reached the provider still cost money.
* **The cap is checked before the hedge is sent**, not after. A hedge that
  would push the route past its per-request or per-window ceiling is refused
  with a named reason, and the request proceeds unhedged.
* **An unpriced branch is never charged as zero.** A branch whose cost is
  unknown is recorded as unpriced and adds nothing to the window, so the
  meter never claims a spend it cannot prove.
* **Money is integer micro-USD**, rounded half-up from the exact Decimal.

Nothing here decides eligibility (slice 1) or runs the race (slice 2); it
only answers "may this hedge be paid for" and "what did it cost".
"""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

from .hedge_race import RaceResult

MICRO = Decimal(1_000_000)


class CapRefusal(StrEnum):
    """Closed set of reasons a hedge may not be paid for."""

    #: The hedge branch's cost is unknown, so no cap can be enforced.
    UNPRICED = "unpriced"
    #: The hedge branch alone would exceed the per-request cap.
    REQUEST_CAP = "request_cap"
    #: The route's window spend plus this hedge would exceed the window cap.
    WINDOW_CAP = "window_cap"


def to_micro_usd(value: Any) -> int | None:
    """Exact micro-USD from a Decimal/str/int, or None when not a real cost."""
    if value is None or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not amount.is_finite() or amount < 0:
        return None
    return int((amount * MICRO).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


@dataclass(frozen=True)
class CapDecision:
    """Whether a hedge may be sent, and why not when it may not."""

    allowed: bool
    reason: CapRefusal | None = None
    hedge_cost_micro_usd: int | None = None
    window_spent_micro_usd: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason.value if self.reason is not None else None,
            "hedge_cost_micro_usd": self.hedge_cost_micro_usd,
            "window_spent_micro_usd": self.window_spent_micro_usd,
        }


@dataclass(frozen=True)
class BranchCharge:
    """One branch's charge. ``cost_micro_usd`` is None when unpriced."""

    deployment: str
    outcome: str
    cost_micro_usd: int | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "deployment": self.deployment,
            "outcome": self.outcome,
            "cost_micro_usd": self.cost_micro_usd,
        }


@dataclass
class HedgeCharge:
    """What one hedged request cost, branch by branch."""

    route: str
    branches: list[BranchCharge] = field(default_factory=list)
    unpriced_branches: int = 0

    @property
    def total_micro_usd(self) -> int:
        return sum(
            branch.cost_micro_usd for branch in self.branches if branch.cost_micro_usd is not None
        )

    @property
    def fully_priced(self) -> bool:
        return self.unpriced_branches == 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "route": self.route,
            "branches": [branch.as_dict() for branch in self.branches],
            "total_micro_usd": self.total_micro_usd,
            "unpriced_branches": self.unpriced_branches,
            "fully_priced": self.fully_priced,
        }


class HedgeMeter:
    """Per-route window spend, thread-safe, with the two caps from D-P5-C."""

    def __init__(self, *, window_seconds: float = 3600.0) -> None:
        if window_seconds <= 0:
            raise ValueError("window_seconds must be positive")
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        # route -> (window_started_at, spent_micro_usd)
        self._windows: dict[str, tuple[float, int]] = {}

    def window_spent(self, route: str, *, now: float | None = None) -> int:
        """Spend in the current window for ``route``; 0 once the window rolls."""
        moment = time.monotonic() if now is None else now
        with self._lock:
            started, spent = self._windows.get(route, (moment, 0))
            if moment - started >= self.window_seconds:
                return 0
            return spent

    def check(
        self,
        route: str,
        *,
        hedge_cost_usd: Any,
        max_extra_cost_usd: Any,
        max_window_extra_cost_usd: Any,
        now: float | None = None,
    ) -> CapDecision:
        """May this hedge be sent? Checked before the branch is started."""
        cost = to_micro_usd(hedge_cost_usd)
        spent = self.window_spent(route, now=now)
        if cost is None:
            return CapDecision(
                allowed=False,
                reason=CapRefusal.UNPRICED,
                hedge_cost_micro_usd=None,
                window_spent_micro_usd=spent,
            )
        request_cap = to_micro_usd(max_extra_cost_usd)
        if request_cap is not None and cost > request_cap:
            return CapDecision(
                allowed=False,
                reason=CapRefusal.REQUEST_CAP,
                hedge_cost_micro_usd=cost,
                window_spent_micro_usd=spent,
            )
        window_cap = to_micro_usd(max_window_extra_cost_usd)
        if window_cap is not None and spent + cost > window_cap:
            return CapDecision(
                allowed=False,
                reason=CapRefusal.WINDOW_CAP,
                hedge_cost_micro_usd=cost,
                window_spent_micro_usd=spent,
            )
        return CapDecision(
            allowed=True,
            hedge_cost_micro_usd=cost,
            window_spent_micro_usd=spent,
        )

    def charge(
        self,
        route: str,
        race: RaceResult[Any],
        *,
        costs_usd: Mapping[str, Any],
        now: float | None = None,
    ) -> HedgeCharge:
        """Charge every branch the race started, and roll the window spend.

        ``costs_usd`` maps deployment name to that branch's cost. A branch
        with no entry, or an unparseable one, is recorded as unpriced and
        adds nothing to the window: the meter never invents a spend.
        """
        charge = HedgeCharge(route=route)
        for report in race.branches:
            cost = to_micro_usd(costs_usd.get(report.deployment))
            charge.branches.append(
                BranchCharge(
                    deployment=report.deployment,
                    outcome=report.outcome.value,
                    cost_micro_usd=cost,
                )
            )
            if cost is None:
                charge.unpriced_branches += 1
        moment = time.monotonic() if now is None else now
        with self._lock:
            started, spent = self._windows.get(route, (moment, 0))
            if moment - started >= self.window_seconds:
                started, spent = moment, 0
            self._windows[route] = (started, spent + charge.total_micro_usd)
        return charge


__all__ = [
    "BranchCharge",
    "CapDecision",
    "CapRefusal",
    "HedgeCharge",
    "HedgeMeter",
    "to_micro_usd",
]
