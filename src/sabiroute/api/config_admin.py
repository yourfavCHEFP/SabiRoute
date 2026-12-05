"""FS-005 admin read surface: the effective policy version and its digest.

Read-only and admin-only. Returns identity, not content: the payload names the
policy, its schema version, the digest of the normalized document and when it
was loaded. No secrets, and no route table, so the endpoint cannot leak a
deployment layout to a non-admin who happens to reach it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request

from ..security.auth import require_admin_key

router = APIRouter(
    tags=["admin-config"],
    dependencies=[Depends(require_admin_key)],
)


@router.get("/admin/config/policy")
def config_policy(request: Request) -> dict[str, Any]:
    """Report the loaded policy's identity, never its contents."""
    policy = getattr(request.app.state, "policy", None)
    if policy is None:
        return {
            "policy_name": None,
            "schema_version": None,
            "digest": None,
            "loaded_at": None,
        }

    document = policy.document
    return {
        "policy_name": document.policy_name,
        "schema_version": document.schema_version,
        "digest": policy.digest,
        "loaded_at": getattr(request.app.state, "policy_loaded_at", None)
        or datetime.now(UTC).isoformat(),
    }
