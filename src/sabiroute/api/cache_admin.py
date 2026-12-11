"""TBR-12/P-2 (phase 51) — response-cache status, entry list and clear.

D-12-E: counts and ages only. No cached body, no request body, no key is ever
returned by this route. It sits under ``/admin/*`` and inherits
``require_admin_key`` exactly as its neighbours do.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from ..cache.media_cache import MediaCache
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


def _media_cache(request: Request) -> MediaCache | None:
    gateway = getattr(request.app.state, "gateway", None)
    return getattr(gateway, "media_cache", None)


@router.get("/admin/cache/status")
def cache_status(request: Request) -> dict[str, Any]:
    """Hit, miss, bypass, eviction and expiry counts. Never a cached body.

    TBR-16 adds a ``media`` block beside the text-cache counts. It is
    ``None`` when media caching is disabled, which is the default: an
    operator can tell "off" from "on and empty" without guessing.
    """
    body = _cache(request).status()
    media = _media_cache(request)
    body["media"] = media.status() if media is not None else None
    return body


@router.get("/admin/cache")
def cache_entries(request: Request) -> dict[str, Any]:
    """P-2: key digest, deployment, hits, original request id and age."""
    return {"entries": _cache(request).list_entries()}


@router.delete("/admin/cache")
def cache_clear(request: Request) -> dict[str, Any]:
    """P-2: drop every cached response; report how many were removed."""
    return {"cleared": _cache(request).clear()}


__all__ = ["router"]
