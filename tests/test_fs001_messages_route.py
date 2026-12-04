"""Conformance: ``POST /v1/messages`` -- gating, auth, M1 scope, projection.

Two layers are pinned here:

* the flag gate (off by default -> 404; on -> the route exists), and
* the M1 contract behind the flag: Anthropic auth accepted on either header,
  text-only non-streaming service through the *same* chat-completions pipeline,
  a Messages-shaped response, and a protocol-native 400 for anything M1 cannot
  faithfully serve.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
)
from fastapi.testclient import TestClient

from sabiroute.config.models import SabiRouteConfig
from sabiroute.config.validation import validate_config
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.protocols.messages import FLAG_ENV, messages_protocol_enabled

#: The flag-off probe never reaches the auth dependency, so a bare app is enough.
BODY = {"model": "sabiroute-cerebras", "messages": [{"role": "user", "content": "hi"}]}

#: Anthropic requires ``max_tokens``; the route preserves that contract.
TEXT_BODY = {
    "model": "primary",
    "max_tokens": 16,
    "messages": [{"role": "user", "content": "hello"}],
}


def _enabled_client(
    monkeypatch: pytest.MonkeyPatch,
    stub: StubLiteLLMClient | None = None,
    config: SabiRouteConfig | None = None,
) -> tuple[TestClient, str]:
    monkeypatch.setenv(FLAG_ENV, "1")
    state = build_gateway_state(
        config=config or _tools_config(),
        client=stub or StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    key = provision_test_key(state)
    return TestClient(create_app(state=state)), key


def _tools_config() -> SabiRouteConfig:
    """A config whose only deployment is verified for tool use.

    Health and capability eligibility are hard constraints (CLAUDE.md §6), so a
    tool request is only routable where the catalog says the deployment can
    serve it. Using the default fixture config would test the capability filter,
    not the adapter.
    """
    return validate_config(
        SabiRouteConfig.from_mapping(
            {
                "model_list": [
                    {
                        "model_name": "primary",
                        "capabilities": {
                            "chat": True,
                            "streaming": True,
                            "tool_use": True,
                        },
                        "litellm_params": {
                            "model": "openai/gpt-4o-mini",
                            "api_key": "os.environ/OPENAI_API_KEY",
                        },
                    }
                ]
            }
        )
    )


class RecordingStub(StubLiteLLMClient):
    """Records what reached the provider and returns a supplied body."""

    def __init__(self, response: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.response = response or {
            "id": "chatcmpl-stub",
            "choices": [
                {
                    "message": {"role": "assistant", "content": "ok"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        }
        self.requests: list[dict[str, Any]] = []

    async def chat_completion(
        self, decision: Any, messages: Any, **extra: Any
    ) -> dict[str, Any]:
        self.calls.append(decision.deployment)
        self.requests.append({"messages": list(messages), **extra})
        return self.response


TOOLS = [
    {
        "name": "lookup",
        "description": "Look something up",
        "input_schema": {"type": "object", "properties": {"q": {"type": "string"}}},
    }
]


# --- the flag gate ----------------------------------------------------------


def test_flag_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG_ENV, raising=False)
    assert messages_protocol_enabled() is False


@pytest.mark.parametrize("value", ["1", "true", "YES", "on"])
def test_flag_accepts_truthy_values(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(FLAG_ENV, value)
    assert messages_protocol_enabled() is True


@pytest.mark.parametrize("value", ["", "0", "false", "off", "nope"])
def test_flag_rejects_other_values(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(FLAG_ENV, value)
    assert messages_protocol_enabled() is False


def test_route_is_404_while_flag_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG_ENV, raising=False)
    response = TestClient(create_app()).post("/v1/messages", json=BODY)
    assert response.status_code == 404


# --- authentication ---------------------------------------------------------


def test_bearer_credential_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    client, key = _enabled_client(monkeypatch)

    response = client.post(
        "/v1/messages", json=TEXT_BODY, headers={"authorization": f"Bearer {key}"}
    )

    assert response.status_code == 200


def test_x_api_key_header_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    client, key = _enabled_client(monkeypatch)

    response = client.post("/v1/messages", json=TEXT_BODY, headers={"x-api-key": key})

    assert response.status_code == 200


def test_missing_credential_is_refused_in_the_anthropic_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = _enabled_client(monkeypatch)

    response = client.post("/v1/messages", json=TEXT_BODY)

    assert response.status_code == 401
    body = response.json()
    assert body["type"] == "error"
    assert body["error"]["type"] == "authentication_error"


def test_invalid_credential_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = _enabled_client(monkeypatch)

    response = client.post("/v1/messages", json=TEXT_BODY, headers={"x-api-key": "nope"})

    assert response.status_code == 401


# --- the M1 happy path ------------------------------------------------------


def test_text_request_is_served_through_the_chat_pipeline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StubLiteLLMClient()
    client, key = _enabled_client(monkeypatch, stub)

    response = client.post("/v1/messages", json=TEXT_BODY, headers={"x-api-key": key})

    assert response.status_code == 200
    # The provider was reached through the routing core, not a parallel path.
    assert stub.calls == ["primary"]
    body = response.json()
    assert body["type"] == "message"
    assert body["role"] == "assistant"
    assert body["model"] == "primary"
    assert body["content"] == [{"type": "text", "text": "ok"}]
    assert body["stop_reason"] == "end_turn"
    assert body["stop_sequence"] is None
    assert body["usage"] == {"input_tokens": 3, "output_tokens": 2}
    assert body["id"].startswith("msg_")
    # Routing provenance is carried, as on /v1/chat/completions.
    assert response.headers["X-SabiRoute-Deployment"] == "primary"


# --- M2: tools --------------------------------------------------------------


def test_tool_definitions_reach_the_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = RecordingStub()
    client, key = _enabled_client(monkeypatch, stub)

    response = client.post(
        "/v1/messages",
        json={**TEXT_BODY, "tools": TOOLS, "tool_choice": {"type": "any"}},
        headers={"x-api-key": key},
    )

    assert response.status_code == 200, response.text
    sent = stub.requests[0]
    assert sent["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "lookup",
                "description": "Look something up",
                "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
            },
        }
    ]
    # Anthropic's ``any`` is chat-completions' ``required``.
    assert sent["tool_choice"] == "required"


def test_tool_use_response_is_projected(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = RecordingStub(
        {
            "id": "chatcmpl-tool",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {"name": "lookup", "arguments": '{"q":"x"}'},
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 5, "completion_tokens": 4},
        }
    )
    client, key = _enabled_client(monkeypatch, stub)

    response = client.post(
        "/v1/messages", json={**TEXT_BODY, "tools": TOOLS}, headers={"x-api-key": key}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["stop_reason"] == "tool_use"
    assert body["content"] == [
        {"type": "tool_use", "id": "call_1", "name": "lookup", "input": {"q": "x"}}
    ]


def test_text_and_tool_use_keep_the_text_first(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = RecordingStub(
        {
            "id": "chatcmpl-tool",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "let me check",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {"name": "lookup", "arguments": "{}"},
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
        }
    )
    client, key = _enabled_client(monkeypatch, stub)

    response = client.post(
        "/v1/messages", json={**TEXT_BODY, "tools": TOOLS}, headers={"x-api-key": key}
    )

    assert [block["type"] for block in response.json()["content"]] == [
        "text",
        "tool_use",
    ]


def test_tool_result_turn_projects_to_a_role_tool_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = RecordingStub()
    client, key = _enabled_client(monkeypatch, stub)
    body = {
        "model": "primary",
        "max_tokens": 16,
        "tools": TOOLS,
        "messages": [
            {"role": "user", "content": "what is 6x7?"},
            {
                "role": "assistant",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "call_1",
                        "name": "lookup",
                        "input": {"q": "6x7"},
                    }
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "call_1", "content": "42"}
                ],
            },
        ],
    }

    response = client.post("/v1/messages", json=body, headers={"x-api-key": key})

    assert response.status_code == 200
    sent = stub.requests[0]["messages"]
    assert sent[1]["tool_calls"][0]["id"] == "call_1"
    assert sent[2] == {"role": "tool", "tool_call_id": "call_1", "content": "42"}


def test_tool_request_is_refused_where_the_deployment_lacks_the_capability(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = RecordingStub()
    client, key = _enabled_client(monkeypatch, stub, make_config())

    response = client.post(
        "/v1/messages", json={**TEXT_BODY, "tools": TOOLS}, headers={"x-api-key": key}
    )

    # Health and capability eligibility are hard constraints (CLAUDE.md §6): the
    # adapter must not route a tool request to a deployment the catalog has not
    # verified for tool use, and must not drop the tools to make it fit.
    assert response.status_code == 503, response.text
    assert stub.calls == []


def test_unreadable_tool_arguments_become_a_502(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = RecordingStub(
        {
            "id": "chatcmpl-tool",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {"name": "lookup", "arguments": "{not json"},
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
        }
    )
    client, key = _enabled_client(monkeypatch, stub)

    response = client.post(
        "/v1/messages", json={**TEXT_BODY, "tools": TOOLS}, headers={"x-api-key": key}
    )

    assert response.status_code == 502
    assert response.json()["error"]["type"] == "api_error"


def test_image_block_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    client, key = _enabled_client(monkeypatch)
    body = {
        **TEXT_BODY,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "data": "AA=="}}
                ],
            }
        ],
    }

    response = client.post("/v1/messages", json=body, headers={"x-api-key": key})

    assert response.status_code == 400
    assert response.json()["error"]["type"] == "invalid_request_error"


# --- failure translation ----------------------------------------------------


def test_upstream_failure_becomes_an_anthropic_api_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StubLiteLLMClient(failures={"primary": 5}, failure_status=500)
    client, key = _enabled_client(monkeypatch, stub)

    response = client.post("/v1/messages", json=TEXT_BODY, headers={"x-api-key": key})

    assert response.status_code == 502
    body = response.json()
    assert body["type"] == "error"
    assert body["error"]["type"] == "api_error"


# --- M2: streaming ----------------------------------------------------------


class _EventStream:
    """Mirrors the execution client's stream handle, whose ``events`` is called."""

    def __init__(self, events: Any) -> None:
        self._events = events

    def events(self) -> Any:
        return self._events

    async def aclose(self) -> None:
        return None


class StreamingStub(StubLiteLLMClient):
    """Emits supplied chat-completions SSE frames for a streamed request.

    Frames are bytes, as the gateway's own stream body yields them; ``_sse_data``
    and ``_sse_usage`` decode the bytes they are handed.
    """

    def __init__(self, frames: list[Any]) -> None:
        super().__init__()
        self.frames = frames

    async def start_chat_completion_stream(
        self, decision: Any, messages: Any, **extra: Any
    ) -> Any:
        self.calls.append(decision.deployment)

        async def _frames() -> Any:
            for frame in self.frames:
                if isinstance(frame, bytes):
                    yield frame
                elif isinstance(frame, str) and frame.startswith("data:"):
                    yield frame.encode()
                elif isinstance(frame, str):
                    yield f"data: {frame}\n\n".encode()
                else:
                    yield f"data: {json.dumps(frame)}\n\n".encode()

        return _EventStream(_frames())


def _events(payload: str) -> list[str]:
    return [
        line[len("event: ") :]
        for line in payload.splitlines()
        if line.startswith("event: ")
    ]


def _chunk(**fields: Any) -> dict[str, Any]:
    """A provider stream chunk with the envelope the gateway expects."""
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": "primary",
        **fields,
    }


STREAM_TEXT_FRAMES: list[Any] = [
    _chunk(choices=[{"delta": {"role": "assistant", "content": ""}, "finish_reason": None}]),
    _chunk(choices=[{"delta": {"content": "hello"}, "finish_reason": None}]),
    _chunk(choices=[{"delta": {"content": " world"}, "finish_reason": None}]),
    _chunk(
        choices=[{"delta": {}, "finish_reason": "stop"}],
        usage={"prompt_tokens": 4, "completion_tokens": 2},
    ),
    "[DONE]",
]

STREAM_TOOL_FRAMES: list[Any] = [
    {
        "choices": [
            {
                "delta": {
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "lookup", "arguments": ""},
                        }
                    ]
                },
                "finish_reason": None,
            }
        ]
    },
    {
        "choices": [
            {
                "delta": {"tool_calls": [{"index": 0, "function": {"arguments": '{"q":'}}]},
                "finish_reason": None,
            }
        ]
    },
    {
        "choices": [
            {
                "delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"x"}'}}]},
                "finish_reason": None,
            }
        ]
    },
    {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    "[DONE]",
]


def test_streaming_replies_in_anthropic_events(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = StreamingStub(STREAM_TEXT_FRAMES)
    client, key = _enabled_client(monkeypatch, stub)

    response = client.post(
        "/v1/messages",
        json={**TEXT_BODY, "stream": True},
        headers={"x-api-key": key},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert _events(response.text) == [
        "message_start",
        "content_block_start",
        "content_block_delta",
        "content_block_delta",
        "content_block_stop",
        "message_delta",
        "message_stop",
    ]
    assert '"type":"text_delta"' in response.text
    assert '"text":"hello"' in response.text
    assert '"text":" world"' in response.text
    assert '"stop_reason":"end_turn"' in response.text
    assert '"output_tokens":2' in response.text


def test_streamed_tool_call_becomes_input_json_deltas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StreamingStub(STREAM_TOOL_FRAMES)
    client, key = _enabled_client(monkeypatch, stub)

    response = client.post(
        "/v1/messages",
        json={**TEXT_BODY, "stream": True, "tools": TOOLS},
        headers={"x-api-key": key},
    )

    assert response.status_code == 200
    assert _events(response.text) == [
        "message_start",
        "content_block_start",
        "content_block_delta",
        "content_block_delta",
        "content_block_stop",
        "message_delta",
        "message_stop",
    ]
    assert '"type":"tool_use"' in response.text
    assert '"id":"call_1"' in response.text
    assert '"type":"input_json_delta"' in response.text
    assert '"stop_reason":"tool_use"' in response.text


def test_mid_stream_provider_error_ends_without_message_stop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StreamingStub(
        [{"error": {"message": "upstream exploded", "type": "upstream_error"}}, "[DONE]"]
    )
    client, key = _enabled_client(monkeypatch, stub)

    response = client.post(
        "/v1/messages",
        json={**TEXT_BODY, "stream": True},
        headers={"x-api-key": key},
    )

    assert _events(response.text) == ["message_start", "error"]
    assert '"type":"api_error"' in response.text
    assert "upstream exploded" in response.text
    assert "message_stop" not in response.text
