"""Anthropic Messages -> the internal request (FS-001 M1 edge adapter).

This is the "edge adapter" FS-001 describes, and the discovery report's §A finding
is what shapes it: there was nothing to adapt *to*, so the target is
``protocols/internal.py``.

Two behaviours here are deliberate and worth not "simplifying" later:

* **Unknown content block types are refused, not skipped.** Anthropic will keep
  adding block types. A client that sends one must get a 400 it can read, because
  the alternative — quietly dropping a block — changes what the model was asked to
  do while returning 200. FS-001 non-goals say this in as many words: "Unsupported
  content must be rejected with a protocol-native 400, never silently dropped."
* **``thinking`` and ``top_k`` are refused for the same reason.** They have no
  faithful projection onto the chat-completions path. Accepting them and dropping
  the behaviour would silently change the request's semantics.

Top-level fields this adapter does not recognise are ignored rather than rejected.
That is the one knowingly asymmetric rule: refusing every unrecognised field would
make each additive protocol change a breaking one, and the forwarded body is
re-validated downstream by ``completions.py``'s provider-field guard, which is the
control that actually matters for safety.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .errors import ProtocolError
from .internal import (
    CacheControl,
    ContentBlock,
    InternalMessage,
    InternalRequest,
    TextBlock,
    ToolChoice,
    ToolDefinition,
    ToolResultBlock,
    ToolUseBlock,
)

_MESSAGE_ROLES = frozenset({"user", "assistant"})

#: Fields refused because no faithful projection exists.
_REFUSED_FIELDS: Mapping[str, str] = {
    "thinking": "extended thinking is not supported on this route",
    "top_k": "top_k has no equivalent on the routing path",
}


def parse_messages_request(body: Mapping[str, Any]) -> InternalRequest:
    """Translate an Anthropic Messages body into the internal request.

    Raises ``ProtocolError`` for anything that cannot be represented faithfully.
    """
    for field_name, reason in _REFUSED_FIELDS.items():
        if body.get(field_name) is not None:
            raise ProtocolError(reason)

    model = _as_str(body.get("model"), "model")

    raw_messages = body.get("messages")
    if not isinstance(raw_messages, list) or not raw_messages:
        raise ProtocolError("messages must be a non-empty array")

    messages = tuple(
        _parse_message(raw, index) for index, raw in enumerate(raw_messages)
    )

    # Anthropic requires max_tokens. Keeping it required preserves that contract
    # rather than quietly inventing a default the client did not ask for.
    raw_max_tokens = body.get("max_tokens")
    if not isinstance(raw_max_tokens, int) or isinstance(raw_max_tokens, bool):
        raise ProtocolError("max_tokens is required and must be an integer")
    if raw_max_tokens < 1:
        raise ProtocolError("max_tokens must be at least 1")

    stream = body.get("stream")
    if stream is not None and not isinstance(stream, bool):
        raise ProtocolError("stream must be a boolean")

    return InternalRequest(
        model=model,
        messages=messages,
        system=_parse_system(body.get("system")),
        max_tokens=raw_max_tokens,
        temperature=_optional_float(body.get("temperature"), "temperature"),
        top_p=_optional_float(body.get("top_p"), "top_p"),
        stop=_parse_stop_sequences(body.get("stop_sequences")),
        stream=bool(stream),
        tools=_parse_tools(body.get("tools")),
        tool_choice=_parse_tool_choice(body.get("tool_choice")),
        metadata=_parse_metadata(body.get("metadata")),
    )


def _parse_message(raw: object, index: int) -> InternalMessage:
    where = f"messages[{index}]"
    message = _as_mapping(raw, where)

    role = message.get("role")
    if role not in _MESSAGE_ROLES:
        raise ProtocolError(
            f"{where}.role must be one of {sorted(_MESSAGE_ROLES)}; "
            "a system prompt belongs in the top-level system field"
        )

    content = message.get("content")
    if isinstance(content, str):
        blocks: tuple[ContentBlock, ...] = (TextBlock(text=content),)
    elif isinstance(content, list):
        if not content:
            raise ProtocolError(f"{where}.content must not be empty")
        blocks = tuple(
            _parse_block(part, f"{where}.content[{position}]")
            for position, part in enumerate(content)
        )
    else:
        raise ProtocolError(f"{where}.content must be a string or an array")

    return InternalMessage(role=role, blocks=blocks)


def _parse_block(raw: object, where: str) -> ContentBlock:
    block = _as_mapping(raw, where)
    block_type = block.get("type")

    if block_type == "text":
        return TextBlock(
            text=_as_str(block.get("text"), f"{where}.text"),
            cache_control=_cache(block),
        )

    if block_type == "tool_use":
        raw_input = block.get("input")
        if raw_input is None:
            raw_input = {}
        if not isinstance(raw_input, Mapping):
            raise ProtocolError(f"{where}.input must be an object")
        return ToolUseBlock(
            id=_as_str(block.get("id"), f"{where}.id"),
            name=_as_str(block.get("name"), f"{where}.name"),
            input=raw_input,
            cache_control=_cache(block),
        )

    if block_type == "tool_result":
        is_error = block.get("is_error")
        return ToolResultBlock(
            tool_use_id=_as_str(block.get("tool_use_id"), f"{where}.tool_use_id"),
            text=_tool_result_text(block.get("content"), where),
            is_error=bool(is_error),
            cache_control=_cache(block),
        )

    raise ProtocolError(f"{where}.type {block_type!r} is not supported")


def _tool_result_text(raw: object, where: str) -> str:
    """Flatten a tool result's content to text.

    Anthropic allows a string or an array of blocks. Tool results carrying images
    are refused for the same reason top-level image blocks are: M1 cannot serve
    them, and flattening would discard them.
    """
    if raw is None:
        return ""
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        parts: list[str] = []
        for position, part in enumerate(raw):
            block = _as_mapping(part, f"{where}.content[{position}]")
            if block.get("type") != "text":
                raise ProtocolError(
                    f"{where}.content[{position}].type {block.get('type')!r} is not supported "
                    "in a tool result; only text is served on this route"
                )
            parts.append(_as_str(block.get("text"), f"{where}.content[{position}].text"))
        return "\n\n".join(parts)
    raise ProtocolError(f"{where}.content must be a string or an array")


def _parse_system(raw: object) -> tuple[TextBlock, ...]:
    """The top-level system prompt, as text blocks.

    Kept as blocks rather than a string so a cache marker on the system prompt
    survives — that is the single most valuable cache marker a coding agent sends.
    """
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (TextBlock(text=raw),)
    if isinstance(raw, list):
        blocks: list[TextBlock] = []
        for position, part in enumerate(raw):
            where = f"system[{position}]"
            block = _as_mapping(part, where)
            if block.get("type") != "text":
                raise ProtocolError(
                    f"{where}.type {block.get('type')!r} is not supported; "
                    "only text blocks may appear in a system prompt"
                )
            blocks.append(
                TextBlock(
                    text=_as_str(block.get("text"), f"{where}.text"),
                    cache_control=_cache(block),
                )
            )
        return tuple(blocks)
    raise ProtocolError("system must be a string or an array")


def _parse_tools(raw: object) -> tuple[ToolDefinition, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        raise ProtocolError("tools must be an array")
    tools: list[ToolDefinition] = []
    for position, part in enumerate(raw):
        where = f"tools[{position}]"
        tool = _as_mapping(part, where)
        schema = tool.get("input_schema")
        if not isinstance(schema, Mapping):
            raise ProtocolError(f"{where}.input_schema must be an object")
        description = tool.get("description")
        if description is not None and not isinstance(description, str):
            raise ProtocolError(f"{where}.description must be a string")
        tools.append(
            ToolDefinition(
                name=_as_str(tool.get("name"), f"{where}.name"),
                input_schema=schema,
                description=description,
            )
        )
    return tuple(tools)


def _parse_tool_choice(raw: object) -> ToolChoice:
    if raw is None:
        return ToolChoice()
    choice = _as_mapping(raw, "tool_choice")
    choice_type = choice.get("type")

    if choice_type == "tool":
        return ToolChoice(mode="tool", name=_as_str(choice.get("name"), "tool_choice.name"))
    if choice_type == "auto":
        return ToolChoice(mode="auto")
    if choice_type == "any":
        return ToolChoice(mode="any")
    if choice_type == "none":
        return ToolChoice(mode="none")
    raise ProtocolError(f"tool_choice.type {choice_type!r} is not supported")


def _parse_stop_sequences(raw: object) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise ProtocolError("stop_sequences must be an array of strings")
    return tuple(raw)


def _parse_metadata(raw: object) -> Mapping[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ProtocolError("metadata must be an object")
    return raw


def _cache(block: Mapping[str, Any]) -> CacheControl | None:
    raw = block.get("cache_control")
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise ProtocolError("cache_control must be an object")
    cache_type = raw.get("type")
    if not isinstance(cache_type, str):
        raise ProtocolError("cache_control.type must be a string")
    return CacheControl(type=cache_type)


def _as_mapping(value: object, where: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ProtocolError(f"{where} must be an object")
    return value


def _as_str(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise ProtocolError(f"{where} must be a string")
    return value


def _optional_float(value: object, where: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProtocolError(f"{where} must be a number")
    return float(value)
