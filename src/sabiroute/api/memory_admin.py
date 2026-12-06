"""TBR-10 — three read-only admin memory surfaces.

All three sit under ``/admin/*`` and inherit ``require_admin_key``, so they
authenticate exactly as their neighbours. D-10-D is enforced here and nowhere
else: counts and status only, never block text. Nothing writes memory from
this surface; it reads from a caller-supplied ``MemoryStore`` and reports what
exists.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..memory.store import MemoryStore
from ..security.auth import require_admin_key

router = APIRouter(
    tags=["admin-memory"],
    dependencies=[Depends(require_admin_key)],
)


def _store(request: Request) -> MemoryStore:
    gateway = getattr(request.app.state, "gateway", None)
    store: MemoryStore | None = getattr(gateway, "memory_store", None)
    if store is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "Memory is not configured for this deployment.",
                    "type": "memory_unavailable",
                }
            },
        )
    return store


@router.get("/admin/memory/status")
def memory_status(request: Request, tenant_id: str = Query(...)) -> dict[str, Any]:
    """One tenant's memory status: presence plus per-scope counts."""
    if not tenant_id.strip():
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "tenant_id must be non-empty.",
                    "type": "invalid_request_error",
                }
            },
        )
    store = _store(request)
    return {
        "tenant_id": tenant_id,
        "configured": store.total_blocks() > 0,
        "counts": store.counts(tenant_id),
    }


@router.get("/admin/memory/counts")
def memory_counts(request: Request, tenant_id: str = Query(...)) -> dict[str, Any]:
    """Per-scope block counts for one tenant. No block text is returned."""
    if not tenant_id.strip():
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "tenant_id must be non-empty.",
                    "type": "invalid_request_error",
                }
            },
        )
    store = _store(request)
    return {"tenant_id": tenant_id, "counts": store.counts(tenant_id)}


@router.get("/admin/memory/search")
def memory_search(
    request: Request,
    tenant_id: str = Query(...),
    query: str = Query(...),
) -> dict[str, Any]:
    """Search stored blocks by substring for one tenant. Returns count only."""
    if not tenant_id.strip() or not query.strip():
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "message": "tenant_id and query are required.",
                    "type": "invalid_request_error",
                }
            },
        )
    store = _store(request)
    # Search the tenant's own adopted capabilities (D-10-B); D-10-D: only a
    # count is returned, never the matched text.
    hits = store.search(tenant_id, query, store.capabilities_for(tenant_id))
    return {"tenant_id": tenant_id, "query": query, "matches": len(hits)}


__all__ = ["router"]
