"""Console v4.1 acceptance A11/A12 - real-process lifecycle proof.

Existing test_console_v41_lifecycle.py asserts the gates through
TestClient with the process actions stubbed out. That proves the gate
logic but not the thing A11 names: after POST /admin/gateway/shutdown
the port refuses connections because the process exited. These tests
boot a real uvicorn subprocess and speak to it over a socket.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from conftest import child_env

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
ADMIN_KEY = "acceptance-probe-admin-key"

def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]

def _wait_up(port, deadline):
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.05)
    return False

def _wait_down(port, deadline):
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                time.sleep(0.05)
        except OSError:
            return True
    return False
class LiveServer:
    def __init__(self, env_extra=None):
        self.port = _free_port()
        self.proc = None
        self.env_extra = env_extra or {}
    def start(self):
        env = dict(os.environ)
        env["SABIROUTE_ADMIN_KEY"] = ADMIN_KEY
        env["SABIROUTE_ALLOW_LIFECYCLE"] = "1"
        env.update(self.env_extra)
        env.pop("PYTEST_CURRENT_TEST", None)
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "sabiroute.main:app",
             "--host", "127.0.0.1", "--port", str(self.port),
             "--log-level", "warning"],
            cwd=REPO_ROOT, env=child_env(env),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert _wait_up(self.port, time.time() + 20), "no start"
        return self
    def stop(self):
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None

@pytest.fixture
def live_server():
    srv = LiveServer().start()
    yield srv
    srv.stop()

def _post(path, port, headers=None, data=b"{}"):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data, headers=headers or {}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()

def _get(path, port, headers=None):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        headers=headers or {}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()

def _admin_headers():
    return {"Authorization": "Bearer " + ADMIN_KEY}
def test_a11_shutdown_stops_the_process(live_server):
    status, body = _post("/admin/gateway/shutdown", live_server.port,
                          headers=_admin_headers())
    assert status == 202, body
    assert json.loads(body) == {"ok": True, "action": "shutdown"}
    assert _wait_down(live_server.port, time.time() + 10), "still up"
    live_server.proc.wait(timeout=10)
    assert live_server.proc.returncode is not None
    live_server.proc = None

def test_a12_no_auth_header_is_401(live_server):
    status, _ = _post("/admin/gateway/shutdown", live_server.port)
    assert status == 401
    status, _ = _post("/admin/gateway/restart", live_server.port)
    assert status == 401

def test_a12_env_gate_off_is_403_with_reason(live_server):
    live_server.stop()
    srv = LiveServer(env_extra={"SABIROUTE_ALLOW_LIFECYCLE": "0"}).start()
    try:
        status, body = _post("/admin/gateway/shutdown", srv.port,
                             headers=_admin_headers())
        assert status == 403, body
        assert "SABIROUTE_ALLOW_LIFECYCLE is not 1" in body
        status, _ = _get("/admin/health", srv.port,
                          headers=_admin_headers())
        assert status == 200
    finally:
        srv.stop()

def test_a12_cidr_excludes_source_is_403_naming_source():
    srv = LiveServer(
        env_extra={"SABIROUTE_LIFECYCLE_ALLOW_CIDRS": "192.0.2.0/24"}).start()
    try:
        status, body = _post("/admin/gateway/shutdown", srv.port,
                             headers=_admin_headers())
        assert status == 403, body
        assert "127.0.0.1" in body
        assert "SABIROUTE_LIFECYCLE_ALLOW_CIDRS" in body
    finally:
        srv.stop()

def test_a12_cidr_includes_source_is_202():
    srv = LiveServer(
        env_extra={"SABIROUTE_LIFECYCLE_ALLOW_CIDRS": "127.0.0.0/8"}).start()
    try:
        status, body = _post("/admin/gateway/restart", srv.port,
                             headers=_admin_headers())
        assert status == 202, body
    finally:
        srv.stop()

def test_a12_capabilities_never_acts(live_server):
    for path in ("/admin/gateway/restart", "/admin/gateway/shutdown"):
        status, _ = _post(path, live_server.port)
        assert status == 401
    status, body = _get("/admin/gateway/capabilities", live_server.port,
                         headers=_admin_headers())
    assert status == 200, body
    payload = json.loads(body)
    assert payload["restart"] is True
    assert payload["shutdown"] is True
    assert payload["reason"] == ""
    status, _ = _get("/admin/health", live_server.port,
                      headers=_admin_headers())
    assert status == 200


def test_a12_capabilities_refusal_names_own_source_only():
    cases = [
        ({"SABIROUTE_ALLOW_LIFECYCLE": "0"},
         "SABIROUTE_ALLOW_LIFECYCLE is not 1"),
        ({"SABIROUTE_LIFECYCLE_ALLOW_CIDRS": "192.0.2.0/24,198.51.100.0/24"},
         "source 127.0.0.1 is outside SABIROUTE_LIFECYCLE_ALLOW_CIDRS"),
    ]
    for env_extra, expect_reason in cases:
        srv = LiveServer(env_extra=env_extra).start()
        try:
            status, body = _get("/admin/gateway/capabilities", srv.port,
                                 headers=_admin_headers())
            assert status == 200, body
            payload = json.loads(body)
            assert payload == {"restart": False, "shutdown": False,
                                "reason": expect_reason}
            assert "198.51.100" not in body
            status, _ = _get("/admin/health", srv.port,
                              headers=_admin_headers())
            assert status == 200
        finally:
            srv.stop()


def test_child_process_imports_this_tree() -> None:
    """The launcher hands the child this checkout, not the venv's install.

    This is the worktree-blindness guard: in a git worktree the venv's editable
    install points at the main checkout, so a child that is only started with
    ``sys.executable`` runs someone else's code and the lifecycle tests above
    stop being evidence about this tree.
    """

    completed = subprocess.run(
        [sys.executable, "-c", "import sabiroute; print(sabiroute.__file__)"],
        cwd=REPO_ROOT,
        env=child_env(),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    loaded = Path(completed.stdout.strip()).resolve()
    assert loaded == (SRC_ROOT / "sabiroute" / "__init__.py").resolve(), loaded
