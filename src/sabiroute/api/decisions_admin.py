"""FS-002 admin read surface: capabilities, decisions, and one decision.

Read-only by construction -- there is no mutating route here, no public route,
and no new response header carrying evidence. All three endpoints inherit the
router-level ``require_admin_key`` dependency, so they live with the rest of
``/admin/*`` and authenticate exactly as their neighbours do.

Nothing is echoed raw: the decision rows are redacted at write time (see
``decisions.py``), so these handlers serialise stored values rather than
filtering request content on the way out.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from ..decisions import query_decisions, read_decision
from ..evidence import CapabilityEvidence
from ..security.auth import require_admin_key

router = APIRouter(
    tags=["admin-decisions"],
    dependencies=[Depends(require_admin_key)],
)


def _state(request: Request) -> Any:
    return request.app.state.gateway


def _engine(request: Request) -> Any:
    store = getattr(_state(request), "key_store", None)
    engine = getattr(store, "_engine", None)
    if engine is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "The decision record is unavailable.",
                    "type": "sabiroute_decision_store_unavailable",
                }
            },
        )
    return engine


def _parse_timestamp(raw: str | None, field: str) -> datetime | None:
    """Parse an ISO-8601 query bound, or reject it.

    A silently ignored bad timestamp would return a wider window than the
    caller asked for, which is the wrong direction to be wrong in.
    """
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": f"{field} must be an ISO-8601 timestamp.",
                    "type": "invalid_request_error",
                }
            },
        ) from None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


@router.get("/admin/capabilities")
async def list_capabilities(request: Request) -> dict[str, Any]:
    """Declared value and evidence status per deployment and capability.

    ``evidence`` off (no rows configured) is reported as ``not_configured``
    rather than an empty verified list: an operator must be able to tell
    "nothing is recorded" from "nothing is required".
    """
    state = _state(request)
    evidence: CapabilityEvidence = getattr(state.router, "evidence", CapabilityEvidence())

    items: list[dict[str, Any]] = []
    now = datetime.now(UTC)
    for deployment in state.registry.list_deployments():
        profile = deployment.capabilities
        for capability in sorted(profile.supported, key=lambda item: item.value):
            status = "not_configured"
            reason = None
            if evidence:
                resolution = evidence.resolve(deployment.name, capability.value, now=now)
                status = resolution.status
                reason = resolution.reason_code
            items.append(
                {
                    "deployment": deployment.name,
                    "capability": capability.value,
                    "declared": True,
                    "evidence_status": status,
                    "reason_code": reason,
                }
            )
        for capability in sorted(profile.unsupported, key=lambda item: item.value):
            items.append(
                {
                    "deployment": deployment.name,
                    "capability": capability.value,
                    "declared": False,
                    "evidence_status": "unsupported",
                    "reason_code": f"unsupported:{capability.value}",
                }
            )

    return {"evidence_configured": bool(evidence), "capabilities": items}


@router.get("/admin/decisions/{logical_request_id}")
async def get_decision(request: Request, logical_request_id: str) -> dict[str, Any]:
    """One decision with its ordered events. 404 when absent, never a blank body."""
    record = read_decision(_engine(request), logical_request_id)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {"message": "Unknown logical request id.", "type": "not_found"}
            },
        )
    return record


@router.get("/admin/decisions")
async def list_decisions(
    request: Request,
    deployment: str | None = None,
    reason_code: str | None = None,
    since: str | None = None,
    until: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Bounded, filtered, paginated decision listing."""
    if limit < 1 or limit > 200:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "limit must be between 1 and 200.",
                    "type": "invalid_request_error",
                }
            },
        )
    if offset < 0:
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "offset must be zero or greater.",
                    "type": "invalid_request_error",
                }
            },
        )
    items, total = query_decisions(
        _engine(request),
        deployment=deployment,
        reason_code=reason_code,
        since=_parse_timestamp(since, "since"),
        until=_parse_timestamp(until, "until"),
        limit=limit,
        offset=offset,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}


__all__ = ["router"]
