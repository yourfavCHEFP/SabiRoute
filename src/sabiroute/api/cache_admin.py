"""TBR-12 — read-only response-cache status.

D-12-E: counts and ages only. No cached body, no request body, no key is ever
returned by this route. It sits under ``/admin/*`` and inherits
``require_admin_key`` exactly as its neighbours do.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from ..cache.response_cache import ResponseCache
from ..security.auth import require_admin_key

router = APIRouter(
    tags=["admin-cache"],
    dependencies=[Depends(require_admin_key)],
)

def _cache(request: Request) -> ResponseCache:
    gateway = getattr(request.app.state, "gateway", None)
    cache: ResponseCache | None = getattr(gateway, "response_cache", None)
    if cache is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "Response caching is not enabled for this deployment.",
                    "type": "cache_unavailable",
                }
            },
        )
    return cache

@router.get("/admin/cache/status")
def cache_status(request: Request) -> dict[str, Any]:
    """Hit, miss, bypass, eviction and expiry counts. Never a cached body."""
    return _cache(request).status()

__all__ = ["router"]
