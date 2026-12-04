"""Conformance: ``POST /v1/messages`` -- gating, auth, M1 scope, projection.

Two layers are pinned here:

* the flag gate (off by default -> 404; on -> the route exists), and
* the M1 contract behind the flag: Anthropic auth accepted on either header,
  text-only non-streaming service through the *same* chat-completions pipeline,
  a Messages-shaped response, and a protocol-native 400 for anything M1 cannot
  faithfully serve.
"""

from __future__ import annotations

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
)
from fastapi.testclient import TestClient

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
    monkeypatch: pytest.MonkeyPatch, stub: StubLiteLLMClient | None = None
) -> tuple[TestClient, str]:
    monkeypatch.setenv(FLAG_ENV, "1")
    state = build_gateway_state(
        config=make_config(),
        client=stub or StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    key = provision_test_key(state)
    return TestClient(create_app(state=state)), key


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


# --- M1 scope: refuse, never degrade ---------------------------------------


def test_tools_are_refused_before_any_provider_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = StubLiteLLMClient()
    client, key = _enabled_client(monkeypatch, stub)
    body = {
        **TEXT_BODY,
        "tools": [{"name": "lookup", "input_schema": {"type": "object"}}],
    }

    response = client.post("/v1/messages", json=body, headers={"x-api-key": key})

    assert response.status_code == 400
    assert response.json()["error"]["type"] == "invalid_request_error"
    assert "tools" in response.json()["error"]["message"]
    assert stub.calls == []


def test_streaming_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    client, key = _enabled_client(monkeypatch)

    response = client.post(
        "/v1/messages",
        json={**TEXT_BODY, "stream": True},
        headers={"x-api-key": key},
    )

    assert response.status_code == 400
    assert "streaming" in response.json()["error"]["message"]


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
