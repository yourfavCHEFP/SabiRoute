"""TBR-02 — insights aggregate existing snapshots without inventing status."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.api.insights import build_insights
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app


def _snapshots() -> tuple[dict[str, Any], dict[str, Any]]:
    scenarios = {
        "items": [
            {"name": "a", "protocol": "messages", "passed": True},
            {"name": "b", "protocol": "responses", "passed": False},
        ]
    }
    health = {
        "items": [
            {"deployment": "one", "status": "unobserved"},
            {"deployment": "two", "status": "healthy"},
        ]
    }
    return scenarios, health


def test_three_sections_with_honest_counts() -> None:
    scenarios, health = _snapshots()

    result = build_insights(
        scenarios, health, {"tool_call_filter": "filter_unwired_first_slice"}
    )

    assert set(result) == {"playground", "radar", "tools", "definitions"}
    assert result["playground"]["count"] == 2
    assert result["playground"]["passed"] == 1
    assert result["radar"]["statuses"]["unobserved"] == 1
    assert result["radar"]["statuses"]["healthy"] == 1
    assert result["tools"]["items"] == [
        {"name": "tool_call_filter", "state": "filter_unwired_first_slice"}
    ]


def test_unobserved_deployment_is_not_promoted() -> None:
    _, health = _snapshots()
    result = build_insights({"items": []}, health, {})

    assert result["radar"]["items"][0]["status"] == "unobserved"
    assert result["radar"]["statuses"]["healthy"] == 1


def test_malformed_snapshots_are_rejected() -> None:
    with pytest.raises(ValueError):
        build_insights({"items": "bad"}, {"items": []}, {})
    with pytest.raises(ValueError):
        build_insights({"items": []}, {"items": "bad"}, {})


def test_admin_route_is_read_only_and_key_gated(monkeypatch: Any) -> None:
    admin_key = "test-admin-insights-key"
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", admin_key)
    state = build_gateway_state(
        config=make_config(),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )

    with TestClient(create_app(state=state)) as client:
        assert client.get("/admin/insights").status_code == 401
        response = client.get(
            "/admin/insights", headers={"Authorization": f"Bearer {admin_key}"}
        )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"playground", "radar", "tools", "definitions"}
    assert body["tools"]["count"] == 1
