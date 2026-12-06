"""FS-001 policy parity: budget refusal on the protocol routes.

The adapters re-enter the chat pipeline, so parity is claimed by shared code.
These tests assert the observable instead, and record a real divergence.
"""

from __future__ import annotations

from decimal import Decimal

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
from sabiroute.protocols.messages import FLAG_ENV as MESSAGES_FLAG
from sabiroute.protocols.responses import FLAG_ENV as RESPONSES_FLAG
from sabiroute.security.keys import ApiKeyBudget, ApiKeyRateLimit
from sabiroute.security.rate_limit import RedisTokenBucket

MESSAGES_BODY = {
    "model": "primary",
    "max_tokens": 16,
    "messages": [{"role": "user", "content": "hello"}],
}
RESPONSES_BODY = {
    "model": "primary",
    "input": [{"role": "user", "content": "hello"}],
}


class _DenyingRedis:
    """Minimal Redis double whose token bucket always refuses.

    The real Lua script returns [admitted, retry_after_ms]; returning [0, 30000]
    is a refusal with a 30s retry, which is what a rate-limited key sees.
    """

    async def eval(self, *args: object, **kwargs: object) -> list[int]:
        return [0, 30000]

    async def aclose(self) -> None:
        return None


def _client(monkeypatch: pytest.MonkeyPatch, *, exhaust_budget: bool = False):
    monkeypatch.setenv(MESSAGES_FLAG, "1")
    monkeypatch.setenv(RESPONSES_FLAG, "1")
    stub = StubLiteLLMClient()
    state = build_gateway_state(
        config=make_config(), client=stub, key_store=InMemoryApiKeyStore()
    )
    key = provision_test_key(state)
    if exhaust_budget:
        record = next(iter(state.key_store.records.values()))
        state.key_store.set_budget(
            record.key_id, ApiKeyBudget(daily_cost_usd=Decimal("0.0000001"))
        )
    return TestClient(create_app(state=state)), key, stub


def test_a_budget_refusal_never_reaches_the_provider(monkeypatch) -> None:
    client, key, stub = _client(monkeypatch, exhaust_budget=True)

    messages = client.post(
        "/v1/messages", json=MESSAGES_BODY, headers={"x-api-key": key}
    )
    responses = client.post(
        "/v1/responses",
        json=RESPONSES_BODY,
        headers={"Authorization": f"Bearer {key}"},
    )

    # The hard constraint: a refused budget must not call the provider, on
    # either route. This is the part parity must guarantee.
    assert stub.calls == []
    assert messages.status_code != 200
    assert responses.status_code != 200


def test_the_two_routes_disagree_on_the_refusal_status(monkeypatch) -> None:
    """Documents a divergence, not an endorsement.

    Exhausted budget: /v1/messages answers 503, /v1/responses answers 400. Both
    refuse and neither reaches the provider, but a client written against one
    protocol sees a different class than a client on the other. Recorded here
    so the divergence cannot drift silently; whether they should match is a
    product decision raised in the phase 26 report.
    """
    client, key, _ = _client(monkeypatch, exhaust_budget=True)

    messages = client.post(
        "/v1/messages", json=MESSAGES_BODY, headers={"x-api-key": key}
    )
    responses = client.post(
        "/v1/responses",
        json=RESPONSES_BODY,
        headers={"Authorization": f"Bearer {key}"},
    )

    assert (messages.status_code, responses.status_code) == (503, 400)


# --- rate limiting: the same policy decision on both routes --------------


def _rate_limited_client(monkeypatch: pytest.MonkeyPatch):
    """A fresh, rate-limited app plus its own stub.

    Each route gets its own instance so `stub.calls` is evidence about that
    route alone.
    """
    monkeypatch.setenv(MESSAGES_FLAG, "1")
    monkeypatch.setenv(RESPONSES_FLAG, "1")
    stub = StubLiteLLMClient()
    state = build_gateway_state(
        config=make_config(),
        client=stub,
        key_store=InMemoryApiKeyStore(),
        rate_limiter=RedisTokenBucket(_DenyingRedis()),
    )
    key = provision_test_key(state)
    record = next(iter(state.key_store.records.values()))
    state.key_store.set_rate_limit(
        record.key_id, ApiKeyRateLimit(requests_per_minute=1, burst_capacity=1)
    )
    return TestClient(create_app(state=state)), key, stub


def test_messages_route_refuses_a_rate_limited_key(monkeypatch) -> None:
    client, key, stub = _rate_limited_client(monkeypatch)

    response = client.post(
        "/v1/messages", json=MESSAGES_BODY, headers={"x-api-key": key}
    )

    # Asserted per route so this fails if the Messages adapter stops calling
    # admit(), rather than passing on its sibling's behaviour.
    assert response.status_code == 429
    assert stub.calls == []


def test_responses_route_refuses_a_rate_limited_key(monkeypatch) -> None:
    client, key, stub = _rate_limited_client(monkeypatch)

    response = client.post(
        "/v1/responses",
        json=RESPONSES_BODY,
        headers={"Authorization": f"Bearer {key}"},
    )

    assert response.status_code == 429
    assert stub.calls == []
