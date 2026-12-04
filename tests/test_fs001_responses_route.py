"""Conformance: ``POST /v1/responses`` -- gating, auth, text-only M3 scope.

Mirrors the Messages conformance file. Two layers are pinned:

* the flag gate (off by default -> 404; on -> the route exists), and
* the text-only contract behind the flag: the Responses body is projected onto
  the *same* chat-completions pipeline, the reply comes back as a Responses
  object, and anything this step cannot serve faithfully (streaming, tools,
  non-text content parts) is refused with a Responses-shaped 400 rather than
  silently dropped.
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
from sabiroute.protocols.responses import FLAG_ENV, responses_protocol_enabled

BODY = {"model": "sabiroute-cerebras", "input": "hi"}

TEXT_BODY = {"model": "primary", "input": [{"role": "user", "content": "hello"}]}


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


def _client(
    monkeypatch: pytest.MonkeyPatch,
    stub: StubLiteLLMClient | None = None,
    config: SabiRouteConfig | None = None,
) -> tuple[TestClient, str]:
    monkeypatch.setenv(FLAG_ENV, "1")
    state = build_gateway_state(
        config=config or make_config(),
        client=stub or RecordingStub(),
        key_store=InMemoryApiKeyStore(),
    )
    key = provision_test_key(state)
    return TestClient(create_app(state=state)), key


def _auth(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def _tools_config() -> SabiRouteConfig:
    """A config whose only deployment is verified for tool use.

    Health and capability eligibility are hard constraints (CLAUDE.md §6), so a
    tool request only routes where the catalog says the deployment serves it.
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


TOOLS = [
    {
        "type": "function",
        "name": "lookup",
        "description": "Look something up",
        "parameters": {"type": "object", "properties": {"q": {"type": "string"}}},
    }
]


class _EventStream:
    """Mirrors the execution client's stream handle, whose ``events`` is called."""

    def __init__(self, events: Any) -> None:
        self._events = events

    def events(self) -> Any:
        return self._events

    async def aclose(self) -> None:
        return None


class StreamingStub(StubLiteLLMClient):
    """Emits supplied chat-completions SSE frames for a streamed request."""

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
    _chunk(
        choices=[
            {
                "delta": {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "lookup", "arguments": ""},
                        }
                    ],
                },
                "finish_reason": None,
            }
        ]
    ),
    _chunk(
        choices=[
            {
                "delta": {
                    "tool_calls": [
                        {"index": 0, "function": {"arguments": '{"q":"x"}'}}
                    ]
                },
                "finish_reason": None,
            }
        ]
    ),
    _chunk(
        choices=[{"delta": {}, "finish_reason": "tool_calls"}],
        usage={"prompt_tokens": 4, "completion_tokens": 3},
    ),
    "[DONE]",
]


# --- the flag gate ----------------------------------------------------------


def test_flag_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG_ENV, raising=False)
    assert responses_protocol_enabled() is False


@pytest.mark.parametrize("value", ["1", "true", "YES", "on"])
def test_flag_accepts_truthy_values(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(FLAG_ENV, value)
    assert responses_protocol_enabled() is True


@pytest.mark.parametrize("value", ["", "0", "false", "off", "nope"])
def test_flag_rejects_other_values(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(FLAG_ENV, value)
    assert responses_protocol_enabled() is False


def test_route_is_404_while_flag_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(FLAG_ENV, raising=False)
    response = TestClient(create_app()).post("/v1/responses", json=BODY)
    assert response.status_code == 404


# --- text, the M3 first step ------------------------------------------------


def test_text_request_returns_a_response_object(monkeypatch: pytest.MonkeyPatch) -> None:
    client, key = _client(monkeypatch)
    response = client.post("/v1/responses", json=TEXT_BODY, headers=_auth(key))

    assert response.status_code == 200
    body = response.json()
    assert body["object"] == "response"
    assert body["status"] == "completed"
    assert body["model"] == "primary"
    assert body["output_text"] == "ok"
    assert body["output"][0]["type"] == "message"
    assert body["output"][0]["content"][0] == {
        "type": "output_text",
        "text": "ok",
        "annotations": [],
    }
    assert body["usage"] == {
        "input_tokens": 3,
        "output_tokens": 2,
        "total_tokens": 5,
    }


def test_string_input_becomes_one_user_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = RecordingStub()
    client, key = _client(monkeypatch, stub)
    client.post("/v1/responses", json={"model": "primary", "input": "hi"}, headers=_auth(key))

    assert stub.requests[0]["messages"] == [{"role": "user", "content": "hi"}]


def test_instructions_become_the_system_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = RecordingStub()
    client, key = _client(monkeypatch, stub)
    client.post(
        "/v1/responses",
        json={"model": "primary", "instructions": "be terse", "input": "hi"},
        headers=_auth(key),
    )

    messages = stub.requests[0]["messages"]
    assert messages[0] == {"role": "system", "content": "be terse"}
    assert messages[1] == {"role": "user", "content": "hi"}


def test_multi_part_text_is_joined_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = RecordingStub()
    client, key = _client(monkeypatch, stub)
    client.post(
        "/v1/responses",
        json={
            "model": "primary",
            "input": [
                {
                    "role": "user",
                    "content": [
                        {"type": "input_text", "text": "first"},
                        {"type": "input_text", "text": "second"},
                    ],
                }
            ],
        },
        headers=_auth(key),
    )

    assert stub.requests[0]["messages"] == [
        {"role": "user", "content": "first\n\nsecond"}
    ]


def test_routing_headers_are_carried(monkeypatch: pytest.MonkeyPatch) -> None:
    client, key = _client(monkeypatch)
    response = client.post("/v1/responses", json=TEXT_BODY, headers=_auth(key))

    assert any(name.lower().startswith("x-sabiroute-") for name in response.headers)


# --- refusals ---------------------------------------------------------------


def test_builtin_tool_type_is_refused_by_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, key = _client(monkeypatch)
    response = client.post(
        "/v1/responses",
        json={**TEXT_BODY, "tools": [{"type": "web_search"}]},
        headers=_auth(key),
    )

    assert response.status_code == 400
    assert "web_search" in response.json()["error"]["message"]


def test_image_content_part_is_refused_by_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, key = _client(monkeypatch)
    response = client.post(
        "/v1/responses",
        json={
            "model": "primary",
            "input": [
                {
                    "role": "user",
                    "content": [{"type": "input_image", "image_url": "x"}],
                }
            ],
        },
        headers=_auth(key),
    )

    assert response.status_code == 400
    assert "input_image" in response.json()["error"]["message"]


def test_missing_key_is_denied_in_the_openai_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = _client(monkeypatch)
    response = client.post("/v1/responses", json=TEXT_BODY)

    assert response.status_code in {401, 403}
    # Top level, not nested under ``detail``: that is the OpenAI shape.
    assert "error" in response.json()
    assert "detail" not in response.json()


def test_gateway_refusal_keeps_the_openai_envelope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unroutable alias fails the way the gateway fails, in the OpenAI shape.

    The gateway reports a routing refusal with a non-200 status and its own error
    body; the route must translate that rather than pass a ``detail`` envelope
    through to a client that does not read one.
    """
    client, key = _client(monkeypatch)
    response = client.post(
        "/v1/responses",
        json={"model": "no-such-alias", "input": "hello"},
        headers=_auth(key),
    )

    assert response.status_code >= 400
    assert "detail" not in response.json()
    assert response.json()["error"]["type"] in {
        "server_error",
        "invalid_request_error",
    }


# --- M3 step 2: function tools ---------------------------------------------


def test_tools_are_projected_onto_chat_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = RecordingStub()
    client, key = _client(monkeypatch, stub, _tools_config())
    client.post(
        "/v1/responses",
        json={
            "model": "primary",
            "input": "hi",
            "tools": TOOLS,
            "tool_choice": "required",
        },
        headers=_auth(key),
    )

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
    # Responses' ``required`` is chat's ``required`` too: "must call some tool".
    assert sent["tool_choice"] == "required"


def test_named_tool_choice_selects_that_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = RecordingStub()
    client, key = _client(monkeypatch, stub, _tools_config())
    client.post(
        "/v1/responses",
        json={
            "model": "primary",
            "input": "hi",
            "tools": TOOLS,
            "tool_choice": {"type": "function", "name": "lookup"},
        },
        headers=_auth(key),
    )

    assert stub.requests[0]["tool_choice"] == {
        "type": "function",
        "function": {"name": "lookup"},
    }


def test_function_call_items_round_trip_as_tool_messages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = RecordingStub()
    client, key = _client(monkeypatch, stub, _tools_config())
    client.post(
        "/v1/responses",
        json={
            "model": "primary",
            "input": [
                {"role": "user", "content": "look it up"},
                {
                    "type": "function_call",
                    "call_id": "call_1",
                    "name": "lookup",
                    "arguments": '{"q":"x"}',
                },
                {
                    "type": "function_call_output",
                    "call_id": "call_1",
                    "output": "result",
                },
            ],
            "tools": TOOLS,
        },
        headers=_auth(key),
    )

    messages = stub.requests[0]["messages"]
    assert messages[1] == {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "lookup", "arguments": '{"q": "x"}'},
            }
        ],
    }
    assert messages[2] == {"role": "tool", "tool_call_id": "call_1", "content": "result"}


def test_provider_tool_call_becomes_function_call_items(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = RecordingStub(
        {
            "id": "chatcmpl-tools",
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
            "usage": {"prompt_tokens": 3, "completion_tokens": 4},
        }
    )
    client, key = _client(monkeypatch, stub, _tools_config())
    response = client.post(
        "/v1/responses",
        json={"model": "primary", "input": "hi", "tools": TOOLS},
        headers=_auth(key),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "completed"
    assert body["output_text"] == ""
    assert body["output"] == [
        {
            "type": "function_call",
            "id": "fc_call_1",
            "call_id": "call_1",
            "name": "lookup",
            "arguments": '{"q":"x"}',
            "status": "completed",
        }
    ]


def test_provider_tool_call_without_a_name_is_a_502(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = RecordingStub(
        {
            "id": "chatcmpl-tools",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {"id": "call_1", "type": "function", "function": {}}
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
        }
    )
    client, key = _client(monkeypatch, stub, _tools_config())
    response = client.post(
        "/v1/responses",
        json={"model": "primary", "input": "hi", "tools": TOOLS},
        headers=_auth(key),
    )

    assert response.status_code == 502
    assert "tool call" in response.json()["error"]["message"]


# --- M3 step 2: streaming ---------------------------------------------------


def test_stream_returns_the_responses_event_sequence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StreamingStub(STREAM_TEXT_FRAMES)
    client, key = _client(monkeypatch, stub, _tools_config())

    response = client.post(
        "/v1/responses",
        json={"model": "primary", "input": "hi", "stream": True},
        headers=_auth(key),
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert _events(response.text) == [
        "response.created",
        "response.in_progress",
        "response.output_item.added",
        "response.content_part.added",
        "response.output_text.delta",
        "response.output_text.delta",
        "response.output_text.done",
        "response.content_part.done",
        "response.output_item.done",
        "response.completed",
    ]
    assert '"delta":"hello"' in response.text
    assert '"delta":" world"' in response.text
    assert '"text":"hello world"' in response.text
    assert '"status":"completed"' in response.text
    assert '"output_tokens":2' in response.text


def test_stream_tool_call_emits_function_call_arguments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StreamingStub(STREAM_TOOL_FRAMES)
    client, key = _client(monkeypatch, stub, _tools_config())

    response = client.post(
        "/v1/responses",
        json={"model": "primary", "input": "hi", "stream": True, "tools": TOOLS},
        headers=_auth(key),
    )

    assert response.status_code == 200
    assert _events(response.text) == [
        "response.created",
        "response.in_progress",
        "response.output_item.added",
        "response.function_call_arguments.delta",
        "response.function_call_arguments.done",
        "response.output_item.done",
        "response.completed",
    ]
    assert '"delta":"{\\"q\\":\\"x\\"}"' in response.text
    assert '"call_id":"call_1"' in response.text
    assert '"name":"lookup"' in response.text


def test_stream_error_ends_without_a_completed_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StreamingStub(
        [
            _chunk(choices=[{"delta": {"content": "hi"}, "finish_reason": None}]),
            {"error": {"message": "provider exploded"}},
        ]
    )
    client, key = _client(monkeypatch, stub, _tools_config())

    response = client.post(
        "/v1/responses",
        json={"model": "primary", "input": "hi", "stream": True},
        headers=_auth(key),
    )

    events = _events(response.text)
    assert events[-1] == "error"
    assert "response.completed" not in events
    assert "provider exploded" in response.text
