"""TBR-13 — conversation metadata and hard delete.

D-13-E: metadata only, never message text. D-13-F: delete is a hard delete in
one operation, and a follow-up read returns 404. Both routes sit under
``/admin/*`` and inherit ``require_admin_key``.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from ..conversations.store import ConversationStore
from ..security.auth import require_admin_key

router = APIRouter(
    tags=["admin-conversations"],
    dependencies=[Depends(require_admin_key)],
)

def _store(request: Request) -> ConversationStore:
    gateway = getattr(request.app.state, "gateway", None)
    store: ConversationStore | None = getattr(gateway, "conversations", None)
    if store is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "Conversation storage is not enabled for this deployment.",
                    "type": "conversations_unavailable",
                }
            },
        )
    return store

def _require_tenant(tenant_id: str) -> str:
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
    return tenant_id

@router.get("/admin/conversations")
def list_conversations(
    request: Request, tenant_id: str = Query(...)
) -> dict[str, Any]:
    """Every conversation for one tenant, metadata only."""
    store = _store(request)
    items = store.list(_require_tenant(tenant_id))
    return {"tenant_id": tenant_id, "count": len(items), "items": items}

@router.get("/admin/conversations/{conversation_id}")
def conversation_metadata(
    request: Request,
    conversation_id: str,
    tenant_id: str = Query(...),
) -> dict[str, Any]:
    """One conversation's metadata. Never message text."""
    store = _store(request)
    metadata = store.metadata(_require_tenant(tenant_id), conversation_id)
    if metadata is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "message": "Conversation not found.",
                    "type": "not_found",
                }
            },
        )
    return metadata

@router.delete("/admin/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    request: Request,
    conversation_id: str,
    tenant_id: str = Query(...),
) -> Response:
    """Hard delete. A follow-up read returns 404 (D-13-F)."""
    store = _store(request)
    if not store.delete(_require_tenant(tenant_id), conversation_id):
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "message": "Conversation not found.",
                    "type": "not_found",
                }
            },
        )
    return Response(status_code=204)

__all__ = ["router"]
