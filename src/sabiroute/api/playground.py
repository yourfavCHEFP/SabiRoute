"""TBR-17 slice 3 — the admin playground.

The playground is the console's one write, and it is deliberately not a
special path. It authenticates with a **client key** (D-17-B: "a normal
gateway client"), forwards the caller's own credential to
``POST /v1/chat/completions``, and is metered, settled and tagged exactly like
any other client call. The only things it adds are a config gate, an hourly
cap and a ``surface: playground`` label on the request trace.

Off by default (D-17-C): while ``playground.enabled`` is false the route is
never mounted, so the surface is absent rather than refused.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..config.models import PlaygroundSettings
from ..security.auth import require_client_key

#: The label written onto the request trace. It is descriptive only.
SURFACE = "playground"
#: The header the playground sets on its own forwarded call.
SURFACE_HEADER = "X-SabiRoute-Surface"
#: The gateway path the playground runs through, unchanged.
CHAT_PATH = "/v1/chat/completions"


class PlaygroundRequest(BaseModel):
    """One playground call: a model and messages, nothing else."""

    model: str = Field(min_length=1, max_length=256)
    messages: list[dict[str, Any]] = Field(min_length=1, max_length=200)
    max_tokens: int | None = Field(default=None, ge=1)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)


class HourlyCap:
    """A per-tenant sliding-hour cap, held in memory.

    This is a guard against a runaway console, not a billing control: the
    durable ledger is the billing record. A restart resets the window, which
    is the safe direction — it can only let a call through, never block one.
    """

    __slots__ = ("_limit", "_window", "_hits")

    def __init__(self, limit: int, window_seconds: float = 3600.0) -> None:
        self._limit = limit
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def take(self, tenant: str, now: float | None = None) -> tuple[bool, int]:
        """Record one call. Returns ``(allowed, retry_after_seconds)``."""
        moment = time.monotonic() if now is None else now
        hits = self._hits.setdefault(tenant, deque())
        cutoff = moment - self._window
        while hits and hits[0] <= cutoff:
            hits.popleft()
        if len(hits) >= self._limit:
            retry = int(hits[0] + self._window - moment) + 1
            return False, max(retry, 1)
        hits.append(moment)
        return True, 0

    def remaining(self, tenant: str, now: float | None = None) -> int:
        """Calls still available in the current window."""
        moment = time.monotonic() if now is None else now
        hits = self._hits.get(tenant)
        if not hits:
            return self._limit
        cutoff = moment - self._window
        live = sum(1 for hit in hits if hit > cutoff)
        return max(self._limit - live, 0)


def build_router(state: Any, settings: PlaygroundSettings) -> APIRouter:
    """The playground route. Only called when the feature is enabled."""
    router = APIRouter(tags=["playground"])
    cap = HourlyCap(settings.max_calls_per_hour)
    state.playground_cap = cap

    @router.post("/admin/playground", dependencies=[Depends(require_client_key)])
    async def run_playground(
        payload: PlaygroundRequest,
        request: Request,
    ) -> dict[str, Any]:
        identity = getattr(request.state, "api_identity", None)
        tenant = getattr(identity, "project_id", None) or "unknown"
        allowed, retry_after = cap.take(tenant)
        if not allowed:
            # Refused before any provider attempt, so no settlement is written.
            raise HTTPException(
                status_code=429,
                detail={
                    "error": {
                        "message": "Playground hourly cap reached.",
                        "type": "playground_rate_limited",
                        "retry_after_seconds": retry_after,
                    }
                },
                headers={"Retry-After": str(retry_after)},
            )

        body: dict[str, Any] = {
            "model": payload.model,
            "messages": payload.messages,
            "max_tokens": (
                settings.max_tokens
                if payload.max_tokens is None
                else min(payload.max_tokens, settings.max_tokens)
            ),
        }
        if payload.temperature is not None:
            body["temperature"] = payload.temperature

        headers = {SURFACE_HEADER: SURFACE}
        authorization = request.headers.get("authorization")
        if authorization:
            headers["Authorization"] = authorization

        transport = httpx.ASGITransport(app=request.app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://playground.internal",
            timeout=120.0,
        ) as client:
            response = await client.post(CHAT_PATH, json=body, headers=headers)

        try:
            parsed: Any = response.json()
        except ValueError:
            parsed = {"raw": response.text[:2000]}

        return {
            "surface": SURFACE,
            "status": response.status_code,
            "body": parsed,
            "remaining_this_hour": cap.remaining(tenant),
        }

    return router


__all__ = [
    "CHAT_PATH",
    "HourlyCap",
    "PlaygroundRequest",
    "SURFACE",
    "SURFACE_HEADER",
    "build_router",
]
