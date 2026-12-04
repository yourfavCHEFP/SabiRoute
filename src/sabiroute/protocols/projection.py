"""The internal request -> an OpenAI chat-completions body.

Sabiroute already speaks OpenAI chat completions to the LiteLLM proxy
(``providers/litellm_client.py:81-96``). Projecting here rather than teaching the
transport a second shape keeps one egress path, which is the whole point of FS-001
goal 4 — the new routes re-enter the existing pipeline instead of becoming a
parallel one.

This is also the stage where a bug is *silent*: a dropped cache marker or a
reordered parallel tool call still produces HTTP 200 with plausible text. Tests
compare whole projected bodies for that reason, not individual fields.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any
from uuid import uuid4

from .internal import (
    ContentBlock,
    InternalMessage,
    InternalRequest,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
)

#: ``any`` means "must use some tool". Chat completions spells that ``required``.
_TOOL_CHOICE_MODES = {
    "auto": "auto",
    "any": "required",
    "none": "none",
}


def to_chat_completions_body(request: InternalRequest) -> dict[str, Any]:
    """Build the JSON body for the LiteLLM gateway.

    Only parameters the client actually set are emitted. Omitting an unset value
    lets the provider apply its own default; sending an invented one would change
    behaviour the client never asked for.
    """
    messages: list[dict[str, Any]] = []

    system_text = "\n\n".join(block.text for block in request.system)
    if system_text:
        messages.append({"role": "system", "content": system_text})

    for message in request.messages:
        messages.extend(_project_message(message))

    body: dict[str, Any] = {
        "model": request.model,
        "messages": messages,
    }

    if request.max_tokens is not None:
        body["max_tokens"] = request.max_tokens
    if request.temperature is not None:
        body["temperature"] = request.temperature
    if request.top_p is not None:
        body["top_p"] = request.top_p
    if request.stop:
        body["stop"] = list(request.stop)
    if request.stream:
        body["stream"] = True

    if request.tools:
        body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    **({"description": tool.description} if tool.description else {}),
                    "parameters": dict(tool.input_schema),
                },
            }
            for tool in request.tools
        ]
        body["tool_choice"] = _project_tool_choice(request)

    return body


def _project_tool_choice(request: InternalRequest) -> Any:
    choice = request.tool_choice
    if choice.mode == "tool":
        return {"type": "function", "function": {"name": choice.name}}
    return _TOOL_CHOICE_MODES[choice.mode]


def _project_message(message: InternalMessage) -> list[dict[str, Any]]:
    """One internal message may become several chat messages.

    An Anthropic ``user`` turn carrying ``tool_result`` blocks has no single chat
    equivalent: chat completions wants one ``role: "tool"`` message per result. The
    results are emitted first, then any remaining text as a ``user`` message, so a
    turn that mixes both keeps its meaning and its order.
    """
    if message.role == "assistant":
        return [_project_assistant(message)]

    results = [block for block in message.blocks if isinstance(block, ToolResultBlock)]
    texts = _text_of(message)

    projected: list[dict[str, Any]] = [
        {
            "role": "tool",
            "tool_call_id": result.tool_use_id,
            "content": result.text,
            **({"is_error": True} if result.is_error else {}),
        }
        for result in results
    ]
    if texts or not results:
        projected.append({"role": "user", "content": texts})
    return projected


def _text_of(message: InternalMessage) -> str:
    return "\n\n".join(
        block.text for block in message.blocks if isinstance(block, TextBlock)
    )


def _project_assistant(message: InternalMessage) -> dict[str, Any]:
    text = _text_of(message)
    calls = [block for block in message.blocks if isinstance(block, ToolUseBlock)]

    projected: dict[str, Any] = {"role": "assistant", "content": text}
    if calls:
        projected["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(dict(call.input), ensure_ascii=False),
                },
            }
            for call in calls
        ]
    return projected


def cache_markers(request: InternalRequest) -> list[ContentBlock]:
    """Blocks that carried a cache marker, in request order.

    Used by the conformance tests to prove translation did not strip
    ``cache_control``. A future cache-passthrough stage (FS-001 M5a) consumes the
    same helper rather than re-walking the tree.
    """
    marked: list[ContentBlock] = [block for block in request.system if block.cache_control]
    for message in request.messages:
        marked.extend(block for block in message.blocks if block.cache_control)
    return marked


# --- the response direction -------------------------------------------------

#: Chat completions ``finish_reason`` -> Messages ``stop_reason``. Anthropic has a
#: narrower vocabulary, so an unknown value becomes ``end_turn`` rather than
#: leaking a provider-specific token through a public protocol.
_STOP_REASONS = {
    "stop": "end_turn",
    "length": "max_tokens",
    "tool_calls": "tool_use",
    "function_call": "tool_use",
    "content_filter": "end_turn",
}

#: HTTP status -> Anthropic error type. Anything unmapped falls back by class.
_ERROR_TYPES = {
    400: "invalid_request_error",
    401: "authentication_error",
    403: "permission_error",
    404: "not_found_error",
    413: "request_too_large",
    429: "rate_limit_error",
}


def to_messages_response(
    body: Mapping[str, Any], *, requested_model: str
) -> dict[str, Any]:
    """Project a chat-completions success body into a Messages response.

    ``requested_model`` is echoed because that is the model the client asked for;
    the provider's own ``model`` field names an upstream deployment, which is a
    routing fact the client did not ask about.
    """
    choices = body.get("choices")
    first = choices[0] if isinstance(choices, list) and choices else None
    choice: Mapping[str, Any] = first if isinstance(first, Mapping) else {}
    message = choice.get("message")
    raw_content = message.get("content") if isinstance(message, Mapping) else None
    text = raw_content if isinstance(raw_content, str) else ""

    blocks: list[dict[str, Any]] = []
    if text:
        blocks.append({"type": "text", "text": text})
    tool_calls = message.get("tool_calls") if isinstance(message, Mapping) else None
    if isinstance(tool_calls, list):
        blocks.extend(_project_tool_call(call) for call in tool_calls)

    upstream_id = body.get("id")
    message_id = (
        f"msg_{upstream_id}"
        if isinstance(upstream_id, str) and upstream_id
        else f"msg_{uuid4().hex}"
    )

    usage = body.get("usage")
    usage = usage if isinstance(usage, Mapping) else {}
    prompt_tokens = usage.get("prompt_tokens")
    completion_tokens = usage.get("completion_tokens")

    finish_reason = choice.get("finish_reason")
    stop_reason = (
        _STOP_REASONS.get(finish_reason, "end_turn")
        if isinstance(finish_reason, str)
        else "end_turn"
    )

    return {
        "id": message_id,
        "type": "message",
        "role": "assistant",
        "model": requested_model,
        "content": blocks,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {
            "input_tokens": prompt_tokens if isinstance(prompt_tokens, int) else 0,
            "output_tokens": completion_tokens if isinstance(completion_tokens, int) else 0,
        },
    }


def _project_tool_call(call: object) -> dict[str, Any]:
    """One chat-completions ``tool_calls`` entry as an Anthropic ``tool_use``.

    Raises ``ValueError`` for a call the Messages shape cannot represent
    faithfully. The handler turns that into a 502: malformed tool arguments are
    a provider defect, and inventing ``{}`` would hand the client a call it can
    execute against the wrong input.
    """
    if not isinstance(call, Mapping):
        raise ValueError("tool call is not an object")
    function = call.get("function")
    if not isinstance(function, Mapping):
        raise ValueError("tool call has no function object")
    name = function.get("name")
    if not isinstance(name, str) or not name:
        raise ValueError("tool call has no function name")
    call_id = call.get("id")
    if not isinstance(call_id, str) or not call_id:
        raise ValueError("tool call has no id")

    raw_arguments = function.get("arguments")
    if raw_arguments is None or raw_arguments == "":
        arguments: Any = {}
    elif isinstance(raw_arguments, Mapping):
        arguments = dict(raw_arguments)
    elif isinstance(raw_arguments, str):
        try:
            arguments = json.loads(raw_arguments)
        except ValueError as exc:
            raise ValueError("tool call arguments are not valid JSON") from exc
    else:
        raise ValueError("tool call arguments are neither a string nor an object")
    if not isinstance(arguments, Mapping):
        raise ValueError("tool call arguments are not a JSON object")

    return {
        "type": "tool_use",
        "id": call_id,
        "name": name,
        "input": dict(arguments),
    }


def to_messages_error(status_code: int, body: Mapping[str, Any]) -> dict[str, Any]:
    """Project a gateway error body into the Anthropic error envelope.

    Only the gateway's own ``message`` is carried. The gateway writes those
    strings deliberately and they never echo request content (``errors.py``).
    """
    error = body.get("error")
    raw_message = error.get("message") if isinstance(error, Mapping) else None
    message = (
        raw_message
        if isinstance(raw_message, str) and raw_message
        else "The gateway could not complete the request."
    )
    error_type = _ERROR_TYPES.get(status_code)
    if error_type is None:
        error_type = "api_error" if status_code >= 500 else "invalid_request_error"
    return {"type": "error", "error": {"type": error_type, "message": message}}
