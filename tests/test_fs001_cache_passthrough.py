"""FS-001 M5a: prompt-cache passthrough.

The client's ``cache_control`` marker must still point at the same prompt prefix
after the internal request is projected onto a chat-completions body. A marker
the projection collapses away would seed a cache entry that can never hit, so it
is dropped and *counted* in ``X-Sabiroute-Cache-Markers`` rather than silently
kept.

Both surfaces are exercised: the pure projection, and the Messages route end to
end with a recording upstream, so "forwarded" is proven against what the provider
actually receives.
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

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.protocols import parse_messages_request, to_chat_completions_body
from sabiroute.protocols.messages import FLAG_ENV as MESSAGES_FLAG
from sabiroute.protocols.projection import projection_stats
from sabiroute.protocols.responses import FLAG_ENV as RESPONSES_FLAG
from sabiroute.protocols.translator import translate

MARKER = {"type": "ephemeral"}


def _messages_request(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": "primary",
        "max_tokens": 16,
        "messages": [{"role": "user", "content": "hello"}],
    }
    body.update(overrides)
    return body


def _projected(body: dict[str, Any]) -> tuple[dict[str, Any], dict[str, int]]:
    internal = parse_messages_request(body)
    projected = to_chat_completions_body(internal)
    return projected, projection_stats(internal, projected)


class RecordingStub(StubLiteLLMClient):
    """Records the messages and parameters that reached the provider."""

    def __init__(self) -> None:
        super().__init__()
        self.requests: list[dict[str, Any]] = []

    async def chat_completion(
        self, decision: Any, messages: Any, **extra: Any
    ) -> dict[str, Any]:
        self.requests.append({"messages": list(messages), **extra})
        return {
            "id": "chatcmpl-stub",
            "model": decision.deployment,
            "choices": [
                {"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}
            ],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        }


def _client(
    monkeypatch: pytest.MonkeyPatch, flag: str
) -> tuple[TestClient, str, RecordingStub]:
    monkeypatch.setenv(flag, "1")
    stub = RecordingStub()
    state = build_gateway_state(
        config=make_config(), client=stub, key_store=InMemoryApiKeyStore()
    )
    key = provision_test_key(state)
    return TestClient(create_app(state=state)), key, stub


# --- the projection ---------------------------------------------------------


def test_a_marker_on_the_system_prompt_reaches_the_outbound_body() -> None:
    projected, stats = _projected(
        _messages_request(
            system=[{"type": "text", "text": "be brief", "cache_control": MARKER}]
        )
    )

    assert stats == {
        "cache_markers_sent": 1,
        "cache_markers_forwarded": 1,
        "cache_markers_dropped": 0,
    }
    assert projected["messages"][0] == {
        "role": "system",
        "content": [{"type": "text", "text": "be brief", "cache_control": MARKER}],
    }


def test_a_marker_on_a_text_block_mid_turn_is_dropped_and_counted() -> None:
    projected, stats = _projected(
        _messages_request(
            messages=[
                {"role": "user", "content": "first"},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "context", "cache_control": MARKER},
                        {"type": "text", "text": "question"},
                    ],
                },
            ]
        )
    )

    assert stats["cache_markers_forwarded"] == 0
    assert stats["cache_markers_dropped"] == 1
    # The marker sat on ``context``; the turn's text is "context\n\nquestion",
    # so the marker no longer points at the bytes the client marked.
    assert projected["messages"][1] == {"role": "user", "content": "context\n\nquestion"}


def test_a_single_text_block_is_still_joined_and_so_cannot_carry_a_marker() -> None:
    """The projection joins with ``\\n\\n``, so one block's bytes are not the prefix.

    Honest outcome: the marker is dropped and counted, not re-pointed at text
    that differs from what the client sent.
    """
    projected, stats = _projected(
        _messages_request(
            messages=[
                {
                    "role": "user",
                    "content": [{"type": "text", "text": "question", "cache_control": MARKER}],
                }
            ]
        )
    )

    assert stats["cache_markers_forwarded"] == 0
    assert stats["cache_markers_dropped"] == 1
    assert projected["messages"][0] == {"role": "user", "content": "question"}


def test_a_system_marker_and_a_turn_marker_forward_the_system_one_only() -> None:
    projected, stats = _projected(
        _messages_request(
            system=[{"type": "text", "text": "be brief", "cache_control": MARKER}],
            messages=[
                {
                    "role": "user",
                    "content": [{"type": "text", "text": "context", "cache_control": MARKER}],
                }
            ],
        )
    )

    assert stats == {
        "cache_markers_sent": 2,
        "cache_markers_forwarded": 1,
        "cache_markers_dropped": 1,
    }
    assert projected["messages"][0]["content"] == [
        {"type": "text", "text": "be brief", "cache_control": MARKER}
    ]


def test_a_tool_result_marker_is_dropped_rather_than_misplaced() -> None:
    _, stats = _projected(
        _messages_request(
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": "a",
                            "content": "result",
                            "cache_control": MARKER,
                        }
                    ],
                }
            ]
        )
    )

    assert stats == {
        "cache_markers_sent": 1,
        "cache_markers_forwarded": 0,
        "cache_markers_dropped": 1,
    }


def test_only_a_marker_on_the_final_system_block_covers_the_joined_prefix() -> None:
    _, stats = _projected(
        _messages_request(
            system=[
                {"type": "text", "text": "a", "cache_control": MARKER},
                {"type": "text", "text": "b"},
            ]
        )
    )

    assert stats["cache_markers_forwarded"] == 0
    assert stats["cache_markers_dropped"] == 1


def test_a_request_without_markers_reports_nothing() -> None:
    projected, stats = _projected(_messages_request())

    assert stats == {
        "cache_markers_sent": 0,
        "cache_markers_forwarded": 0,
        "cache_markers_dropped": 0,
    }
    assert not any(
        isinstance(message.get("content"), list) for message in projected["messages"]
    )


def test_the_bookkeeping_key_is_removed_before_the_body_is_used() -> None:
    projected, _ = _projected(_messages_request())
    assert "sabiroute_projection" not in projected


# --- the routes -------------------------------------------------------------


def test_messages_route_forwards_a_system_marker_and_reports_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, key, stub = _client(monkeypatch, MESSAGES_FLAG)

    response = client.post(
        "/v1/messages",
        json=_messages_request(
            system=[{"type": "text", "text": "be brief", "cache_control": MARKER}]
        ),
        headers={"x-api-key": key},
    )

    assert response.status_code == 200
    assert response.headers["X-Sabiroute-Cache-Markers"] == "forwarded=1,dropped=0"
    reached = stub.requests[0]["messages"]
    assert reached[0]["content"][0]["cache_control"] == MARKER
    # The gateway's own bookkeeping never travels as a provider parameter.
    assert "sabiroute_projection" not in stub.requests[0]


def test_messages_route_reports_a_dropped_marker_honestly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, key, stub = _client(monkeypatch, MESSAGES_FLAG)

    response = client.post(
        "/v1/messages",
        json=_messages_request(
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "context", "cache_control": MARKER},
                        {"type": "text", "text": "question"},
                    ],
                }
            ]
        ),
        headers={"x-api-key": key},
    )

    assert response.status_code == 200
    assert response.headers["X-Sabiroute-Cache-Markers"] == "forwarded=0,dropped=1"
    assert not any(
        "cache_control" in str(part) for part in stub.requests[0]["messages"]
    )


def test_messages_route_sends_no_marker_header_when_none_were_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, key, _ = _client(monkeypatch, MESSAGES_FLAG)

    response = client.post(
        "/v1/messages", json=_messages_request(), headers={"x-api-key": key}
    )

    assert response.status_code == 200
    assert "X-Sabiroute-Cache-Markers" not in response.headers


def test_responses_route_sends_no_marker_header_when_none_were_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, key, _ = _client(monkeypatch, RESPONSES_FLAG)

    response = client.post(
        "/v1/responses",
        json={"model": "primary", "input": "hello"},
        headers={"Authorization": f"Bearer {key}"},
    )

    assert response.status_code == 200
    assert "X-Sabiroute-Cache-Markers" not in response.headers


# --- the translator ---------------------------------------------------------


def test_the_translator_reports_what_it_would_forward() -> None:
    result = translate(
        "anthropic_messages",
        _messages_request(
            system=[{"type": "text", "text": "be brief", "cache_control": MARKER}]
        ),
    )

    assert result["cache_markers"] == 1
    assert result["cache_markers_forwarded"] == 1
    assert result["cache_markers_dropped"] == 0
    assert "sabiroute_projection" not in result["upstream"]
    assert result["upstream"]["messages"][0]["content"][0]["cache_control"] == MARKER
