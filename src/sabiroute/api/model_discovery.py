"""Model discovery for clients (FS-003).

``GET /v1/models`` answers the one question a restricted key needs up front:
which names may it call? The answer is the caller's own allowlist when the key
carries one, and the set of names that resolve today when it does not.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ..security.auth import require_client_key

# Auth is a router dependency, matching the completions router: every route in
# this module requires a client key, and none may be added that skips it.
router = APIRouter(tags=["models"], dependencies=[Depends(require_client_key)])


def resolvable_models(state: Any) -> list[str]:
    """Every name a request can currently resolve to: deployments, combos, policies."""
    names = [deployment.name for deployment in state.registry.list_deployments()]
    combos = getattr(state, "combos", None)
    if combos is not None:
        names.extend(combo.name for combo in combos.list())
    names.extend(policy.name for policy in state.policies.list())
    return names


@router.get("/v1/models")
async def list_models(request: Request) -> dict[str, Any]:
    """List the model names this API key may call."""
    state = request.app.state.gateway
    identity = getattr(request.state, "api_identity", None)
    allowed = getattr(identity, "allowed_models", None)
    names = sorted(allowed) if allowed is not None else sorted(resolvable_models(state))
    return {
        "object": "list",
        "data": [
            {"id": name, "object": "model", "owned_by": "sabiroute"} for name in names
        ],
    }
