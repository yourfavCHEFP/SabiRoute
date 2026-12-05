"""A5 — the protocol translator, and the conformance harness built on it.

One request, three shapes, side by side:

    inbound body  ->  InternalRequest  ->  upstream chat-completions body

This is the debugger for FS-001. When a client says "my tools vanished", the
answer is a diff, not an opinion. It runs the *existing* parsers and the
*existing* projection — it is not a second implementation, so it cannot drift
from what the gateway actually does with the same body.

Deliberately supported protocols are the two FS-001 inbound adapters that
exist: ``anthropic_messages`` and ``openai_responses``. Chat Completions is the
*egress* format, not an inbound one; asking to translate it is answered with a
refusal that names the supported set rather than a fabricated identity
transform.

The scenario set is the measurable half of A5. Eight small, synthetic bodies
covering the shapes FS-001 cares about are run through the same path and scored
pass/fail, which is where the console's "compatibility %" comes from. No
provider is called and no credential is used.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .anthropic_messages import parse_messages_request
from .errors import ProtocolError
from .internal import (
    CacheControl,
    InternalMessage,
    InternalRequest,
    TextBlock,
    ToolDefinition,
    ToolResultBlock,
    ToolUseBlock,
)
from .openai_responses import parse_responses_request
from .projection import projection_stats, to_chat_completions_body

#: Inbound protocols this repository actually implements.
SUPPORTED_PROTOCOLS: dict[str, Any] = {
    "anthropic_messages": parse_messages_request,
    "openai_responses": parse_responses_request,
}


class UnknownProtocol(ValueError):
    """The caller named a protocol that has no inbound adapter."""

    def __init__(self, protocol: str) -> None:
        self.protocol = protocol
        super().__init__(
            f"Unsupported protocol {protocol!r}; supported: "
            + ", ".join(sorted(SUPPORTED_PROTOCOLS))
        )


def _cache_dict(marker: CacheControl | None) -> dict[str, str] | None:
    return {"type": marker.type} if marker is not None else None


def _block_dict(block: TextBlock | ToolUseBlock | ToolResultBlock) -> dict[str, Any]:
    if isinstance(block, TextBlock):
        return {
            "type": "text",
            "text": block.text,
            "cache_control": _cache_dict(block.cache_control),
        }
    if isinstance(block, ToolUseBlock):
        return {
            "type": "tool_use",
            "id": block.id,
            "name": block.name,
            "input": dict(block.input),
            "cache_control": _cache_dict(block.cache_control),
        }
    return {
        "type": "tool_result",
        "tool_use_id": block.tool_use_id,
        "text": block.text,
        "is_error": block.is_error,
        "cache_control": _cache_dict(block.cache_control),
    }


def _message_dict(message: InternalMessage) -> dict[str, Any]:
    return {"role": message.role, "blocks": [_block_dict(b) for b in message.blocks]}


def _tool_dict(tool: ToolDefinition) -> dict[str, Any]:
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": dict(tool.input_schema),
    }


def internal_to_dict(request: InternalRequest) -> dict[str, Any]:
    """A JSON view of the internal request. Lossless for everything modelled."""
    return {
        "model": request.model,
        "system": [_block_dict(block) for block in request.system],
        "messages": [_message_dict(message) for message in request.messages],
        "max_tokens": request.max_tokens,
        "temperature": request.temperature,
        "top_p": request.top_p,
        "stop": list(request.stop),
        "stream": request.stream,
        "tools": [_tool_dict(tool) for tool in request.tools],
        "tool_choice": {"mode": request.tool_choice.mode, "name": request.tool_choice.name},
        "metadata": dict(request.metadata),
    }


def required_capabilities(request: InternalRequest) -> list[str]:
    """Which deployment capabilities this request depends on.

    Derived from the parsed request, not from the client's claims, and only
    the capabilities that actually change which deployment can serve it.
    """
    capabilities = ["chat"]
    if request.stream:
        capabilities.append("streaming")
    uses_tools = bool(request.tools) or any(
        isinstance(block, (ToolUseBlock, ToolResultBlock))
        for message in request.messages
        for block in message.blocks
    )
    if uses_tools:
        capabilities.append("tool_use")
    return capabilities


def translate(protocol: str, body: Mapping[str, Any]) -> dict[str, Any]:
    """Parse one inbound body into every downstream shape, without executing it."""
    parser = SUPPORTED_PROTOCOLS.get(protocol)
    if parser is None:
        raise UnknownProtocol(protocol)

    internal = parser(body)
    upstream = to_chat_completions_body(internal)
    markers = projection_stats(internal, upstream)
    return {
        "protocol": protocol,
        "internal": internal_to_dict(internal),
        "upstream": upstream,
        "required_capabilities": required_capabilities(internal),
        "cache_markers": markers["cache_markers_sent"],
        "cache_markers_forwarded": markers["cache_markers_forwarded"],
        "cache_markers_dropped": markers["cache_markers_dropped"],
    }


#: Eight synthetic shapes, one per compatibility class FS-001 names.
#: Deliberately tiny: a harness that needs a real prompt is a demo, not a test.
SCENARIOS: tuple[dict[str, Any], ...] = (
    {
        "name": "anthropic.plain_text",
        "protocol": "anthropic_messages",
        "body": {
            "model": "claude-sonnet-5-5",
            "max_tokens": 64,
            "messages": [{"role": "user", "content": "hello"}],
        },
    },
    {
        "name": "anthropic.system_prompt",
        "protocol": "anthropic_messages",
        "body": {
            "model": "claude-sonnet-5-5",
            "max_tokens": 64,
            "system": "be brief",
            "messages": [{"role": "user", "content": "hello"}],
        },
    },
    {
        "name": "anthropic.cache_marker",
        "protocol": "anthropic_messages",
        "body": {
            "model": "claude-sonnet-5-5",
            "max_tokens": 64,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "cached prefix",
                            "cache_control": {"type": "ephemeral"},
                        }
                    ],
                }
            ],
        },
    },
    {
        "name": "anthropic.tool_definition",
        "protocol": "anthropic_messages",
        "body": {
            "model": "claude-sonnet-5-5",
            "max_tokens": 64,
            "messages": [{"role": "user", "content": "weather?"}],
            "tools": [
                {
                    "name": "get_weather",
                    "description": "Look up weather",
                    "input_schema": {"type": "object", "properties": {}},
                }
            ],
        },
    },
    {
        "name": "anthropic.tool_roundtrip",
        "protocol": "anthropic_messages",
        "body": {
            "model": "claude-sonnet-5-5",
            "max_tokens": 64,
            "messages": [
                {"role": "user", "content": "weather?"},
                {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "tool_use",
                            "id": "tu_1",
                            "name": "get_weather",
                            "input": {"city": "Lagos"},
                        }
                    ],
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "tu_1",
                            "content": "sunny",
                        }
                    ],
                },
            ],
            "tools": [
                {
                    "name": "get_weather",
                    "input_schema": {"type": "object", "properties": {}},
                }
            ],
        },
    },
    {
        "name": "anthropic.tool_choice",
        "protocol": "anthropic_messages",
        "body": {
            "model": "claude-sonnet-5-5",
            "max_tokens": 64,
            "messages": [{"role": "user", "content": "use the tool"}],
            "tools": [
                {"name": "get_weather", "input_schema": {"type": "object", "properties": {}}}
            ],
            "tool_choice": {"type": "tool", "name": "get_weather"},
        },
    },
    {
        "name": "anthropic.streaming",
        "protocol": "anthropic_messages",
        "body": {
            "model": "claude-sonnet-5-5",
            "max_tokens": 64,
            "stream": True,
            "messages": [{"role": "user", "content": "stream me"}],
        },
    },
    {
        "name": "openai_responses.text",
        "protocol": "openai_responses",
        "body": {
            "model": "gpt-5",
            "input": "hello",
            "max_output_tokens": 64,
        },
    },
)


def run_scenarios() -> dict[str, Any]:
    """Run the fixed scenario set and score it. The console's compatibility %.

    A scenario passes when it parses, projects to a chat-completions body, and
    the projection keeps the model name and at least one message. Anything that
    raises or loses a message is a failure, reported with the protocol's own
    error message — never with request content.
    """
    results: list[dict[str, Any]] = []
    passed = 0
    for scenario in SCENARIOS:
        try:
            result = translate(scenario["protocol"], scenario["body"])
        except (ProtocolError, UnknownProtocol) as exc:
            reason = exc.message if isinstance(exc, ProtocolError) else str(exc)
            results.append(
                {
                    "name": scenario["name"],
                    "protocol": scenario["protocol"],
                    "passed": False,
                    "reason": reason,
                }
            )
            continue

        upstream = result["upstream"]
        upstream_messages = upstream.get("messages") if isinstance(upstream, dict) else None
        ok = (
            isinstance(upstream_messages, list)
            and len(upstream_messages) > 0
            and isinstance(upstream, dict)
            and upstream.get("model") == result["internal"]["model"]
        )
        if ok:
            passed += 1
        results.append(
            {
                "name": scenario["name"],
                "protocol": scenario["protocol"],
                "passed": ok,
                "upstream_messages": len(upstream_messages or []),
                "required_capabilities": result["required_capabilities"],
                "reason": None if ok else "projection lost the model or every message",
            }
        )

    total = len(SCENARIOS)
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "compatibility_percent": round(100.0 * passed / total, 1) if total else 0.0,
        "items": results,
    }


__all__ = [
    "SCENARIOS",
    "SUPPORTED_PROTOCOLS",
    "UnknownProtocol",
    "internal_to_dict",
    "required_capabilities",
    "run_scenarios",
    "translate",
]
