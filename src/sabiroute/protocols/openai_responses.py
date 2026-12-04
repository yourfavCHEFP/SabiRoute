"""Parse and project the OpenAI Responses protocol (``POST /v1/responses``).

Two directions:

* ``parse_responses_request`` turns a Responses body into the protocol-neutral
  :class:`InternalRequest` the rest of the gateway already reads -- messages,
  ``function_call`` / ``function_call_output`` items, system instructions,
  sampling parameters, function tools and ``tool_choice``.
* ``to_responses_response`` turns a chat-completions success body back into the
  Responses shape, including ``function_call`` output items.

Content this layer cannot represent -- images, built-in tool types, unknown item
or role types -- is refused with a Responses-shaped 400 rather than served as if
it were text. Dropping it and answering 200 would change what the model was
asked to do: the failure FS-001 names as "never silently dropped".

``instructions`` becomes the internal ``system`` field, and a leading ``system``
or ``developer`` message folds into it, because that is the one representation
that survives both a protocol with a top-level system prompt and one that carries
it as a leading message.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from typing import Any
from uuid import uuid4

from .errors import ProtocolError
from .internal import (
    InternalMessage,
    InternalRequest,
    TextBlock,
    ToolChoice,
    ToolDefinition,
    ToolResultBlock,
    ToolUseBlock,
)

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


def _arguments_of(raw: object) -> Mapping[str, Any]:
    """Parse a ``function_call`` item's ``arguments`` string into a mapping.

    Responses sends arguments as a JSON *string*, exactly as chat-completions
    does. Anything that is not a JSON object is refused rather than forwarded as
    an empty mapping: a malformed call would otherwise reach the provider as a
    call with no arguments, which is a different call.
    """
    if isinstance(raw, Mapping):
        return raw
    if not isinstance(raw, str):
        raise _refuse("a 'function_call' item's 'arguments' must be a JSON string")
    try:
        decoded = json.loads(raw)
    except ValueError:
        raise _refuse("a 'function_call' item's 'arguments' must be valid JSON") from None
    if not isinstance(decoded, Mapping):
        raise _refuse("a 'function_call' item's 'arguments' must be a JSON object")
    return decoded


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

        if item_type == "function_call":
            # An assistant turn that asked for a tool. ``call_id`` is what the
            # following ``function_call_output`` links back to, so it becomes the
            # block id rather than a freshly minted one.
            call_id = item.get("call_id")
            name = item.get("name")
            if not isinstance(call_id, str) or not call_id:
                raise _refuse("a 'function_call' item must carry a 'call_id'")
            if not isinstance(name, str) or not name:
                raise _refuse("a 'function_call' item must carry a 'name'")
            messages.append(
                InternalMessage(
                    role="assistant",
                    blocks=(
                        ToolUseBlock(
                            id=call_id, name=name, input=_arguments_of(item.get("arguments"))
                        ),
                    ),
                )
            )
            continue

        if item_type == "function_call_output":
            call_id = item.get("call_id")
            if not isinstance(call_id, str) or not call_id:
                raise _refuse("a 'function_call_output' item must carry a 'call_id'")
            output = item.get("output")
            text = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)
            messages.append(
                InternalMessage(
                    role="user",
                    blocks=(ToolResultBlock(tool_use_id=call_id, text=text),),
                )
            )
            continue

        if item_type != "message":
            # Built-in tools (``web_search_call`` and friends) are item types
            # this gateway does not execute; refusing by name keeps them visible.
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


def _tools_of(raw: object) -> tuple[ToolDefinition, ...]:
    """Project Responses ``tools`` onto the internal tool definitions.

    Responses declares a function flat (``{"type": "function", "name": ...}``),
    where chat-completions nests it under ``function``; both mean the same tool.
    A tool type this gateway cannot execute (``web_search``, ``file_search``,
    ``code_interpreter``) is refused by name rather than dropped.
    """
    if raw is None:
        return ()
    if not isinstance(raw, Sequence) or isinstance(raw, (bytes, bytearray)):
        raise _refuse("'tools' must be a list")

    definitions: list[ToolDefinition] = []
    for tool in raw:
        if not isinstance(tool, Mapping):
            raise _refuse("each tool must be an object")
        kind = tool.get("type")
        if kind != "function":
            raise _refuse(f"tool type {kind!r} is not supported yet")
        name = tool.get("name")
        if not isinstance(name, str) or not name:
            raise _refuse("a function tool must carry a non-empty 'name'")
        parameters = tool.get("parameters")
        if parameters is not None and not isinstance(parameters, Mapping):
            raise _refuse(f"tool {name!r} must carry a 'parameters' object")
        description = tool.get("description")
        if description is not None and not isinstance(description, str):
            raise _refuse(f"tool {name!r} must carry a string 'description'")
        definitions.append(
            ToolDefinition(
                name=name,
                input_schema=parameters or {"type": "object", "properties": {}},
                description=description,
            )
        )
    return tuple(definitions)


#: Responses ``tool_choice`` strings -> the internal vocabulary. ``required``
#: is what Responses calls "must call some tool"; the internal name is ``any``.
_TOOL_CHOICE_MODES = {"auto": "auto", "none": "none", "required": "any"}


def _tool_choice_of(raw: object, tools: tuple[ToolDefinition, ...]) -> ToolChoice:
    if raw is None:
        return ToolChoice()
    if isinstance(raw, str):
        mode = _TOOL_CHOICE_MODES.get(raw)
        if mode is None:
            raise _refuse(f"tool_choice {raw!r} is not supported yet")
        return ToolChoice(mode=mode)  # type: ignore[arg-type]
    if isinstance(raw, Mapping):
        if raw.get("type") != "function":
            raise _refuse(
                f"tool_choice of type {raw.get('type')!r} is not supported yet"
            )
        name = raw.get("name")
        if not isinstance(name, str) or not name:
            raise _refuse("a function tool_choice must carry a non-empty 'name'")
        if tools and name not in {tool.name for tool in tools}:
            raise _refuse(f"tool_choice names {name!r}, which is not in 'tools'")
        return ToolChoice(mode="tool", name=name)
    raise _refuse("'tool_choice' must be a string or an object")


def parse_responses_request(payload: Mapping[str, Any]) -> InternalRequest:
    """Validate a Responses body and project it onto the internal request."""
    model = payload.get("model")
    if not isinstance(model, str) or not model:
        raise _refuse("'model' is required and must be a non-empty string")

    stream = payload.get("stream")
    if stream is not None and not isinstance(stream, bool):
        raise _refuse("'stream' must be a boolean")

    tools = _tools_of(payload.get("tools"))
    tool_choice = _tool_choice_of(payload.get("tool_choice"), tools)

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
        stream=bool(stream),
        tools=tools,
        tool_choice=tool_choice,
    )


def _response_id(upstream_id: object) -> str:
    if isinstance(upstream_id, str) and upstream_id:
        return f"resp_{upstream_id}"
    return f"resp_{uuid4().hex}"


def _function_call_items(raw: object) -> list[dict[str, Any]]:
    """Project provider ``tool_calls`` onto Responses ``function_call`` items.

    The provider's ``arguments`` string is carried through unchanged rather than
    re-serialised: re-encoding would reorder keys and change the bytes the model
    produced. A call missing its name or id raises, because emitting an item a
    client cannot link back to its result would be worse than a 502.
    """
    if not isinstance(raw, list):
        return []
    items: list[dict[str, Any]] = []
    for call in raw:
        if not isinstance(call, Mapping):
            raise ValueError("provider returned an unreadable tool call")
        function = call.get("function")
        function = function if isinstance(function, Mapping) else {}
        name = function.get("name")
        call_id = call.get("id")
        if not isinstance(name, str) or not name:
            raise ValueError("provider returned a tool call with no name")
        if not isinstance(call_id, str) or not call_id:
            raise ValueError("provider returned a tool call with no id")
        arguments = function.get("arguments")
        items.append(
            {
                "type": "function_call",
                "id": f"fc_{call_id}",
                "call_id": call_id,
                "name": name,
                "arguments": arguments if isinstance(arguments, str) else "{}",
                "status": "completed",
            }
        )
    return items


def to_responses_response(
    body: Mapping[str, Any], *, requested_model: str
) -> dict[str, Any]:
    """Project a chat-completions success body into a Responses object.

    ``requested_model`` is echoed because that is the model the client asked for;
    the provider's own ``model`` names an upstream deployment, a routing fact the
    client did not ask about.

    A tool call becomes a ``function_call`` output item beside the message item,
    with the provider's ``arguments`` string carried through byte-for-byte: the
    client assembles exactly the JSON the provider produced, as it does on the
    chat-completions and Messages routes.
    """
    choices = body.get("choices")
    first = choices[0] if isinstance(choices, list) and choices else None
    choice: Mapping[str, Any] = first if isinstance(first, Mapping) else {}
    message = choice.get("message")
    message = message if isinstance(message, Mapping) else {}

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

    output: list[dict[str, Any]] = []
    if text:
        output.append(
            {
                "type": "message",
                "id": f"msg_{response_id[len('resp_') :]}",
                "status": status,
                "role": "assistant",
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            }
        )
    output.extend(_function_call_items(message.get("tool_calls")))

    return {
        "id": response_id,
        "object": "response",
        "created_at": int(time.time()),
        "status": status,
        "error": None,
        "incomplete_details": {"reason": "max_output_tokens"} if truncated else None,
        "instructions": None,
        "model": requested_model,
        "output": output,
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
