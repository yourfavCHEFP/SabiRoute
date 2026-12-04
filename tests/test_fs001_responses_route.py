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


def test_streaming_is_refused_until_it_is_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, key = _client(monkeypatch)
    response = client.post(
        "/v1/responses", json={**TEXT_BODY, "stream": True}, headers=_auth(key)
    )

    assert response.status_code == 400
    assert "streaming" in response.json()["error"]["message"]
    assert response.json()["error"]["type"] == "invalid_request_error"


def test_tools_are_refused_until_they_are_built(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, key = _client(monkeypatch)
    response = client.post(
        "/v1/responses",
        json={
            **TEXT_BODY,
            "tools": [{"type": "function", "name": "lookup", "parameters": {}}],
        },
        headers=_auth(key),
    )

    assert response.status_code == 400
    assert "tools" in response.json()["error"]["message"]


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


def test_provider_tool_call_is_a_502_not_a_silent_text_reply(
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
                                "function": {"name": "lookup", "arguments": "{}"},
                            }
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
        }
    )
    client, key = _client(monkeypatch, stub)
    response = client.post("/v1/responses", json=TEXT_BODY, headers=_auth(key))

    assert response.status_code == 502
    assert "tool call" in response.json()["error"]["message"]
