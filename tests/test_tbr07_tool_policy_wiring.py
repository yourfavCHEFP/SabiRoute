"""TBR-07 — deny-by-default tool policy on the final projected response."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, provision_test_key
from fastapi.testclient import TestClient

from sabiroute.config.models import SabiRouteConfig, ToolProjectPolicy
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.protocols.messages import FLAG_ENV as MESSAGES_FLAG
from sabiroute.protocols.responses import FLAG_ENV as RESPONSES_FLAG
from sabiroute.security.tool_firewall import REASON_NOT_ALLOWED
from sabiroute.security.tool_policy import (
    CATEGORY_CONFIGURATION,
    HEADER_DECISIONS,
    HEADER_DENIALS,
    STREAM_HEADER,
    ToolAuditLog,
    ToolPolicyError,
    allowlist_for,
    apply_to_body,
    decision_headers,
    filter_stream_frames,
)

PROJECT = "project-test"


class ToolStub(StubLiteLLMClient):
    """Returns one admitted and one denied call, in that order."""

    async def chat_completion(
        self, decision: Any, messages: Any, **extra: Any
    ) -> dict[str, Any]:
        self.calls.append(decision.deployment)
        return {
            "id": "chatcmpl-tool",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "ok",
                        "tool_calls": [
                            {
                                "id": "call_ok",
                                "type": "function",
                                "function": {"name": "lookup", "arguments": "{}"},
                            },
                            {
                                "id": "call_no",
                                "type": "function",
                                "function": {"name": "secret_tool", "arguments": "{}"},
                            },
                        ],
                    },
                    "finish_reason": "tool_calls",
                }
            ],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        }


def _config() -> SabiRouteConfig:
    return make_config().model_copy(
        update={
            "tool_policy": {
                PROJECT: ToolProjectPolicy(allowlist=frozenset({"lookup"}))
            }
        }
    )


def _client(stub: StubLiteLLMClient | None = None) -> tuple[TestClient, Any]:
    state = build_gateway_state(
        config=_config(),
        client=stub or ToolStub(),
        key_store=InMemoryApiKeyStore(),
    )
    key = provision_test_key(state)
    return (
        TestClient(create_app(state=state), headers={"Authorization": f"Bearer {key}"}),
        state,
    )


async def _frames(*payload: dict[str, Any]) -> AsyncIterator[bytes]:
    for item in payload:
        yield f"data: {json.dumps(item, separators=(',', ':'))}\n\n".encode()
    yield b"data: [DONE]\n\n"


def test_allowlist_is_project_scoped_and_fails_closed() -> None:
    config = _config()
    assert allowlist_for(config, PROJECT) == frozenset({"lookup"})
    assert allowlist_for(config, "other-project") is None
    with pytest.raises(ToolPolicyError) as missing:
        allowlist_for(config, None)
    assert missing.value.category == CATEGORY_CONFIGURATION


def test_body_filter_and_headers_carry_only_stable_reasons() -> None:
    body: dict[str, Any] = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {"id": "a", "function": {"name": "lookup", "arguments": "{}"}},
                        {"id": "b", "function": {"name": "other", "arguments": "{}"}},
                    ]
                }
            }
        ]
    }
    filtered, decisions = apply_to_body(body, frozenset({"lookup"}))
    calls = filtered["choices"][0]["message"]["tool_calls"]
    assert [call["function"]["name"] for call in calls] == ["lookup"]
    headers = decision_headers(decisions)
    assert headers[HEADER_DECISIONS] == "allowed=1,denied=1"
    assert headers[HEADER_DENIALS] == REASON_NOT_ALLOWED
    assert "other" not in str(headers)


def test_chat_completions_filters_final_body_and_audits_denial() -> None:
    client, state = _client()
    response = client.post(
        "/v1/chat/completions",
        json={"model": "primary", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 200
    calls = response.json()["choices"][0]["message"]["tool_calls"]
    assert [call["function"]["name"] for call in calls] == ["lookup"]
    assert response.headers[HEADER_DECISIONS] == "allowed=1,denied=1"
    assert response.headers[HEADER_DENIALS] == REASON_NOT_ALLOWED
    rows = state.tool_audit.snapshot()
    assert len(rows) == 1
    assert (rows[0].allowed, rows[0].denied, rows[0].reasons) == (
        1,
        1,
        (REASON_NOT_ALLOWED,),
    )


def test_messages_and_responses_share_the_filtered_egress_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(MESSAGES_FLAG, "1")
    monkeypatch.setenv(RESPONSES_FLAG, "1")
    client, state = _client()
    message = client.post(
        "/v1/messages",
        json={
            "model": "primary",
            "max_tokens": 64,
            "messages": [{"role": "user", "content": "hi"}],
        },
        headers={"x-api-key": "unused"},
    )
    assert message.status_code == 200
    names = [
        block["name"]
        for block in message.json()["content"]
        if block["type"] == "tool_use"
    ]
    assert names == ["lookup"]
    assert message.headers[HEADER_DECISIONS] == "allowed=1,denied=1"

    response = client.post(
        "/v1/responses",
        json={"model": "primary", "input": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 200
    assert response.headers[HEADER_DECISIONS] == "allowed=1,denied=1"
    assert len(state.tool_audit.snapshot()) == 2


def test_stream_buffers_tool_calls_and_never_emits_partial() -> None:
    audit = ToolAuditLog()
    frames = _frames(
        {"choices": [{"delta": {"content": "hello"}}]},
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call_ok",
                                "function": {"name": "lookup", "arguments": "{"},
                            }
                        ]
                    }
                }
            ]
        },
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {"index": 0, "function": {"arguments": "}"}}
                        ]
                    }
                }
            ]
        },
        {
            "choices": [
                {
                    "delta": {
                        "tool_calls": [
                            {
                                "index": 1,
                                "id": "call_no",
                                "function": {"name": "other", "arguments": "{}"},
                            }
                        ]
                    }
                }
            ]
        },
    )

    async def collect() -> list[str]:
        return [
            frame.decode()
            async for frame in filter_stream_frames(
                frames,
                allowlist=frozenset({"lookup"}),
                audit=audit,
                project_id=PROJECT,
                request_id="req-1",
            )
        ]

    output = asyncio.run(collect())
    assert '"content":"hello"' in output[0]
    tool_frames = [frame for frame in output if '"tool_calls"' in frame]
    assert len(tool_frames) == 1
    assert "lookup" in tool_frames[0]
    assert "other" not in tool_frames[0]
    assert output[-1] == "data: [DONE]\n\n"
    assert audit.snapshot()[0].denied == 1


def test_stream_response_carries_buffer_header() -> None:
    client, _ = _client()
    response = client.post(
        "/v1/chat/completions",
        json={
            "model": "primary",
            "stream": True,
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert response.status_code == 200
    assert response.headers[STREAM_HEADER] == "buffered"
