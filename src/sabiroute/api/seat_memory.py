"""FS-008 S2 (§11): seats may propose project memory, never accept it.

A seat key is an ordinary client key bound to exactly one seat. This route
adds the seat-scoped proposal surface the spec names
(``POST /api/seats/<id>/memory/propose``) and nothing else:

- the project comes from the authenticated identity, never the body;
- the key must be bound to the seat named in the path, so one seat cannot
  propose as another;
- a revoked binding or a closed seat is refused;
- the fact is stored ``proposed`` and is never auto-accepted (FS-006 Q1).

There is no accept route here. Acceptance stays admin-only, which is what
makes "seats propose only" (D-6) true rather than merely documented.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..memory import lifecycle
from ..security.auth import require_client_key
from ..security.keys import ApiKeyRecord

router = APIRouter(prefix="/api/seats", tags=["seat-memory"])

_client_identity_dependency = Depends(require_client_key)


class SeatProposalBody(BaseModel):
    """A seat's proposed fact. The project is never taken from here."""

    content: str = Field(min_length=1, max_length=500)
    source_client: str | None = None


def _seat_store(request: Request) -> Any:
    """Resolve the seat store the CLI writes, honouring the same override."""

    from ..seat_cli import JsonSeatStore, _default_state_dir

    override = getattr(request.app.state, "seat_state_dir", None)
    state_dir = override if override is not None else _default_state_dir()
    return JsonSeatStore(state_dir / "seats.json")


def _engine(request: Request) -> Any:
    gateway = getattr(request.app.state, "gateway", None)
    engine = getattr(gateway, "key_store", None)
    engine = getattr(engine, "_engine", None)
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


def _refuse(status: int, kind: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status, detail={"error": {"message": message, "type": kind}}
    )


@router.post("/{seat_id}/memory/propose", status_code=201)
def propose_from_seat(
    seat_id: str,
    body: SeatProposalBody,
    request: Request,
    record: ApiKeyRecord = _client_identity_dependency,
) -> dict[str, Any]:
    """Store a seat's proposed fact. Never accepts it."""

    store = _seat_store(request)
    binding = store.get_key_binding(record.key_id)
    if binding is None:
        raise _refuse(
            403,
            "not_a_seat_key",
            "This key is not bound to a seat; use /v1/memory/proposals instead.",
        )
    if binding.seat_id != seat_id:
        raise _refuse(
            403,
            "seat_key_mismatch",
            "This key is bound to a different seat.",
        )
    if binding.revoked_at is not None:
        raise _refuse(403, "seat_key_revoked", "This seat key has been revoked.")

    seat = store.get_seat(seat_id)
    if seat is None:
        raise _refuse(404, "seat_not_found", "No such seat.")
    if seat.closed_at is not None:
        raise _refuse(403, "seat_closed", "This seat is closed.")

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
        raise HTTPException(
            status_code=400,
            detail={"error": {"message": str(exc), "type": "invalid_proposal"}},
        ) from exc


__all__ = ["router"]
