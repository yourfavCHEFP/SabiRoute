"""Parse and project the OpenAI Responses protocol (``POST /v1/responses``).

Two directions, both text-only for now:

* ``parse_responses_request`` turns a Responses body into the protocol-neutral
  :class:`InternalRequest` the rest of the gateway already reads.
* ``to_responses_response`` turns a chat-completions success body back into the
  Responses shape.

Text only is a deliberate, stated boundary. Streaming and function tools are the
next two steps of M3; until then a request that needs them is refused with a
Responses-shaped 400 rather than served as if it were text. Dropping a tool or a
stream flag and answering 200 would change what the model was asked to do --
the failure FS-001 names as "never silently dropped".

``instructions`` becomes the internal ``system`` field, and a leading ``system``
or ``developer`` message folds into it, because that is the one representation
that survives both a protocol with a top-level system prompt and one that carries
it as a leading message.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from typing import Any
from uuid import uuid4

from .errors import ProtocolError
from .internal import InternalMessage, InternalRequest, TextBlock

#: Content part types that carry text. Responses names user text ``input_text``
#: and assistant text ``output_text``; both are plain text to this layer.
_TEXT_PART_TYPES = frozenset({"input_text", "output_text", "text", "summary_text"})

_SYSTEM_ROLES = frozenset({"system", "developer"})


class ResponsesProtocolError(ProtocolError):
    """A refusal the Responses client must see, in the OpenAI error envelope."""

    def to_body(self) -> dict[str, Any]:
        return {
            "error": {
                "message": self.message,
                "type": self.error_type,
                "param": None,
                "code": None,
            }
        }


def _refuse(message: str) -> ResponsesProtocolError:
    return ResponsesProtocolError(message)


def _text_of_content(content: object) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, Sequence) or isinstance(content, (bytes, bytearray)):
        raise _refuse("content must be a string or a list of content parts")

    parts: list[str] = []
    for part in content:
        if not isinstance(part, Mapping):
            raise _refuse("each content part must be an object")
        kind = part.get("type")
        if kind not in _TEXT_PART_TYPES:
            # An explicit refusal, not a drop: ``input_image`` and friends would
            # otherwise vanish and the provider would be asked a different
            # question than the client asked.
            raise _refuse(f"content part type {kind!r} is not supported yet")
        text = part.get("text")
        if not isinstance(text, str):
            raise _refuse(f"content part {kind!r} must carry a string 'text'")
        parts.append(text)
    # Responses sends multi-part text in order; a protocol-neutral message joins
    # with a blank line, matching how every other adapter here concatenates.
    return "\n\n".join(parts)


def _messages_from_input(
    raw: object,
) -> tuple[list[InternalMessage], list[TextBlock]]:
    """Project ``input`` into messages plus the system blocks it contributed."""
    system: list[TextBlock] = []
    messages: list[InternalMessage] = []

    if isinstance(raw, str):
        return [InternalMessage(role="user", blocks=(TextBlock(text=raw),))], system
    if not isinstance(raw, Sequence) or isinstance(raw, (bytes, bytearray)):
        raise _refuse("input must be a string or a list of items")

    for item in raw:
        if not isinstance(item, Mapping):
            raise _refuse("each input item must be an object")
        item_type = item.get("type", "message")
        if item_type != "message":
            # ``function_call`` / ``function_call_output`` / built-in tools all
            # arrive as item types; they are M3's remaining steps, not text.
            raise _refuse(f"input item type {item_type!r} is not supported yet")

        role = item.get("role")
        if not isinstance(role, str):
            raise _refuse("each message item must carry a string 'role'")
        text = _text_of_content(item.get("content"))

        if role in _SYSTEM_ROLES:
            system.append(TextBlock(text=text))
            continue
        if role == "user":
            messages.append(
                InternalMessage(role="user", blocks=(TextBlock(text=text),))
            )
            continue
        if role == "assistant":
            messages.append(
                InternalMessage(role="assistant", blocks=(TextBlock(text=text),))
            )
            continue
        raise _refuse(f"message role {role!r} is not supported yet")

    return messages, system


def parse_responses_request(payload: Mapping[str, Any]) -> InternalRequest:
    """Validate a Responses body and project it onto the internal request."""
    model = payload.get("model")
    if not isinstance(model, str) or not model:
        raise _refuse("'model' is required and must be a non-empty string")

    if payload.get("stream") is not None and payload.get("stream") is not False:
        raise _refuse("streaming is not supported on this endpoint yet")

    tools = payload.get("tools")
    if tools:
        raise _refuse("function tools are not supported on this endpoint yet")

    messages, system = _messages_from_input(payload.get("input"))

    instructions = payload.get("instructions")
    if instructions is not None:
        if not isinstance(instructions, str):
            raise _refuse("'instructions' must be a string")
        system.insert(0, TextBlock(text=instructions))

    max_tokens = payload.get("max_output_tokens")
    if max_tokens is not None and not isinstance(max_tokens, int):
        raise _refuse("'max_output_tokens' must be an integer")

    temperature = payload.get("temperature")
    if temperature is not None and not isinstance(temperature, int | float):
        raise _refuse("'temperature' must be a number")

    top_p = payload.get("top_p")
    if top_p is not None and not isinstance(top_p, int | float):
        raise _refuse("'top_p' must be a number")

    return InternalRequest(
        model=model,
        messages=tuple(messages),
        system=tuple(system),
        max_tokens=max_tokens,
        temperature=float(temperature) if temperature is not None else None,
        top_p=float(top_p) if top_p is not None else None,
        stream=False,
    )


def _response_id(upstream_id: object) -> str:
    if isinstance(upstream_id, str) and upstream_id:
        return f"resp_{upstream_id}"
    return f"resp_{uuid4().hex}"


def to_responses_response(
    body: Mapping[str, Any], *, requested_model: str
) -> dict[str, Any]:
    """Project a chat-completions success body into a Responses object.

    ``requested_model`` is echoed because that is the model the client asked for;
    the provider's own ``model`` names an upstream deployment, a routing fact the
    client did not ask about.

    A provider tool call raises ``ValueError``: this endpoint does not serve tools
    yet, so returning a text response that omits the call would misreport what the
    provider actually answered.
    """
    choices = body.get("choices")
    first = choices[0] if isinstance(choices, list) and choices else None
    choice: Mapping[str, Any] = first if isinstance(first, Mapping) else {}
    message = choice.get("message")
    message = message if isinstance(message, Mapping) else {}

    if message.get("tool_calls"):
        raise ValueError("provider returned a tool call")

    raw_content = message.get("content")
    text = raw_content if isinstance(raw_content, str) else ""

    usage = body.get("usage")
    usage = usage if isinstance(usage, Mapping) else {}
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")
    input_tokens = prompt_tokens if isinstance(prompt_tokens, int) else 0
    output_tokens = completion_tokens if isinstance(completion_tokens, int) else 0

    truncated = choice.get("finish_reason") == "length"
    response_id = _response_id(body.get("id"))
    status = "incomplete" if truncated else "completed"

    return {
        "id": response_id,
        "object": "response",
        "created_at": int(time.time()),
        "status": status,
        "error": None,
        "incomplete_details": {"reason": "max_output_tokens"} if truncated else None,
        "instructions": None,
        "model": requested_model,
        "output": [
            {
                "type": "message",
                "id": f"msg_{response_id[len('resp_') :]}",
                "status": status,
                "role": "assistant",
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            }
        ],
        "output_text": text,
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
        },
    }


def to_responses_error(status_code: int, body: Mapping[str, Any]) -> dict[str, Any]:
    """Project a gateway error body into the OpenAI error envelope."""
    detail = body.get("error")
    message = detail.get("message") if isinstance(detail, Mapping) else None
    if not isinstance(message, str) or not message:
        message = "The gateway could not serve this request."
    return {
        "error": {
            "message": message,
            "type": "server_error" if status_code >= 500 else "invalid_request_error",
            "param": None,
            "code": None,
        }
    }
