"""FS-008 S1 review-r2 remediation: F1, F2, F3, F6.

F1 — orphan adoption keeps a live PID bound to its PTY (§1).
F2 — ``--budget-usd`` / ``--rate-limit`` reach the issued key (§6.3).
F3 — attach creates a real tmux session over a PTY relay; exec attaches
     the caller's terminal and waits with a real sleep (§4.2, §18.12).
F6 — a child-exit monitor feeds the restart policy; the §7 default is
     ``none`` and operator/key-revoked stops never restart.
"""

from __future__ import annotations

import os
import socket
import sys
import time
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from fs008_support import (
    MODEL,
    NOW,
    PROJECT,
    make_harness,
    opencode_manifest,
    up_default,
)

from sabiroute.harness.loader import load_registry
from sabiroute.harness.supervisor import (
    PtySpawner,
    SupervisorRefused,
)
from sabiroute.seat_cli import SeatCliDependencies
from sabiroute.seat_supervisor_cli import (
    SupervisorCliDependencies,
    run_supervisor_verb,
)

STUB = Path(__file__).resolve().parent / "fixtures" / "stub_seat_harness.py"


def _stub_manifest(mode: str):
    return replace(
        opencode_manifest(),
        launch_argv=(sys.executable, str(STUB)),
        launch_env={"STUB_MODE": mode},
    )


def _fake_supervisor_socket(path: Path) -> socket.socket:
    """A ping-answering socket so the CLI sees a live supervisor."""

    import threading

    path.parent.mkdir(parents=True, exist_ok=True)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(4)

    def serve() -> None:
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            with conn:
                try:
                    conn.recv(4096)
                    conn.sendall(b'{"ok": true}\n')
                except OSError:
                    pass

    threading.Thread(target=serve, daemon=True).start()
    return server


def _wait_for(predicate, timeout_s: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


# ---------------------------------------------------------------------------
# F1 — orphan adoption
# ---------------------------------------------------------------------------

def test_orphan_adoption_keeps_live_seat(tmp_path: Path) -> None:
    first = make_harness(tmp_path)
    row = up_default(first)
    # A live PID bound to an existing PTY device: adopted, not killed.
    pty = tmp_path / "fake-pty"
    pty.write_text("")
    first.daemon.store.save_row(
        replace(row, pid=os.getpid(), pty_master_path=str(pty))
    )
    second = make_harness(tmp_path)
    second.daemon.adopt_orphans()
    stored = second.daemon.store.get_row("dev")
    assert stored is not None and stored.status == "up"
    assert second.issuer.revoked == []
    assert "seat.adopted" in [e["kind"] for e in second.daemon.store.events("dev")]


def test_dead_pid_is_still_orphaned(tmp_path: Path) -> None:
    first = make_harness(tmp_path)
    row = up_default(first)
    first.daemon.store.save_row(replace(row, pid=999_999))
    second = make_harness(tmp_path)
    second.daemon.adopt_orphans()
    stored = second.daemon.store.get_row("dev")
    assert stored is not None and stored.status == "orphaned"
    assert second.issuer.revoked == [row.key_id]


# ---------------------------------------------------------------------------
# F2 — budget and rate limit reach the key
# ---------------------------------------------------------------------------

def test_budget_and_rate_limit_reach_the_key(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    row = up_default(h, budget_usd="5.00", rate_limit="60/10")
    budget = h.issuer.budgets[row.key_id]
    limit = h.issuer.limits[row.key_id]
    assert budget.daily_cost_usd == Decimal("5.00")
    assert limit.requests_per_minute == 60
    assert limit.burst_capacity == 10
    assert row.budget_usd == "5.00"
    assert row.rate_limit == "60/10"


def test_invalid_budget_and_rate_limit_are_refused(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    with pytest.raises(SupervisorRefused) as refused:
        up_default(h, budget_usd="not-a-number")
    assert refused.value.code == "invalid_budget"
    with pytest.raises(SupervisorRefused) as refused:
        up_default(h, rate_limit="fast")
    assert refused.value.code == "invalid_rate_limit"
    assert h.issuer.records == {}


# ---------------------------------------------------------------------------
# F3 — attach: tmux session over a real relay; exec attaches the terminal
# ---------------------------------------------------------------------------

def test_attach_creates_tmux_session_with_bridge(tmp_path: Path) -> None:
    calls: list[list[str]] = []
    h = make_harness(tmp_path)
    h.daemon.options.tmux_runner = lambda argv: calls.append(list(argv))
    up_default(h)
    result = h.daemon.attach("dev", tmux_available=True)
    assert result["mode"] == "tmux"
    assert result["session"] == f"sabiroute-{PROJECT}-dev"
    assert calls, "tmux was never invoked"
    command = calls[0]
    assert command[:5] == ["tmux", "new-session", "-d", "-s", f"sabiroute-{PROJECT}-dev"]
    # The pane runs the bridge client, not a bare shell.
    assert command[5:] == [
        sys.executable,
        "-m",
        "sabiroute.seat_supervisor_cli",
        "attach",
        "dev",
        "--bridge",
    ]
    assert h.daemon.store.get_row("dev").attach_tmux_session == result["session"]


def test_attach_relay_bridges_pty(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    h.daemon.options.spawner = PtySpawner()
    up_default(h, manifest=_stub_manifest("echo"))
    try:
        result = h.daemon.attach("dev", tmux_available=False)
        assert result["mode"] == "foreground"
        relay = result["relay"]
        assert relay is not None and Path(relay).exists()
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.settimeout(5.0)
        client.connect(relay)
        try:
            client.sendall(b"ping\n")
            received = b""
            deadline = time.monotonic() + 5.0
            while b"ping" not in received and time.monotonic() < deadline:
                received += client.recv(4096)
            assert b"ping" in received
        finally:
            client.close()
    finally:
        h.daemon.down("dev")
    assert h.daemon.store.get_row("dev").status == "down"


def test_exec_attaches_terminal(tmp_path: Path) -> None:
    # AF_UNIX caps paths at ~104 bytes; pytest tmp dirs are longer, so the
    # whole harness lives under a short /tmp base.
    import tempfile

    base = Path(tempfile.mkdtemp(prefix="sr8-"))
    h = make_harness(base)
    h.daemon.options.spawner = PtySpawner()
    up_default(h, manifest=_stub_manifest("echo"))
    attached: list[tuple[str, bool]] = []
    deps = SeatCliDependencies(
        settings=h.daemon.options.settings,
        registry=load_registry(),
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=base / "state",
        project_dir=base / PROJECT,
        gateway_url="http://127.0.0.1:8000",
        known_models=frozenset({MODEL}),
        now=h.clock.now,
    )
    lines: list[str] = []
    server = _fake_supervisor_socket(h.daemon.socket_path)
    try:
        code = run_supervisor_verb(
            ["exec", "dev", "--ready-timeout", "0.1"],
            SupervisorCliDependencies(
                deps=deps,
                stdout=lines.append,
                tmux_available=False,
                attach_terminal=lambda relay: attached.append(
                    (relay, Path(relay).exists())
                )
                or 0,
            ),
        )
    finally:
        server.close()
        h.daemon.down("dev")
    assert code == 0
    assert attached and attached[0][1] is True
    assert any("attached" in line for line in lines)


# ---------------------------------------------------------------------------
# F6 — the restart policy fires at runtime, and only when opted in
# ---------------------------------------------------------------------------

def test_restart_policy_fires_on_child_exit(tmp_path: Path) -> None:
    scheduled: list[tuple[float, object]] = []
    h = make_harness(
        tmp_path, scheduler=lambda delay, fire: scheduled.append((delay, fire))
    )
    h.daemon.options.spawner = PtySpawner()
    up_default(h, manifest=_stub_manifest("exit7"), restart_policy="on-failure")
    assert _wait_for(
        lambda: h.daemon.store.get_row("dev").status == "waiting_restart"
    ), "the exit monitor never fired"
    row = h.daemon.store.get_row("dev")
    assert row.exit_code == 7
    assert row.restart_count == 1
    assert scheduled and scheduled[0][0] == 30.0


def test_restart_policy_default_none(tmp_path: Path) -> None:
    scheduled: list[tuple[float, object]] = []
    h = make_harness(
        tmp_path, scheduler=lambda delay, fire: scheduled.append((delay, fire))
    )
    h.daemon.options.spawner = PtySpawner()
    up_default(h, manifest=_stub_manifest("exit7"))
    assert _wait_for(
        lambda: h.daemon.store.get_row("dev").status == "down"
    ), "the exit monitor never fired"
    row = h.daemon.store.get_row("dev")
    assert row.exit_code == 7
    assert row.no_restart_reason == "policy_none"
    assert scheduled == []


def test_operator_stop_never_restarts(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    row = up_default(h, restart_policy="on-failure")
    h.daemon.store.save_row(replace(row, no_restart_reason="operator_stop"))
    decision = h.daemon.seat_exit("dev", 0, None)
    assert decision.action == "none"
    assert decision.reason == "operator_stop"


def test_key_revoked_never_restarts(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    row = up_default(h, restart_policy="on-failure")
    binding = h.store.bindings[row.key_id]
    h.store.bindings[row.key_id] = replace(binding, revoked_at=NOW)
    decision = h.daemon.seat_exit("dev", 1, None)
    assert decision.action == "none"
    assert decision.reason == "key_revoked"