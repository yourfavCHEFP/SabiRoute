"""TBR-08 — one authenticated Streamable HTTP MCP surface, fixed registry."""

from __future__ import annotations

from typing import Any

from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config, provision_test_key
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.mcp.server import CAPABILITY_NAME
from sabiroute.security.keys import ApiKeyBudget

PATH = "/mcp"


def _client(stub: StubLiteLLMClient | None = None) -> tuple[TestClient, Any]:
    state = build_gateway_state(
        config=make_config(),
        client=stub or StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    key = provision_test_key(state)
    return (
        TestClient(create_app(state=state), headers={"Authorization": f"Bearer {key}"}),
        state,
    )


def _call(
    client: TestClient, method: str, params: dict[str, Any] | None = None
) -> Any:
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        body["params"] = params
    return client.post(PATH, json=body)


def test_unauthenticated_calls_are_rejected() -> None:
    state = build_gateway_state(
        config=make_config(),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    client = TestClient(create_app(state=state))
    response = client.post(
        PATH, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    assert response.status_code == 401


def test_fixed_registry_rejects_client_supplied_tools() -> None:
    stub = StubLiteLLMClient()
    client, _ = _client(stub)
    listed = _call(client, "tools/list").json()["result"]["tools"]
    assert [tool["name"] for tool in listed] == [CAPABILITY_NAME]
    assert listed[0]["inputSchema"]["additionalProperties"] is False

    unknown = _call(client, "tools/call", {"name": "client_tool", "arguments": {}})
    assert unknown.json()["error"]["code"] == -32602
    denied = _call(
        client,
        "tools/call",
        {
            "name": CAPABILITY_NAME,
            "arguments": {"prompt": "hi", "model": "primary", "tools": [{"name": "x"}]},
        },
    )
    assert denied.json()["error"]["code"] == -32602
    assert stub.calls == []


def test_capability_uses_the_ordinary_egress_path_once() -> None:
    stub = StubLiteLLMClient()
    client, state = _client(stub)
    response = _call(
        client,
        "tools/call",
        {"name": CAPABILITY_NAME, "arguments": {"prompt": "hi", "model": "primary"}},
    )
    assert response.status_code == 200
    assert response.json()["result"]["content"][0]["text"] == "ok"
    assert stub.calls == ["primary"]
    assert state.metrics.requests_total >= 1


def test_budget_is_shared_with_ordinary_api_keys() -> None:
    stub = StubLiteLLMClient()
    client, state = _client(stub)
    store = state.key_store
    assert isinstance(store, InMemoryApiKeyStore)
    record = next(iter(store.records.values()))
    store.set_budget(record.key_id, ApiKeyBudget(daily_tokens=1))
    response = _call(
        client,
        "tools/call",
        {"name": CAPABILITY_NAME, "arguments": {"prompt": "hi", "model": "primary"}},
    )
    assert response.status_code >= 400
    assert response.json()["error"]["code"] == -32000
    assert stub.calls == []
