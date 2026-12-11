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
from ..cache.semantic_cache import SemanticCache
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


def _semantic_cache(request: Request) -> SemanticCache | None:
    gateway = getattr(request.app.state, "gateway", None)
    return getattr(gateway, "semantic_cache", None)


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
    # P-2 slice 2: ``None`` when the semantic layer is off, which is the
    # default, so an operator can tell "off" from "on and empty".
    semantic = _semantic_cache(request)
    body["semantic"] = semantic.status() if semantic is not None else None
    return body


@router.get("/admin/cache")
def cache_entries(request: Request) -> dict[str, Any]:
    """P-2: key digest, deployment, hits, original request id and age.

    Slice 2 adds the semantic layer's entries under their own key. They are
    listed separately because a semantic entry is found by similarity, not
    by key, and an operator must be able to see which is which.
    """
    semantic = _semantic_cache(request)
    return {
        "entries": _cache(request).list_entries(),
        "semantic_entries": semantic.list_entries() if semantic is not None else None,
    }


@router.delete("/admin/cache")
def cache_clear(request: Request) -> dict[str, Any]:
    """P-2: drop every cached response; report how many were removed.

    Slice 2 clears both layers: a clear that left semantic entries behind
    would be a clear that did not clear.
    """
    semantic = _semantic_cache(request)
    return {
        "cleared": _cache(request).clear(),
        "semantic_cleared": semantic.clear() if semantic is not None else None,
    }


__all__ = ["router"]
