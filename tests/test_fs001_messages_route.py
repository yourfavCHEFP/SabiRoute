"""Conformance: ``POST /v1/messages`` is flag-gated and off by default."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sabiroute.main import create_app
from sabiroute.protocols.messages import FLAG_ENV, messages_protocol_enabled

BODY = {"model": "sabiroute-cerebras", "messages": [{"role": "user", "content": "hi"}]}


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


def test_route_exists_but_is_501_when_flag_is_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(FLAG_ENV, "1")
    response = TestClient(create_app()).post("/v1/messages", json=BODY)
    assert response.status_code == 501
