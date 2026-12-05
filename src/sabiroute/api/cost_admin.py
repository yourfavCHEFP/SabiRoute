"""FS-003 admin read surface: cost provenance and budget reconciliation.

Read-only, admin-only, and deliberately incapable of summing across currencies:
the payload is a list of per-currency blocks and there is no aggregate total
field anywhere. A cross-currency total is precisely the implied-unit bug this
feature exists to prevent, so it is made unrepresentable rather than
discouraged — the tests assert no summing key exists, so adding a
"convenience total" later fails the suite.

Unsettled reservations are reported with their threshold and the excluded count
echoed, so a reader can tell what was filtered rather than trusting a number.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select

from ..security.auth import require_admin_key
from ..security.store import _BUDGET_RESERVATIONS, _REQUEST_USAGE

router = APIRouter(
    tags=["admin-cost"],
    dependencies=[Depends(require_admin_key)],
)

#: Default age past which a surviving reservation is treated as unsettled.
#: Request timeouts default to 120s (config/models.py:60), so nothing
#: legitimately in flight reaches fifteen minutes.
DEFAULT_UNSETTLED_SECONDS = 900

#: Payload keys that would imply a cross-currency sum. They must never appear.
FORBIDDEN_AGGREGATE_KEYS = frozenset(
    {
        "total_cost_usd",
        "grand_total",
        "total_cost",
        "combined_cost_usd",
        "sum_cost_usd",
    }
)


def _engine(request: Request) -> Any:
    store = getattr(request.app.state.gateway, "key_store", None)
    engine = getattr(store, "_engine", None)
    if engine is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "The cost ledger is unavailable.",
                    "type": "sabiroute_cost_store_unavailable",
                }
            },
        )
    return engine


def reconcile(
    engine: Any,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    unsettled_seconds: int = DEFAULT_UNSETTLED_SECONDS,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build the reconciliation payload.

    Grouping is by ``(currency, cost_source)``. A row whose currency is unknown
    lands in its own group and is never folded into a priced one.
    """
    moment = now or datetime.now(UTC)
    cutoff = moment - timedelta(seconds=unsettled_seconds)

    usage = _REQUEST_USAGE
    statement = select(
        usage.c.currency,
        usage.c.cost_source,
        func.count().label("requests"),
        func.sum(usage.c.estimated_cost_usd).label("estimated"),
        func.sum(usage.c.actual_cost_usd).label("actual"),
        # Non-null counts, aggregated per group. Summing these across the source
        # groups of one currency gives requests, not source entries.
        func.count(usage.c.estimated_cost_usd).label("with_estimate"),
        func.count(usage.c.actual_cost_usd).label("with_actual"),
    ).group_by(usage.c.currency, usage.c.cost_source)
    if since is not None:
        statement = statement.where(usage.c.created_at >= since)
    if until is not None:
        statement = statement.where(usage.c.created_at <= until)

    with engine.connect() as connection:
        grouped = connection.execute(statement).all()
        reservation_rows = connection.execute(
            select(
                _BUDGET_RESERVATIONS.c.request_id,
                _BUDGET_RESERVATIONS.c.created_at,
            ).where(_BUDGET_RESERVATIONS.c.created_at <= cutoff)
        ).all()
        recent_reservations = connection.execute(
            select(func.count())
            .select_from(_BUDGET_RESERVATIONS)
            .where(_BUDGET_RESERVATIONS.c.created_at > cutoff)
        ).scalar_one()

    by_currency: dict[str | None, dict[str, Any]] = {}
    for currency, cost_source, requests, estimated, actual, with_estimate, with_actual in grouped:
        block = by_currency.setdefault(
            currency,
            {
                "currency": currency,
                "currency_known": currency is not None,
                "by_source": {},
                "unknown_cost_requests": 0,
            },
        )
        block["_est"] = block.get("_est", 0) + int(with_estimate or 0)
        block["_act"] = block.get("_act", 0) + int(with_actual or 0)
        block["by_source"][cost_source or "unknown"] = {
            "requests": int(requests or 0),
            "estimated_cost_usd": str(estimated) if estimated is not None else None,
            "actual_cost_usd": str(actual) if actual is not None else None,
        }
        if (cost_source or "unknown") == "unknown":
            block["unknown_cost_requests"] += int(requests or 0)

    for block in by_currency.values():
        # Counted per REQUEST, not per cost_source entry: a block can hold two
        # sources while describing one request, which previously reported 2.
        block["requests"] = sum(v["requests"] for v in block["by_source"].values())
        block["requests_with_estimate"] = block.pop("_est", 0)
        block["requests_with_actual"] = block.pop("_act", 0)
        total_requests = block["requests"]
        block["estimated_vs_actual_difference"] = {
            "requests_with_estimate": block["requests_with_estimate"],
            "requests_with_actual": block["requests_with_actual"],
            "requests_with_estimate_only": total_requests
            - block["requests_with_actual"],
            "requests_with_actual_only": total_requests
            - block["requests_with_estimate"],
            "note": (
                "estimated_config and actual_config_price are different "
                "quantities and are never netted"
            ),
        }
        block["estimated_vs_actual_note"] = (
            "estimated_config and actual_config_price are different quantities "
            "and are never netted here"
        )

    payload = {
        "generated_at": moment.isoformat(),
        "window": {
            "since": since.isoformat() if since else None,
            "until": until.isoformat() if until else None,
        },
        "by_currency": [
            by_currency[key]
            for key in sorted(by_currency, key=lambda c: (c is None, c or ""))
        ],
        "unsettled": {
            "threshold_seconds": unsettled_seconds,
            "cutoff": cutoff.isoformat(),
            "count": len(reservation_rows),
            "request_ids": [row[0] for row in reservation_rows[:100]],
            "request_ids_is_sample": len(reservation_rows) > 100,
            "request_ids_note": (
                "truncated to the first 100 of "
                f"{len(reservation_rows)}; count is exact"
            ),
            "excluded_recent_reservations": int(recent_reservations or 0),
            "definition": (
                "a reservation row older than the threshold with no settlement; "
                "younger reservations are in flight and are excluded, and their "
                "count is reported separately"
            ),
        },
        "grouping_note": (
            "costs are grouped by currency and never summed across currencies; "
            "rows whose currency is unknown form their own group"
        ),
    }
    # Explicit, not assert: python -O strips asserts, which would silently
    # remove the guard that keeps a cross-currency total out of the payload.
    forbidden = FORBIDDEN_AGGREGATE_KEYS & set(payload)
    if forbidden:
        raise RuntimeError(
            "reconciliation payload would expose a cross-currency total: "
            + ", ".join(sorted(forbidden))
        )
    return payload


def _parse(raw: str | None, field: str) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "message": f"Invalid {field} timestamp.",
                    "type": "invalid_request_error",
                }
            },
        ) from None


@router.get("/admin/cost/reconciliation")
def cost_reconciliation(
    request: Request,
    since: str | None = Query(default=None),
    until: str | None = Query(default=None),
    unsettled_seconds: int = Query(default=DEFAULT_UNSETTLED_SECONDS, ge=0),
) -> dict[str, Any]:
    """Per-currency reconciliation of estimates, actuals and reservations."""
    engine = _engine(request)
    return reconcile(
        engine,
        since=_parse(since, "since"),
        until=_parse(until, "until"),
        unsettled_seconds=unsettled_seconds,
    )
