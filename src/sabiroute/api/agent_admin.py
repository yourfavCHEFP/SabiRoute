"""TBR-15 / TBR-14 — read-only admin status surfaces.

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


@router.get("/admin/console", dependencies=[Depends(require_admin_key)])
def console_status(request: Request) -> dict[str, Any]:
    """TBR-14: whether the console may render its write controls.

    A read, so the console can decide what to draw without a write attempt.
    The flag is the only thing here; the console learns nothing else.
    """
    gateway = getattr(request.app.state, "gateway", None)
    config = getattr(gateway, "config", None)
    console = getattr(config, "console", None)
    playground = getattr(config, "playground", None)
    seat_dashboard = getattr(config, "seat_dashboard", None)
    harness_plane = getattr(config, "harness_plane", None)
    return {
        "writes_enabled": bool(getattr(console, "writes_enabled", False)),
        # TBR-17: the playground is a separate switch, so the console can say
        # "off" without probing a route that is not mounted.
        "playground_enabled": bool(getattr(playground, "enabled", False)),
        # FS-014 (phase 46.3): same posture. Seat routes mount only when both
        # switches are on (main._seat_dashboard_enabled).
        "seat_dashboard_enabled": bool(
            getattr(harness_plane, "enabled", False)
            and getattr(seat_dashboard, "enabled", False)
        ),
    }


__all__ = ["router"]
