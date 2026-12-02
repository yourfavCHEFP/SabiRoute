from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import shutil
import signal
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Any, ParamSpec, TypeVar, cast

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ..gateway import GatewayState
from ..monitoring.usage_series import (
    UnknownTimezoneError,
    day_window_utc,
    project_recent_requests,
)
from ..security.auth import require_admin_key
from ..security.keys import (
    ApiKeyBudget,
    ApiKeyRateLimit,
    ApiKeyRecord,
    ApiKeyStore,
    issue_api_key,
    revoke_api_key,
    rotate_api_key,
)
from .freshness import (
    AGGREGATE_MAX_AGE_SECONDS,
    CAPABILITIES_MAX_AGE_SECONDS,
    COUNTER_MAX_AGE_SECONDS,
    HEALTH_MAX_AGE_SECONDS,
    RECENT_MAX_AGE_SECONDS,
    USAGE_MAX_AGE_SECONDS,
    declare_freshness,
)

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin_key)],
)

#: Hard cap on one aggregate request, so a single page load cannot scan the
#: whole ledger. 366 days leaves room for a leap year plus a comparison window.
MAX_USAGE_WINDOW_DAYS = 366

#: Returned with every daily aggregate so the UI captions what each figure
#: means instead of guessing. It lives in the response rather than the frontend
#: so the definition always travels with the data it describes.
USAGE_DEFINITIONS: dict[str, str] = {
    "requests": (
        "Every admitted request, including denied, failed and unfinished ones. "
        "Not the number of successful completions."
    ),
    "succeeded": "Finalized requests whose HTTP final_status is 2xx.",
    "failed": "Finalized requests whose HTTP final_status is present and non-2xx.",
    "unfinished": (
        "final_status IS NULL: admitted but never finalized (crash, cancellation "
        "or shutdown mid-flight). Neither a success nor a failure; never folded "
        "into either."
    ),
    "tokens": (
        "Skip-null sums, per column. null means no request that day recorded that "
        "column — an unknown, not a zero."
    ),
    "requests_with_token_usage": (
        "How many requests that day recorded a total_tokens value. Compare with "
        "'requests' to judge coverage."
    ),
    "day": (
        "Calendar day in the requested timezone, derived from admission time "
        "(created_at), not completion time."
    ),
}

P = ParamSpec("P")
R = TypeVar("R")


class CreateApiKeyRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    project_id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ApiKeyRateLimitRequest(BaseModel):
    requests_per_minute: int = Field(ge=1, le=1_000_000)
    burst_capacity: int = Field(ge=1, le=1_000_000)


class ApiKeyBudgetRequest(BaseModel):
    daily_tokens: int | None = Field(default=None, ge=1)
    monthly_tokens: int | None = Field(default=None, ge=1)
    daily_cost_usd: Decimal | None = Field(default=None, gt=0)
    monthly_cost_usd: Decimal | None = Field(default=None, gt=0)


def _state(request: Request) -> GatewayState:
    """Read the shared gateway state from the running application."""
    return cast(GatewayState, request.app.state.gateway)


def _key_store_unavailable() -> HTTPException:
    """Stable typed failure for an unusable key store; never carries cause text."""
    return HTTPException(
        status_code=503,
        detail={
            "error": {
                "message": "Key management is unavailable.",
                "type": "key_store_unavailable",
            }
        },
    )


def _key_store(request: Request) -> ApiKeyStore:
    store = _state(request).key_store
    if store is None:
        raise _key_store_unavailable()
    return store


async def _run_store(
    state: GatewayState,
    func: Callable[P, R],
    /,
    *args: P.args,
    **kwargs: P.kwargs,
) -> R:
    """Run a store operation, translating faults without echoing their cause."""
    try:
        return await state.store_executor.run(func, *args, **kwargs)
    except asyncio.CancelledError:
        # Cancellation stays cancellation. The executor releases its slot in
        # its own finally path when the worker actually finishes.
        raise
    except Exception as exc:
        raise _key_store_unavailable() from exc


def _issued_response(record: ApiKeyRecord, plaintext: str) -> dict[str, Any]:
    """Return a newly issued credential exactly once, alongside non-secret metadata."""
    return {
        "id": record.key_id,
        "project_id": record.project_id,
        "name": record.name,
        "created_at": record.created_at,
        "api_key": plaintext,
    }


@router.get("/health")
async def deployment_health(request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, HEALTH_MAX_AGE_SECONDS)
    return cast(dict[str, Any], _state(request).health.snapshot())


@router.get("/metrics")
async def metrics_snapshot(request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, COUNTER_MAX_AGE_SECONDS)
    return cast(dict[str, Any], _state(request).metrics.snapshot())


@router.get("/latency")
async def latency_snapshot(request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, AGGREGATE_MAX_AGE_SECONDS)
    return cast(dict[str, Any], _state(request).latency.snapshot())


@router.get("/errors")
async def error_snapshot(request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, COUNTER_MAX_AGE_SECONDS)
    return cast(dict[str, Any], _state(request).errors.counts())


@router.get("/usage")
async def usage_snapshot(request: Request, response: Response) -> dict[str, Any]:
    declare_freshness(response, AGGREGATE_MAX_AGE_SECONDS)
    return cast(dict[str, Any], _state(request).usage.totals())


@router.get("/usage/daily")
async def usage_daily(
    request: Request,
    response: Response,
    from_date: Annotated[date, Query(alias="from")],
    to_date: Annotated[date, Query(alias="to")],
    timezone_name: Annotated[str, Query(alias="tz")] = "UTC",
) -> dict[str, Any]:
    """Cross-key, date-ranged ledger aggregate, one bucket per calendar day.

    Semantics live in :mod:`sabiroute.monitoring.usage_series` and are stated
    in the response's ``definitions`` block so the UI can caption honestly.
    Days with no ledger rows are absent — never zero-filled.
    """
    if to_date <= from_date:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "The 'to' date must be after the 'from' date.",
                    "type": "invalid_date_range",
                }
            },
        )
    if (to_date - from_date).days > MAX_USAGE_WINDOW_DAYS:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": (
                        "The requested window exceeds "
                        f"{MAX_USAGE_WINDOW_DAYS} days."
                    ),
                    "type": "date_range_too_wide",
                }
            },
        )
    try:
        start, end = day_window_utc(
            start=from_date, end=to_date, timezone_name=timezone_name
        )
    except UnknownTimezoneError as exc:
        raise HTTPException(
            status_code=422,
            detail={"error": {"message": str(exc), "type": "unknown_timezone"}},
        ) from exc

    store = _key_store(request)
    state = _state(request)
    days = await state.store_executor.run(
        store.aggregate_daily_usage,
        start=start,
        end=end,
        timezone_name=timezone_name,
    )
    first_recorded_at = await state.store_executor.run(store.first_usage_recorded_at)
    declare_freshness(response, USAGE_MAX_AGE_SECONDS)
    return {
        "window": {
            "from": from_date.isoformat(),
            "to": to_date.isoformat(),
            "timezone": timezone_name,
        },
        "first_recorded_at": first_recorded_at,
        "empty": not days,
        "days": days,
        "definitions": USAGE_DEFINITIONS,
    }


@router.get("/requests/recent")
async def recent_requests(
    request: Request,
    response: Response,
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    """Newest-first cross-key ledger rows, six fields, no content (A13)."""
    store = _key_store(request)
    state = _state(request)
    events = await state.store_executor.run(store.list_recent_usage, limit=limit)
    declare_freshness(response, RECENT_MAX_AGE_SECONDS)
    return {
        "limit": limit,
        "items": project_recent_requests(events, limit=limit),
    }


#: Fail-closed default (owner ruling 2026-11-29): when
#: SABIROUTE_LIFECYCLE_ALLOW_CIDRS is unset or empty, only loopback may drive a
#: lifecycle action. A missing variable must never widen the surface that can
#: stop the gateway, so LAN reach is an explicit opt-in rather than a default.
LIFECYCLE_DEFAULT_CIDRS = ("127.0.0.1/32", "::1/128")

logger = logging.getLogger(__name__)


def _client_host(request: Request) -> str:
    # request.client.host is the socket peer. Behind a reverse proxy that is the
    # proxy's address and X-Forwarded-For is not trusted, so a proxied
    # deployment allowlists the proxy, not the caller.
    client = request.client
    return client.host if client is not None else ""


def _allowed_networks() -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    raw = os.environ.get("SABIROUTE_LIFECYCLE_ALLOW_CIDRS", "")
    entries = [e.strip() for e in raw.split(",") if e.strip()]
    if not entries:
        entries = list(LIFECYCLE_DEFAULT_CIDRS)
    nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for entry in entries:
        try:
            nets.append(ipaddress.ip_network(entry, strict=False))
        except ValueError:
            logger.warning("lifecycle: ignoring unparseable CIDR %r", entry)
    return nets


def _source_allowed(host: str) -> bool:
    """Both address families are matched explicitly: Starlette reports the IPv6
    loopback as "::1", which a dotted-quad-only check would refuse - looking
    like the gate working while locking the operator out of their own machine."""
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(addr in net for net in _allowed_networks() if net.version == addr.version)


def _lifecycle_disabled() -> bool:
    # House style reads env at the point of use (main.py:205, gateway.py:297);
    # this tree has no settings module, by owner ruling on 2026-11-28.
    return os.environ.get("SABIROUTE_ALLOW_LIFECYCLE") != "1"


def _refusal(request: Request) -> str | None:
    """Why this request may not drive lifecycle, or None when it may.

    The string names the observed source and the variable on purpose: a
    fail-closed default is only acceptable when it explains itself, so a locked
    out operator sees which entry to add instead of guessing.
    """
    host = _client_host(request)
    if not _source_allowed(host):
        return f"source {host or 'unknown'} is outside SABIROUTE_LIFECYCLE_ALLOW_CIDRS"
    if _lifecycle_disabled():
        return "SABIROUTE_ALLOW_LIFECYCLE is not 1"
    return None


def _require_lifecycle(request: Request) -> None:
    """Gates 2 and 3. Gate 1 is the router's admin-auth dependency."""
    reason = _refusal(request)
    if reason is not None:
        logger.warning("lifecycle refused: %s", reason)
        raise HTTPException(status_code=403, detail=f"lifecycle disabled: {reason}")


def _restart_process() -> None:  # pragma: no cover - replaces the process image
    """Re-exec this process with the same argv: same PID, fresh config.

    ``sys.orig_argv`` is the launcher command as typed, which is what must be
    replayed. Under ``python -m uvicorn``, ``sys.argv`` starts at the module's
    own path, so ``[sys.executable, *sys.argv]`` becomes
    ``python /.../uvicorn/__main__.py``. That puts the uvicorn package
    directory first on ``sys.path``, where ``uvicorn/logging.py`` shadows the
    stdlib ``logging`` module and the new process dies on a circular import.
    Verified 2026-11-29: the gateway failed to come back and the log showed
    ``AttributeError: partially initialized module 'logging'``.
    """
    time.sleep(0.1)  # let the 202 leave the socket first
    sys.stdout.flush()
    sys.stderr.flush()
    argv = list(getattr(sys, "orig_argv", None) or [sys.executable, *sys.argv])
    # os.execv does not search PATH. A bare program name (e.g. "uvicorn") would
    # raise FileNotFoundError here, in a daemon thread, after the 202 has
    # already left the socket - a silent failed restart. Resolve it first, and
    # log rather than dying quietly.
    if os.path.sep not in argv[0]:
        resolved = shutil.which(argv[0])
        if resolved is None:
            logger.error(
                "lifecycle restart: cannot resolve %r on PATH; not re-executing",
                argv[0],
            )
            return
        argv[0] = resolved
    try:
        os.execv(argv[0], argv)
    except OSError:
        logger.exception("lifecycle restart: exec failed")


def _shutdown_process() -> None:  # pragma: no cover - signals the process
    """SIGTERM to self once the response has had time to flush."""

    def _terminate() -> None:
        time.sleep(0.25)
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Thread(target=_terminate, name="sabiroute-shutdown", daemon=True).start()


@router.post("/gateway/restart", status_code=202)
async def restart_gateway(request: Request) -> dict[str, Any]:
    """Restart the gateway. Admin auth, loopback, and the env gate must pass."""
    _require_lifecycle(request)
    logger.info("lifecycle restart accepted from %s", _client_host(request))
    threading.Thread(target=_restart_process, name="sabiroute-restart", daemon=True).start()
    return {"ok": True, "action": "restart"}


@router.post("/gateway/shutdown", status_code=202)
async def shutdown_gateway(request: Request) -> dict[str, Any]:
    """Stop the gateway after the response is sent. All three gates apply."""
    _require_lifecycle(request)
    logger.info("lifecycle shutdown accepted from %s", _client_host(request))
    _shutdown_process()
    return {"ok": True, "action": "shutdown"}


@router.get("/gateway/capabilities")
async def gateway_capabilities(request: Request, response: Response) -> dict[str, Any]:
    """Report whether lifecycle would be permitted. Evaluates gates 1-3 and
    performs nothing: no process is restarted, stopped or signalled.

    ``reason`` is the human-readable why-disabled, empty when both would be
    allowed. It names the caller's own observed source so a refused operator
    learns what to add, and reveals nothing about other allowlist entries.
    """
    reason = _refusal(request)
    allowed = reason is None
    declare_freshness(response, CAPABILITIES_MAX_AGE_SECONDS)
    return {"restart": allowed, "shutdown": allowed, "reason": reason or ""}


@router.post("/api-keys", status_code=201)
async def create_client_api_key(
    payload: CreateApiKeyRequest,
    request: Request,
) -> dict[str, Any]:
    record, plaintext = await _run_store(
        _state(request),
        issue_api_key,
        _key_store(request),
        project_id=payload.project_id,
        name=payload.name,
        metadata=payload.metadata,
    )
    return _issued_response(record, plaintext)


@router.post("/api-keys/{key_id}/rotate", status_code=201)
async def rotate_client_api_key(key_id: str, request: Request) -> dict[str, Any]:
    rotated = await _run_store(
        _state(request), rotate_api_key, _key_store(request), key_id
    )
    if rotated is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "message": "API key not found or inactive.",
                    "type": "key_not_found",
                }
            },
        )
    record, plaintext = rotated
    return _issued_response(record, plaintext)


@router.post("/api-keys/{key_id}/reconcile-lineage")
async def reconcile_client_lineage(
    key_id: str, request: Request
) -> dict[str, Any]:
    """Admin-only: reconcile conflicting legacy budgets for a lineage.

    Authorization: the router-level ``require_admin_key`` dependency has
    already authenticated the caller as the holder of the admin secret
    before this handler runs. The operator identity recorded in the
    lineage row is the fixed administrative role token ``admin-role``:
    this deployment has a single shared admin secret (no per-operator
    identities), so the token names the *role*, not a person. The role
    check (dependency) and the audit marker (row field) are intentionally
    separate: removing the dependency would unauthenticate the endpoint
    even though the marker text would be unchanged.
    Fails closed on conflicting budgets, missing lineage, or unavailable store.
    """
    from ..security.store import reconcile_lineage_budgets

    state = _state(request)
    store = _key_store(request)

    async def _reconcile() -> None:
        def _do() -> None:
            record = store.get(key_id)
            if record is None:
                raise ValueError("key_not_found")
            if record.lineage_id is None:
                raise ValueError("lineage_missing")
            engine = getattr(store, "_engine", None)
            if engine is None:
                raise ValueError("store_engine_unavailable")
            with engine.begin() as conn:
                reconcile_lineage_budgets(
                    conn, record.lineage_id, key_id, "admin-role"
                )

        await state.store_executor.run(_do)

    try:
        await _reconcile()
    except ValueError as exc:
        detail = str(exc)
        if detail == "key_not_found":
            raise HTTPException(
                status_code=404,
                detail={"error": {"message": "API key not found.", "type": "key_not_found"}},
            ) from exc
        raise HTTPException(
            status_code=409,
            detail={"error": {"message": detail, "type": "reconciliation_conflict"}},
        ) from exc
    except Exception as exc:
        raise _key_store_unavailable() from exc
    return {"status": "reconciled", "key_id": key_id}


@router.post("/api-keys/{key_id}/revoke")
async def revoke_client_api_key(key_id: str, request: Request) -> dict[str, str]:
    if not await _run_store(
        _state(request), revoke_api_key, _key_store(request), key_id
    ):
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "message": "API key not found or inactive.",
                    "type": "key_not_found",
                }
            },
        )
    return {"id": key_id, "status": "revoked"}


@router.put("/api-keys/{key_id}/rate-limit")
async def set_client_rate_limit(
    key_id: str,
    payload: ApiKeyRateLimitRequest,
    request: Request,
) -> dict[str, Any]:
    store = _key_store(request)
    state = _state(request)
    record = await _run_store(state, store.get, key_id)
    if record is None or record.revoked_at is not None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "message": "API key not found or inactive.",
                    "type": "key_not_found",
                }
            },
        )
    limit = ApiKeyRateLimit(
        requests_per_minute=payload.requests_per_minute,
        burst_capacity=payload.burst_capacity,
    )
    if not await _run_store(state, store.set_rate_limit, key_id, limit):
        raise HTTPException(status_code=404, detail="API key not found or inactive.")
    return {
        "key_id": key_id,
        "project_id": record.project_id,
        "requests_per_minute": limit.requests_per_minute,
        "burst_capacity": limit.burst_capacity,
    }


@router.get("/api-keys/{key_id}/rate-limit")
async def get_client_rate_limit(key_id: str, request: Request) -> dict[str, Any]:
    store = _key_store(request)
    state = _state(request)
    record = await _run_store(state, store.get, key_id)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail={"error": {"message": "API key not found.", "type": "key_not_found"}},
        )
    limit = await _run_store(state, store.get_rate_limit, key_id)
    return {
        "key_id": key_id,
        "project_id": record.project_id,
        "requests_per_minute": limit.requests_per_minute if limit else None,
        "burst_capacity": limit.burst_capacity if limit else None,
    }


@router.delete("/api-keys/{key_id}/rate-limit")
async def clear_client_rate_limit(key_id: str, request: Request) -> dict[str, str]:
    store = _key_store(request)
    if not await _run_store(_state(request), store.set_rate_limit, key_id, None):
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "message": "API key not found or inactive.",
                    "type": "key_not_found",
                }
            },
        )
    return {"key_id": key_id, "status": "rate_limit_removed"}


@router.get("/api-keys/{key_id}/usage")
async def client_usage_events(
    key_id: str,
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=1_000_000),
) -> dict[str, Any]:
    store = _key_store(request)
    state = _state(request)
    record = await _run_store(state, store.get, key_id)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail={"error": {"message": "API key not found.", "type": "key_not_found"}},
        )
    events, total = await _run_store(
        state, store.list_usage_events, key_id, limit=limit, offset=offset
    )
    return {
        "key_id": key_id,
        "project_id": record.project_id,
        "limit": limit,
        "offset": offset,
        "total": total,
        "items": [
            {
                "request_id": event.request_id,
                "created_at": event.created_at,
                "requested_alias": event.requested_alias,
                "final_deployment": event.final_deployment,
                "final_status": event.final_status,
                "prompt_tokens": event.prompt_tokens,
                "completion_tokens": event.completion_tokens,
                "total_tokens": event.total_tokens,
                "failure_category": event.failure_category,
                "estimated_input_tokens": event.estimated_input_tokens,
                "reserved_tokens": event.reserved_tokens,
                "estimated_cost_usd": (
                    str(event.estimated_cost_usd) if event.estimated_cost_usd is not None else None
                ),
                "actual_cost_usd": (
                    str(event.actual_cost_usd) if event.actual_cost_usd is not None else None
                ),
                "feature_schema_version": event.feature_schema_version,
                "pre_routing_features": list(event.pre_routing_features),
                "routing_decisions": list(event.routing_decisions),
                "usage_source": event.usage_source,
            }
            for event in events
        ],
    }


@router.put("/api-keys/{key_id}/budget")
async def set_client_budget(
    key_id: str,
    payload: ApiKeyBudgetRequest,
    request: Request,
) -> dict[str, Any]:
    try:
        budget = ApiKeyBudget(**payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not await _run_store(
        _state(request), _key_store(request).set_budget, key_id, budget
    ):
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "message": "API key not found or inactive.",
                    "type": "key_not_found",
                }
            },
        )
    return {"key_id": key_id, **_budget_payload(budget)}


@router.get("/api-keys/{key_id}/budget")
async def get_client_budget(key_id: str, request: Request) -> dict[str, Any]:
    store = _key_store(request)
    state = _state(request)
    if await _run_store(state, store.get, key_id) is None:
        raise HTTPException(status_code=404, detail="API key not found.")
    budget = await _run_store(state, store.get_budget, key_id)
    usage = await _run_store(
        state, store.get_budget_usage, key_id, datetime.now(UTC)
    )
    return {
        "key_id": key_id,
        "budget": _budget_payload(budget) if budget else None,
        "usage": {
            period: {
                "tokens": int(values["tokens"]),
                "cost_usd": str(values["cost_usd"]),
            }
            for period, values in usage.items()
        },
    }


@router.delete("/api-keys/{key_id}/budget")
async def clear_client_budget(key_id: str, request: Request) -> dict[str, str]:
    if not await _run_store(
        _state(request), _key_store(request).set_budget, key_id, None
    ):
        raise HTTPException(status_code=404, detail="API key not found or inactive.")
    return {"key_id": key_id, "status": "budget_removed"}


def _budget_payload(budget: ApiKeyBudget) -> dict[str, Any]:
    return {
        "daily_tokens": budget.daily_tokens,
        "monthly_tokens": budget.monthly_tokens,
        "daily_cost_usd": str(budget.daily_cost_usd) if budget.daily_cost_usd is not None else None,
        "monthly_cost_usd": (
            str(budget.monthly_cost_usd) if budget.monthly_cost_usd is not None else None
        ),
    }
