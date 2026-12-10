"""TBR-18 slice 3: the restart-scoped flag register.

The register is read-only and derived from the config this process loaded.
These tests pin the three properties the spec was accepted on: it requires the
admin key, it reports only switches that exist in the config, and every row
says ``requires_restart: true`` because the gateway never re-reads config
mid-request.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.api.feature_flags import FLAG_GROUPS, flag_register
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "tbr18-flags-admin-secret-not-a-real-credential"
HEADERS = {"Authorization": f"Bearer {ADMIN_KEY}"}

def _client(monkeypatch: pytest.MonkeyPatch, config: Any | None = None) -> TestClient:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state = build_gateway_state(
        config=config if config is not None else make_config(),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    return TestClient(create_app(state=state))

def test_register_requires_admin_key(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    with client:
        assert client.get("/admin/feature-flags").status_code == 401

def test_register_is_grouped_in_the_observed_vocabulary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch)
    with client:
        payload = client.get("/admin/feature-flags", headers=HEADERS).json()
    names = [g["group"] for g in payload["groups"]]
    assert names == [g for g in FLAG_GROUPS if g in names]
    assert set(names) <= set(FLAG_GROUPS)
    assert "Security" in names and "Runtime" in names

def test_every_row_requires_a_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    with client:
        payload = client.get("/admin/feature-flags", headers=HEADERS).json()
    rows = [f for g in payload["groups"] for f in g["flags"]]
    assert rows, "the register reported no switches at all"
    assert all(f["requires_restart"] is True for f in rows)

def test_register_reports_the_loaded_values(monkeypatch: pytest.MonkeyPatch) -> None:
    config = make_config()
    client = _client(monkeypatch, config)
    with client:
        payload = client.get("/admin/feature-flags", headers=HEADERS).json()
    by_name = {f["name"]: f for g in payload["groups"] for f in g["flags"]}
    # Defaults are off, and the register says so rather than omitting them.
    assert by_name["console_writes_enabled"]["value"] is False
    assert by_name["playground_enabled"]["value"] is False
    assert by_name["console_writes_enabled"]["source"] == "console.writes_enabled"

def test_register_follows_the_config_it_was_built_with() -> None:
    config = make_config()
    enabled = config.model_copy(
        update={"console": config.console.model_copy(update={"writes_enabled": True})}
    )
    off = {f["name"]: f["value"] for g in flag_register(config)["groups"] for f in g["flags"]}
    on = {f["name"]: f["value"] for g in flag_register(enabled)["groups"] for f in g["flags"]}
    assert off["console_writes_enabled"] is False
    assert on["console_writes_enabled"] is True

def test_absent_config_field_is_skipped_not_invented() -> None:
    class Bare:
        pass

    payload = flag_register(Bare())
    assert payload["groups"] == []
    assert payload["count"] == 0

def test_register_persists_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    with client:
        first = client.get("/admin/feature-flags", headers=HEADERS).json()
        second = client.get("/admin/feature-flags", headers=HEADERS).json()
    assert first == second

def test_register_adds_no_write_route(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)
    with client:
        assert client.post("/admin/feature-flags", headers=HEADERS).status_code == 405
