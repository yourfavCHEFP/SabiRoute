"""Console v4.1 - lifecycle gates (spec section 5).

Restart and shutdown are the one place the console can stop the product, so
they carry three independent gates: admin auth, loopback-only, and
``SABIROUTE_ALLOW_LIFECYCLE=1``. Each gate is tested on its own, and the
permitted path is tested with the process action stubbed out - the real
actions replace or signal this test process and must never run here.
"""

from __future__ import annotations

import time

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
)
from fastapi.testclient import TestClient

import sabiroute.api.admin as admin_module
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "test-admin-secret-distinct-from-client-key"
LOOPBACK = ("127.0.0.1", 51234)
REMOTE = ("10.1.2.3", 51234)


def _app(monkeypatch):
    state = build_gateway_state(
        config=make_config(), client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    provision_test_key(state)
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    return create_app(state=state)


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


@pytest.fixture
def lifecycle(monkeypatch):
    """Capture the process actions instead of performing them."""
    calls: list[str] = []
    monkeypatch.setattr(admin_module, "_restart_process", lambda: calls.append("restart"))
    monkeypatch.setattr(admin_module, "_shutdown_process", lambda: calls.append("shutdown"))
    return calls


@pytest.mark.parametrize("action", ["restart", "shutdown"])
def test_gate_one_admin_auth_is_required(monkeypatch, action):
    app = _app(monkeypatch)
    with TestClient(app, client=LOOPBACK) as client:
        response = client.post(f"/admin/gateway/{action}")
    assert response.status_code in {401, 403}


@pytest.mark.parametrize("action", ["restart", "shutdown"])
def test_gate_two_matrix(monkeypatch, lifecycle, action):
    """RR-2/RR-3, lead ruling 2026-11-29 (qitem-20261129134304-35d2bf608d081213).

    (1) The three-gate design stands, amended so LAN reach is an explicit
    opt-in. (2) Unset OR empty SABIROUTE_LIFECYCLE_ALLOW_CIDRS means LOOPBACK
    ONLY, fail closed. (3) The matrix is asserted at the response level -
    refused cells 403, permitted cells 202 - because a discovery endpoint
    agreeing with the gate is not the same as the gate holding. Permitted
    cells use the captured-action fixture, so no process is restarted or
    signalled.
    """
    app = _app(monkeypatch)
    monkeypatch.setenv("SABIROUTE_ALLOW_LIFECYCLE", "1")
    monkeypatch.delenv("SABIROUTE_LIFECYCLE_ALLOW_CIDRS", raising=False)

    # Case 1: unset + non-loopback -> refused, and the reason names the
    # variable and the observed source so a locked-out operator can act.
    with TestClient(app, client=REMOTE) as client:
        caps = client.get("/admin/gateway/capabilities", headers=_headers()).json()
        blocked = client.post(f"/admin/gateway/{action}", headers=_headers())
    assert caps["restart"] is False and caps["shutdown"] is False
    assert "SABIROUTE_LIFECYCLE_ALLOW_CIDRS" in caps["reason"]
    assert REMOTE[0] in caps["reason"]
    assert blocked.status_code == 403

    # Case 1b: empty is the same thing as unset, and fails closed the same way.
    monkeypatch.setenv("SABIROUTE_LIFECYCLE_ALLOW_CIDRS", "")
    with TestClient(app, client=REMOTE) as client:
        empty_blocked = client.post(f"/admin/gateway/{action}", headers=_headers())
    assert empty_blocked.status_code == 403

    # Case 2: unset + loopback, both address families -> permitted.
    monkeypatch.delenv("SABIROUTE_LIFECYCLE_ALLOW_CIDRS", raising=False)
    for peer in (LOOPBACK, ("::1", 5000)):
        with TestClient(app, client=peer) as client:
            caps = client.get("/admin/gateway/capabilities", headers=_headers()).json()
            allowed = client.post(f"/admin/gateway/{action}", headers=_headers())
        assert caps["restart"] is True and caps["shutdown"] is True, peer
        assert caps["reason"] == ""
        assert allowed.status_code == 202, peer

    # Case 3: set + CIDR includes the source -> permitted.
    monkeypatch.setenv("SABIROUTE_LIFECYCLE_ALLOW_CIDRS", "10.0.0.0/8")
    with TestClient(app, client=REMOTE) as client:
        caps = client.get("/admin/gateway/capabilities", headers=_headers()).json()
        allowed = client.post(f"/admin/gateway/{action}", headers=_headers())
    assert caps["restart"] is True
    assert allowed.status_code == 202

    # Case 4: set + CIDR excludes the source -> refused.
    monkeypatch.setenv("SABIROUTE_LIFECYCLE_ALLOW_CIDRS", "192.168.0.0/16")
    with TestClient(app, client=REMOTE) as client:
        caps = client.get("/admin/gateway/capabilities", headers=_headers()).json()
        blocked = client.post(f"/admin/gateway/{action}", headers=_headers())
    assert caps["restart"] is False
    assert blocked.status_code == 403

    # Case 5: loopback expressed explicitly, exactly as the ruling documents
    # it - 127.0.0.1/32,::1/128 - reaches both families.
    monkeypatch.setenv("SABIROUTE_LIFECYCLE_ALLOW_CIDRS", "127.0.0.1/32,::1/128")
    for peer in (LOOPBACK, ("::1", 5000)):
        with TestClient(app, client=peer) as client:
            allowed = client.post(f"/admin/gateway/{action}", headers=_headers())
        assert allowed.status_code == 202, peer

    # Only the permitted cells may ever reach the process action: case 2 runs
    # twice (both families), case 3 once, case 5 twice - five in all.
    assert lifecycle == [action] * 5, lifecycle


def test_ipv6_loopback_is_permitted_when_the_variable_is_unset(monkeypatch):
    """Starlette reports the IPv6 loopback as "::1"; a dotted-quad-only check
    would refuse it and look like the gate working while locking the operator
    out of their own machine."""
    monkeypatch.setenv("SABIROUTE_ALLOW_LIFECYCLE", "1")
    monkeypatch.delenv("SABIROUTE_LIFECYCLE_ALLOW_CIDRS", raising=False)
    app = _app(monkeypatch)
    with TestClient(app, client=("::1", 5000)) as client:
        caps = client.get("/admin/gateway/capabilities", headers=_headers()).json()
    assert caps == {"restart": True, "shutdown": True, "reason": ""}


@pytest.mark.parametrize("action", ["restart", "shutdown"])
def test_gate_three_env_gate_defaults_off(monkeypatch, action):
    monkeypatch.delenv("SABIROUTE_ALLOW_LIFECYCLE", raising=False)
    app = _app(monkeypatch)
    with TestClient(app, client=LOOPBACK) as client:
        response = client.post(f"/admin/gateway/{action}", headers=_headers())
        # And the same instance still serves: a refused action changes nothing.
        assert client.get("/admin/health", headers=_headers()).status_code == 200
    assert response.status_code == 403
    assert "SABIROUTE_ALLOW_LIFECYCLE" in response.json()["detail"]


def test_restart_runs_only_when_all_three_gates_pass(monkeypatch, lifecycle):
    monkeypatch.setenv("SABIROUTE_ALLOW_LIFECYCLE", "1")
    app = _app(monkeypatch)
    with TestClient(app, client=LOOPBACK) as client:
        response = client.post("/admin/gateway/restart", headers=_headers())
    assert response.status_code == 202
    assert response.json() == {"ok": True, "action": "restart"}

    deadline = time.time() + 2.0
    while not lifecycle and time.time() < deadline:
        time.sleep(0.01)
    assert lifecycle == ["restart"]


def test_shutdown_runs_only_when_all_three_gates_pass(monkeypatch, lifecycle):
    monkeypatch.setenv("SABIROUTE_ALLOW_LIFECYCLE", "1")
    app = _app(monkeypatch)
    with TestClient(app, client=LOOPBACK) as client:
        response = client.post("/admin/gateway/shutdown", headers=_headers())
    assert response.status_code == 202
    assert response.json() == {"ok": True, "action": "shutdown"}
    assert lifecycle == ["shutdown"]


def test_a_refused_lifecycle_call_never_runs_the_action(monkeypatch, lifecycle):
    monkeypatch.delenv("SABIROUTE_ALLOW_LIFECYCLE", raising=False)
    app = _app(monkeypatch)
    with TestClient(app, client=LOOPBACK) as client:
        for action in ("restart", "shutdown"):
            assert client.post(f"/admin/gateway/{action}", headers=_headers()).status_code == 403
    assert lifecycle == [], "a gated action must never reach the process"
