"""FS-006 phase 34 — memory lifecycle admin surfaces and client proposals.

All mutations are admin-key gated (``require_admin_key``); the project scope
of a client proposal comes from the authenticated identity, never from a
client-supplied project id. Error payloads carry the SabiRoute error shape and
never echo fact content.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError

from ..memory import lifecycle
from ..security.auth import require_admin_key, require_client_key
from ..security.keys import ApiKeyRecord

router = APIRouter(
    tags=["memory-lifecycle"], dependencies=[Depends(require_admin_key)]
)
# Client-facing proposal surface; client auth, not admin.
proposal_router = APIRouter(
    tags=["memory-lifecycle"], dependencies=[Depends(require_client_key)]
)
# Module singleton like completions.py: B008 forbids Depends() calls in
# argument defaults, so the endpoint shares this instead.
_client_identity_dependency = Depends(require_client_key)


def _engine(request: Request) -> Any:
    gateway = getattr(request.app.state, "gateway", None)
    store = getattr(gateway, "key_store", None)
    engine = getattr(store, "_engine", None)
    if engine is None:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "The memory store is unavailable.",
                    "type": "sabiroute_memory_store_unavailable",
                }
            },
        )
    return engine


def _lifecycle_http_error(exc: lifecycle.LifecycleError) -> HTTPException:
    status = 409
    if exc.kind == "fact_not_found":
        status = 404
    elif exc.kind in ("fact_oversize", "invalid_retention", "invalid_token_cap"):
        status = 422
    return HTTPException(
        status_code=status,
        detail={"error": {"message": exc.kind, "type": "memory_lifecycle_error"}},
    )


class SettingsBody(BaseModel):
    enabled: bool
    retention_days: int = Field(default=lifecycle.DEFAULT_RETENTION_DAYS, ge=1)
    max_injected_tokens: int = Field(
        default=lifecycle.DEFAULT_MAX_INJECTED_TOKENS, ge=1
    )


class ProposalBody(BaseModel):
    content: str = Field(min_length=1, max_length=lifecycle.MAX_FACT_CHARS)
    source_client: str = Field(default="", max_length=64)


class EditBody(BaseModel):
    content: str = Field(min_length=1, max_length=lifecycle.MAX_FACT_CHARS)


@router.get("/admin/memory/facts")
def list_facts(
    request: Request,
    project_id: str,
    include_deleted: bool = False,
) -> dict[str, Any]:
    engine = _engine(request)
    try:
        facts = lifecycle.list_facts(
            engine, project_id=project_id, include_deleted=include_deleted
        )
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "The memory store is unavailable.",
                    "type": "sabiroute_memory_store_unavailable",
                }
            },
        ) from exc
    return {"project_id": project_id, "facts": facts}


@router.get("/admin/memory/export")
def export_facts(
    request: Request,
    project_id: str,
) -> Any:
    from fastapi.responses import PlainTextResponse

    engine = _engine(request)
    try:
        body = lifecycle.export_jsonl(engine, project_id=project_id)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "The memory store is unavailable.",
                    "type": "sabiroute_memory_store_unavailable",
                }
            },
        ) from exc
    return PlainTextResponse(body, media_type="application/x-ndjson")


@router.put("/admin/memory/settings")
def put_settings(
    request: Request,
    project_id: str,
    body: SettingsBody,
) -> dict[str, Any]:
    engine = _engine(request)
    try:
        return lifecycle.put_settings(
            engine,
            project_id=project_id,
            enabled=body.enabled,
            retention_days=body.retention_days,
            max_injected_tokens=body.max_injected_tokens,
        )
    except lifecycle.LifecycleError as exc:
        raise _lifecycle_http_error(exc) from exc


@router.post("/admin/memory/facts/{fact_id}/accept")
def accept_fact(
    request: Request,
    fact_id: str,
) -> dict[str, Any]:
    engine = _engine(request)
    try:
        return lifecycle.accept(engine, fact_id=fact_id, accepted_by="admin")
    except lifecycle.LifecycleError as exc:
        raise _lifecycle_http_error(exc) from exc


@router.put("/admin/memory/facts/{fact_id}")
def edit_fact(
    request: Request,
    fact_id: str,
    body: EditBody,
) -> dict[str, Any]:
    engine = _engine(request)
    try:
        return lifecycle.edit(
            engine, fact_id=fact_id, content=body.content, edited_by="admin"
        )
    except lifecycle.LifecycleError as exc:
        raise _lifecycle_http_error(exc) from exc


@router.delete("/admin/memory/facts/{fact_id}")
def delete_fact(
    request: Request,
    fact_id: str,
) -> dict[str, Any]:
    engine = _engine(request)
    try:
        return lifecycle.delete_fact(engine, fact_id=fact_id)
    except lifecycle.LifecycleError as exc:
        raise _lifecycle_http_error(exc) from exc


@router.delete("/admin/memory/projects/{project_id}")
def delete_project(
    request: Request,
    project_id: str,
) -> dict[str, Any]:
    engine = _engine(request)
    try:
        count = lifecycle.delete_project_facts(engine, project_id=project_id)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": {
                    "message": "The memory store is unavailable.",
                    "type": "sabiroute_memory_store_unavailable",
                }
            },
        ) from exc
    return {"project_id": project_id, "deleted": count}


@proposal_router.post("/v1/memory/proposals", status_code=201)
def propose_fact(
    request: Request,
    body: ProposalBody,
    record: ApiKeyRecord = _client_identity_dependency,
) -> dict[str, Any]:
    """A client key proposes a fact for its own project. Proposals are never
    auto-accepted (FS-006 Q1); the project comes from the authenticated
    identity, never from the request body."""
    engine = _engine(request)
    try:
        return lifecycle.propose(
            engine,
            project_id=record.project_id,
            content=body.content,
            source_client=body.source_client or record.key_id,
            proposed_by=record.key_id,
        )
    except lifecycle.LifecycleError as exc:
        raise _lifecycle_http_error(exc) from exc


__all__ = ["proposal_router", "router"]
