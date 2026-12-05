"""OpenAI Responses protocol entry point (``POST /v1/responses``).

Registered only when ``SABIROUTE_OPENAI_RESPONSES_ENABLED`` is truthy. While the
flag is off the endpoint does not exist and the gateway answers 404, exactly as
it does for any protocol it does not speak -- the default.

This is the protocol Codex needs. Since February 2026 ``wire_api = "chat"`` is a
hard error in Codex and ``responses`` is the only value its ``WireApi`` enum has
(codex discussion #7782), so a gateway that cannot answer ``/v1/responses``
cannot serve Codex at all.

The handler parses the Responses body, projects it onto a chat-completions body
and hands that to ``chat_completions`` *in process*, so routing, health,
settlement and telemetry stay the same policy path as every other protocol
(FS-001 goal 4).

Streaming is re-framed from the gateway's chat-completions SSE into Responses
events by ``responses_streaming.py``, so routing, health, settlement and
telemetry are the same on both paths. Function tools round-trip too: Responses
``tools`` project onto chat ``tools``, and a provider ``tool_calls`` reply comes
back as ``function_call`` output items.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError

from ..api.completions import ChatCompletionRequest, chat_completions
from ..security.auth import require_client_key
from .errors import ProtocolError
from .openai_responses import (
    ResponsesProtocolError,
    parse_responses_request,
    to_responses_error,
    to_responses_response,
)
from .projection import projection_stats, to_chat_completions_body
from .responses_streaming import to_responses_stream

FLAG_ENV: Final = "SABIROUTE_OPENAI_RESPONSES_ENABLED"
_TRUTHY: Final = frozenset({"1", "true", "yes", "on"})

_bearer = HTTPBearer(auto_error=False)

router = APIRouter(tags=["protocols"])


def responses_protocol_enabled() -> bool:
    """Return True when the OpenAI Responses protocol is switched on."""
    return os.environ.get(FLAG_ENV, "").strip().lower() in _TRUTHY


def _error_body(message: str) -> dict[str, Any]:
    return ResponsesProtocolError(message).to_body()


def _cache_marker_headers(stats: dict[str, int]) -> dict[str, str]:
    """FS-001 M5a: say what happened to the client's cache markers.

    Same contract as the Messages route: present only when markers were sent,
    ``forwarded`` are markers still on the same prompt prefix, ``dropped`` are
    those the projection collapsed away and that could never have hit.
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
    """Carry the gateway's own routing headers onto the Responses response.

    Same names and values as the chat-completions route, so a client or a support
    transcript can trace a Responses request through the deployment/policy/attempt
    fields. Provider-controlled headers and ``content-*`` are never copied.
    """
    return {
        name: value
        for name, value in response.headers.items()
        if name.lower().startswith("x-sabiroute-")
    }


def _denial(exc: Any) -> JSONResponse:
    """Render a gateway denial in the OpenAI error envelope (top level)."""
    detail = getattr(exc, "detail", None)
    error = detail.get("error") if isinstance(detail, Mapping) else None
    message = error.get("message") if isinstance(error, Mapping) else None
    return JSONResponse(
        status_code=getattr(exc, "status_code", 401),
        content=_error_body(
            message if isinstance(message, str) and message else "The gateway denied the request."
        ),
        headers=getattr(exc, "headers", None),
    )


@router.post("/v1/responses")
async def create_response(
    payload: dict[str, Any],
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Response:
    """Responses request -> chat completions -> Responses object."""
    try:
        await require_client_key(request, credentials)
    except HTTPException as exc:
        return _denial(exc)

    try:
        internal = parse_responses_request(payload)
    except ProtocolError as exc:
        return JSONResponse(status_code=exc.status_code, content=exc.to_body())

    projected = to_chat_completions_body(internal)
    marker_stats = projection_stats(internal, projected)
    try:
        chat_payload = ChatCompletionRequest.model_validate(projected)
    except ValidationError:
        # The projection cannot fail validation for a request that parsed, so this
        # is a defect, not a client error. Say so without echoing the body.
        return JSONResponse(status_code=400, content=_error_body(
            "the translated request could not be validated"
        ))

    # FS-007: mark the protocol on the shared request so resolution can consult
    # this protocol's aliases. Set after authentication and parsing, so a
    # refused request never reaches resolution at all.
    request.state.sabiroute_protocol = "responses"
    chat_response = await chat_completions(chat_payload, request)
    headers = _routing_headers(chat_response)
    headers.update(_cache_marker_headers(marker_stats))

    if isinstance(chat_response, StreamingResponse):
        headers["Cache-Control"] = "no-cache"
        headers["X-Accel-Buffering"] = "no"
        return StreamingResponse(
            to_responses_stream(
                chat_response.body_iterator, requested_model=internal.model
            ),
            status_code=200,
            media_type="text/event-stream",
            headers=headers,
        )

    if not isinstance(chat_response, JSONResponse):
        return JSONResponse(
            status_code=500,
            content=_error_body("the gateway returned an unsupported response shape"),
            headers=headers,
        )

    body = json.loads(bytes(chat_response.body))
    if chat_response.status_code != 200:
        return JSONResponse(
            status_code=chat_response.status_code,
            content=to_responses_error(chat_response.status_code, body),
            headers=headers,
        )

    try:
        projected_response = to_responses_response(body, requested_model=internal.model)
    except ValueError:
        # A provider tool call missing the name or id a client needs to link it
        # to its result. Answering 200 would hide an unusable call.
        return JSONResponse(
            status_code=502,
            content=_error_body("The provider returned a tool call this endpoint could not read."),
            headers=headers,
        )

    return JSONResponse(status_code=200, content=projected_response, headers=headers)
