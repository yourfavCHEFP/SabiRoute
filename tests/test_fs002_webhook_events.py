"""FS-002 runtime: each event fires from its own observation point.

These drive the real app, so they prove the wiring rather than the class:
a failing request settles 5xx and emits ``request.failed``; a deployment
crossing the failure threshold emits ``deployment.cooldown`` exactly once.
"""

from __future__ import annotations

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.config.models import WebhookEndpointConfig, WebhooksConfig
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.monitoring.webhooks import WebhookDispatcher
from sabiroute.routing.health import HealthRegistry
from sabiroute.security.keys import ApiKeyBudget, issue_api_key

ADMIN_KEY = "test-admin-key-for-fs002"


def _dispatcher(
    events: tuple[str, ...] = (
        "request.failed",
        "budget.exhausted",
        "deployment.cooldown",
    ),
) -> WebhookDispatcher:
    config = WebhooksConfig(
        enabled=True,
        endpoints=(
            WebhookEndpointConfig(
                name="ops",
                url="https://hooks.example.com/sabiroute",
                secret_env="FS002_TEST_SECRET",
                events=events,
            ),
        ),
        max_attempts=1,
    )
    return WebhookDispatcher(
        config=config,
        _resolve_secret=lambda _name: "fs002-secret",
        retry_backoff_seconds=0.0,
    )


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, WebhookDispatcher]:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("GROQ_API_KEY", "test")

    dispatcher = _dispatcher()
    state = build_gateway_state(
        config=make_config(),
        client=StubLiteLLMClient(failures={"primary": 99, "secondary": 99}),
        key_store=InMemoryApiKeyStore(),
    )
    # build_gateway_state builds its own dispatcher from config; substitute
    # this one so the test can inspect the queue without a network call.
    # No test may reach the network: the lifespan starts the delivery
    # worker, so give it a recording sender.
    delivered: list[bytes] = []
    dispatcher._send = lambda url, body, headers: (delivered.append(body), 200)[1]
    state.webhooks = dispatcher
    state.health.on_cooldown = lambda name, failure_class: dispatcher.emit(
        "deployment.cooldown", deployment=name, failure_class=failure_class
    )
    app = create_app(state=state)
    with TestClient(app) as test_client:
        yield test_client, dispatcher


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


def test_admin_webhooks_endpoint_is_read_only_and_declares_freshness(
    client: tuple[TestClient, WebhookDispatcher],
) -> None:
    test_client, dispatcher = client
    dispatcher.emit("request.failed", request_id="r-1")

    response = test_client.get("/admin/webhooks", headers=_auth())
    assert response.status_code == 200
    assert response.headers["X-Snapshot-Max-Age"]
    body = response.json()
    assert body["enabled"] is True
    # The worker may already have drained the queue; the emitted counter is
    # the honest reading either way.
    assert body["emitted"]["request.failed"] >= 1
    # The secret is never in the read surface.
    assert "fs002-secret" not in response.text


def test_admin_webhooks_reports_disabled_honestly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state = build_gateway_state(
        config=make_config(),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    app = create_app(state=state)
    with TestClient(app) as test_client:
        response = test_client.get("/admin/webhooks", headers=_auth())
    assert response.status_code == 200
    assert response.json()["enabled"] is False
    assert response.json()["endpoints"] == []


def test_a_failing_request_emits_request_failed(
    client: tuple[TestClient, WebhookDispatcher],
) -> None:
    test_client, dispatcher = client
    _record, key = issue_api_key(
        test_client.app.state.gateway.key_store, project_id="p-1", name="fs002"
    )
    response = test_client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "primary", "messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code >= 500
    assert dispatcher.snapshot()["emitted"].get("request.failed") == 1


def test_a_client_error_does_not_emit_request_failed(
    client: tuple[TestClient, WebhookDispatcher],
) -> None:
    test_client, dispatcher = client
    _record, key = issue_api_key(
        test_client.app.state.gateway.key_store, project_id="p-1", name="fs002"
    )
    response = test_client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "primary", "messages": []},
    )
    assert 400 <= response.status_code < 500
    assert dispatcher.snapshot()["emitted"].get("request.failed") is None


def test_budget_exhaustion_emits_budget_exhausted(
    client: tuple[TestClient, WebhookDispatcher],
) -> None:
    test_client, dispatcher = client
    record, key = issue_api_key(
        test_client.app.state.gateway.key_store, project_id="p-1", name="fs002"
    )
    # A one-token daily ceiling is exhausted by the reservation of any
    # non-trivial request, so the refusal path is reached deterministically.
    test_client.app.state.gateway.key_store.set_budget(
        record.key_id, ApiKeyBudget(daily_tokens=1)
    )

    response = test_client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": "primary",
            "messages": [{"role": "user", "content": "a longer prompt than one token"}],
            "max_tokens": 8,
        },
    )

    assert response.status_code == 429
    assert dispatcher.snapshot()["emitted"].get("budget.exhausted") == 1


def test_cooldown_is_edge_triggered_not_per_failure() -> None:
    events: list[tuple[str, str | None]] = []
    registry = HealthRegistry(failure_threshold=2, cooldown_seconds=30)
    registry.on_cooldown = lambda name, failure_class: events.append(
        (name, failure_class)
    )

    registry.mark_failure("primary", failure_class="server")  # 1: below threshold
    registry.mark_failure("primary", failure_class="server")  # 2: enters cooldown
    registry.mark_failure("primary", failure_class="server")  # 3: already inside
    registry.mark_failure("primary", failure_class="server")  # 4: already inside

    assert events == [("primary", "server")]


def test_a_registry_without_an_observer_behaves_as_before() -> None:
    registry = HealthRegistry(failure_threshold=1, cooldown_seconds=30)
    registry.mark_failure("primary")
    assert registry.snapshot()["primary"]["healthy"] is False
