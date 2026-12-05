"""Anthropic Messages protocol entry point (``POST /v1/messages``).

The route is registered only when ``SABIROUTE_ANTHROPIC_MESSAGES_ENABLED`` is
truthy. While the flag is off the endpoint does not exist, so the gateway
answers 404 exactly as if the protocol were unsupported -- the default.

This route serves text, tool round-trips and streaming; streaming is re-framed
from the gateway's chat-completions SSE into Anthropic events by
``streaming.py``, so routing, health, settlement and telemetry are the same on
both paths. The handler parses the Messages body, projects it onto a
chat-completions body and hands that to ``chat_completions`` *in process*:
this is a protocol adapter, not a second policy path (FS-001 goal 4).

Anything the route cannot serve faithfully is refused with a protocol-native
400 -- images and the fields the parser refuses -- before any provider call.
Silently degrading them would change what the model was asked to do while
returning 200.

Tool requests inherit the budget estimator's contract: a tool-carrying request
on a key with a configured budget is refused by ``completions.py`` because the
estimator cannot size it. That refusal is honest and pre-existing; it is not
bypassed here.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError

from ..api.completions import ChatCompletionRequest, chat_completions
from ..security.auth import require_client_key
from .anthropic_messages import parse_messages_request
from .errors import ProtocolError
from .projection import (
    projection_stats,
    to_chat_completions_body,
    to_messages_error,
    to_messages_response,
)
from .streaming import to_messages_stream

FLAG_ENV: Final = "SABIROUTE_ANTHROPIC_MESSAGES_ENABLED"
_TRUTHY: Final = frozenset({"1", "true", "yes", "on"})

_bearer = HTTPBearer(auto_error=False)


def messages_protocol_enabled() -> bool:
    """Return True when the Anthropic Messages protocol is switched on."""
    return os.environ.get(FLAG_ENV, "").strip().lower() in _TRUTHY


async def authenticate_messages_client(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None,
    x_api_key: str | None,
) -> None:
    """Accept Anthropic's ``x-api-key`` or a bearer credential.

    Anthropic SDKs send ``x-api-key``; the gateway's own authentication path
    reads a bearer credential. Mapping the former onto the latter means the
    Messages route shares one authentication implementation -- the store lookup,
    the fail-closed behaviour and ``request.state.api_identity`` are untouched.

    Authentication runs here rather than as a router dependency so a denial can
    be rendered in the Anthropic error envelope at the top level: FastAPI's
    dependency path nests ``detail`` under a ``detail`` key, which is not a shape
    a Messages client expects.
    """
    if credentials is None and x_api_key:
        credentials = HTTPAuthorizationCredentials(
            scheme="Bearer", credentials=x_api_key
        )
    await require_client_key(request, credentials)


def _anthropic_envelope(exc: HTTPException) -> dict[str, Any]:
    """Re-shape a gateway ``HTTPException`` detail into an Anthropic envelope."""
    detail: Any = exc.detail
    error = detail.get("error") if isinstance(detail, Mapping) else None
    if isinstance(error, Mapping):
        return {
            "type": "error",
            "error": {
                "type": str(error.get("type", "api_error")),
                "message": str(error.get("message", "")),
            },
        }
    return {
        "type": "error",
        "error": {"type": "api_error", "message": "The gateway denied the request."},
    }


router = APIRouter(tags=["protocols"])


def _protocol_error(
    message: str, *, status_code: int = 400, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=ProtocolError(message).to_body(),
        headers=headers,
    )


def _cache_marker_headers(stats: dict[str, int]) -> dict[str, str]:
    """FS-001 M5a: say what happened to the client's cache markers.

    Sent only for a request that carried markers, so the header means "we
    handled markers here" rather than "we handled zero of nothing". ``forwarded``
    are markers still attached to the same prompt prefix; ``dropped`` are those
    the projection collapsed away, which would never have hit.
    """
    if not stats.get("cache_markers_sent"):
        return {}
    return {
        "X-Sabiroute-Cache-Markers": (
            f"forwarded={stats['cache_markers_forwarded']},"
            f"dropped={stats['cache_markers_dropped']}"
        )
    }


def _routing_headers(response: Response) -> dict[str, str]:
    """Carry the gateway's own routing headers onto the Messages response.

    Same names and values as the chat-completions route, so a client (or a
    support transcript) can trace a Messages request through the same
    deployment/policy/attempt fields. Provider-controlled headers and
    ``content-*`` are never copied.
    """
    return {
        name: value
        for name, value in response.headers.items()
        if name.lower().startswith("x-sabiroute-")
    }


@router.post("/v1/messages")
async def create_message(
    payload: dict[str, Any],
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    x_api_key: Annotated[str | None, Header(alias="x-api-key")] = None,
) -> Response:
    """Anthropic Messages -> chat completions -> Messages response."""
    try:
        await authenticate_messages_client(request, credentials, x_api_key)
    except HTTPException as exc:
        return JSONResponse(
            status_code=exc.status_code,
            content=_anthropic_envelope(exc),
            headers=exc.headers,
        )

    try:
        internal = parse_messages_request(payload)
    except ProtocolError as exc:
        return JSONResponse(status_code=exc.status_code, content=exc.to_body())

    projected = to_chat_completions_body(internal)
    marker_stats = projection_stats(internal, projected)
    try:
        chat_payload = ChatCompletionRequest.model_validate(projected)
    except ValidationError:
        # The projection cannot fail validation for a request that parsed, so
        # this is a defect, not a client error. Say so without echoing the body.
        return _protocol_error(
            "the translated request could not be validated",
            status_code=400,
        )

    # FS-007: mark the protocol on the shared request so resolution can consult
    # this protocol's aliases. Set after authentication and parsing, so a
    # refused request never reaches resolution at all.
    request.state.sabiroute_protocol = "messages"
    chat_response = await chat_completions(chat_payload, request)
    headers = _routing_headers(chat_response)
    headers.update(_cache_marker_headers(marker_stats))

    if isinstance(chat_response, StreamingResponse):
        headers["Cache-Control"] = "no-cache"
        headers["X-Accel-Buffering"] = "no"
        return StreamingResponse(
            to_messages_stream(
                chat_response.body_iterator, requested_model=internal.model
            ),
            status_code=200,
            media_type="text/event-stream",
            headers=headers,
        )

    if not isinstance(chat_response, JSONResponse):
        return _protocol_error(
            "the gateway returned an unsupported response shape",
            status_code=500,
            headers=headers,
        )

    body = json.loads(bytes(chat_response.body))
    if chat_response.status_code != 200:
        return JSONResponse(
            status_code=chat_response.status_code,
            content=to_messages_error(chat_response.status_code, body),
            headers=headers,
        )

    try:
        content = to_messages_response(body, requested_model=internal.model)
    except ValueError:
        # A provider tool call the Messages shape cannot represent faithfully.
        return JSONResponse(
            status_code=502,
            content=to_messages_error(
                502,
                {"error": {"message": "The provider returned an unreadable tool call."}},
            ),
            headers=headers,
        )

    return JSONResponse(status_code=200, content=content, headers=headers)
