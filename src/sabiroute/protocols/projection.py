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
from typing import Any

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
