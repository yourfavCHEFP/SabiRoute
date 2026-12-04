"""Anthropic Messages protocol entry point (``POST /v1/messages``).

The route is registered only when ``SABIROUTE_ANTHROPIC_MESSAGES_ENABLED`` is
truthy. While the flag is off the endpoint does not exist, so the gateway
answers 404 exactly as if the protocol were unsupported -- the default.

M1 serves **text only, non-streaming**. The handler parses the Messages body,
projects it onto a chat-completions body and hands that to ``chat_completions``
*in process*. Authentication, accounting, routing, health, fallback and
telemetry are therefore the ones ``/v1/chat/completions`` already uses: this is
a protocol adapter, not a second policy path (FS-001 goal 4).

Anything M1 cannot serve faithfully is refused with a protocol-native 400 --
tools, streaming, images and refused fields. Silently degrading them would change
what the model was asked to do while returning 200.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError

from ..api.completions import ChatCompletionRequest, chat_completions
from ..security.auth import require_client_key
from .anthropic_messages import parse_messages_request
from .errors import ProtocolError
from .internal import InternalRequest
from .projection import (
    to_chat_completions_body,
    to_messages_error,
    to_messages_response,
)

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


def _m1_scope_refusal(internal: InternalRequest) -> str | None:
    """Why M1 cannot serve this request, or None when it can."""
    if internal.requires_tools():
        return "tools are not supported on this route yet"
    if internal.stream:
        return "streaming is not supported on this route yet"
    return None


def _protocol_error(
    message: str, *, status_code: int = 400, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=ProtocolError(message).to_body(),
        headers=headers,
    )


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

    refusal = _m1_scope_refusal(internal)
    if refusal is not None:
        return _protocol_error(refusal)

    projected = to_chat_completions_body(internal)
    try:
        chat_payload = ChatCompletionRequest.model_validate(projected)
    except ValidationError:
        # The projection cannot fail validation for a request that parsed, so
        # this is a defect, not a client error. Say so without echoing the body.
        return _protocol_error(
            "the translated request could not be validated",
            status_code=400,
        )

    chat_response = await chat_completions(chat_payload, request)
    headers = _routing_headers(chat_response)

    if not isinstance(chat_response, JSONResponse):
        # The only non-JSON success path is streaming, which is refused above.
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

    return JSONResponse(
        status_code=200,
        content=to_messages_response(body, requested_model=internal.model),
        headers=headers,
    )
