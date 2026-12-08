"""TBR-15 — read-only agent-protocol status.

Counts and names only. A peer URL is config, not a reading, and a task's
payload is the caller's, so neither appears here.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ..security.auth import require_admin_key

router = APIRouter(tags=["admin"])


@router.get("/admin/agent-protocols", dependencies=[Depends(require_admin_key)])
def agent_protocols_status(request: Request) -> dict[str, Any]:
    """A2A task-store counts and ACP peer names. Never a payload or a URL."""
    gateway = getattr(request.app.state, "gateway", None)
    tasks = getattr(gateway, "a2a_tasks", None)
    acp = getattr(gateway, "acp_client", None)
    return {
        "a2a": tasks.status() if tasks is not None else None,
        "acp": acp.status() if acp is not None else None,
    }


__all__ = ["router"]
