"""FS-008 S1 §17: the seat supervisor lifecycle table (15 tests) plus the
dispatch-required up-failure rollback path.

Every test runs against the injected doubles in ``fs008_support`` — fixed
clock, scripted spawner, in-memory store — except the two that prove the
real ``PtySpawner`` against ``tests/fixtures/stub_seat_harness.py``.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from fs008_support import (
    MODEL,
    NOW,
    PROJECT,
    Harness,
    make_harness,
    opencode_manifest,
    up_default,
)

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.harness.loader import load_registry
from sabiroute.harness.supervisor import (
    DEGRADED_PREFIX,
    FakeSpawnHandle,
    acquire_lock,
    ready_state,
)
from sabiroute.harness.telemetry import SeatEventRecord
from sabiroute.seat_cli import SeatCliDependencies, run
from sabiroute.seat_supervisor_cli import (
    SupervisorCliDependencies,
    run_supervisor_verb,
)

STUB = Path(__file__).resolve().parent / "fixtures" / "stub_seat_harness.py"


def kinds(h: Harness, name: str) -> list[str]:
    return [event["kind"] for event in h.daemon.store.events(name)]


# ---------------------------------------------------------------------------
# §17 Lifecycle row 1: up spawns a PTY and records the row
# ---------------------------------------------------------------------------

def test_up_spawns_pty_and_records_row(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    row = up_default(h)
    handle = h.spawner.handles[0]
    assert row.status == "up"
    assert row.pid == handle.pid
    assert row.pty_master_path == handle.master_path
    assert row.started_at == NOW
    assert row.ready_state == "unknown"
    assert row.key_id is not None and row.key_id in h.issuer.records
    assert h.store.seats[row.seat_id].project_id == PROJECT
    assert kinds(h, "dev") == ["seat.started"]
    spawn = h.spawner.spawned[0]
    assert spawn["argv"] == ["opencode"]
    assert spawn["cwd"] == str((tmp_path / PROJECT).resolve())


# ---------------------------------------------------------------------------
# §17 row 2: a second up for the same name is refused
# ---------------------------------------------------------------------------

def test_up_refuses_existing_seat_name(tmp_path: Path) -> None:
    from sabiroute.harness.supervisor import SupervisorRefused

    h = make_harness(tmp_path)
    up_default(h)
    with pytest.raises(SupervisorRefused) as refused:
        up_default(h)
    assert refused.value.code == "seat_exists"
    assert len(h.spawner.handles) == 1


# ---------------------------------------------------------------------------
# §17 row 3: down SIGTERMs the process group, revokes the key, journals
# ---------------------------------------------------------------------------

def test_down_terminates_process_group_and_revokes_key(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    row = up_default(h)
    handle = h.spawner.handles[0]
    closed = h.daemon.down("dev")
    assert handle.terminated
    assert handle.terminate_calls == [10.0]
    assert h.issuer.revoked == [row.key_id]
    assert closed.status == "down"
    # A scripted handle reports nothing; an operator down records SIGTERM.
    assert closed.terminating_signal == int(signal.SIGTERM)
    assert closed.stopped_at == NOW
    assert closed.no_restart_reason == "operator_stop"
    assert "seat.stopped" in kinds(h, "dev")
    assert not Path(row.seat_home).exists()


# ---------------------------------------------------------------------------
# §17 row 4: down --all stops every seat AND the supervisor
# ---------------------------------------------------------------------------

def test_down_all_stops_supervisor(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    assert h.daemon.start() == "acquired"
    up_default(h, "dev")
    up_default(h, "tools")
    assert h.daemon.lock_path.exists()
    count = h.daemon.down_all()
    assert count == 2
    rows = h.daemon.store.list_rows(PROJECT)
    assert all(row.status == "down" for row in rows)
    assert not h.daemon.lock_path.exists()
    exits = [
        event
        for event in h.daemon.store.events("_supervisor")
        if event["kind"] == "supervisor.exit"
    ]
    assert exits and exits[-1]["detail"] == "down --all"


# ---------------------------------------------------------------------------
# §17 row 5: restart issues a fresh key each time (D-12)
# ---------------------------------------------------------------------------

def test_restart_fresh_key_each_time(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    first = up_default(h)
    key_one = first.key_id
    restarted = h.daemon.restart("dev")
    assert key_one in h.issuer.revoked
    assert restarted.key_id != key_one
    assert restarted.key_id in h.issuer.records
    assert restarted.status == "up"
    # opencode declares no resume: a fresh start bumps the counter (§18.8).
    assert restarted.restart_count == 1
    assert "seat restarted fresh after crash" in kinds(h, "dev")
    assert len(h.spawner.handles) == 2


# ---------------------------------------------------------------------------
# §17 row 6: one supervisor per project — lock plus socket probe
# ---------------------------------------------------------------------------

def test_supervisor_lock_single_instance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sabiroute.harness.supervisor as supervisor_module

    h = make_harness(tmp_path)
    h.daemon.root.mkdir(parents=True, exist_ok=True)
    h.daemon.lock_path.write_text(
        json.dumps(
            {
                "pid": os.getpid(),
                "started_at": NOW.isoformat(),
                "socket": str(h.daemon.socket_path),
            }
        )
    )
    monkeypatch.setattr(
        supervisor_module, "socket_probes", lambda path, timeout=1.0: True
    )
    outcome, info = acquire_lock(
        h.daemon.lock_path, h.daemon.socket_path, now=h.clock.now
    )
    assert outcome == "connected"
    assert info.pid == os.getpid()
    # The live owner's lock is untouched — no second daemon starts.
    assert json.loads(h.daemon.lock_path.read_text())["pid"] == os.getpid()
    assert len(h.spawner.handles) == 0


# ---------------------------------------------------------------------------
# §17 row 7: a stale lock (dead PID) is reclaimed and journaled
# ---------------------------------------------------------------------------

def test_stale_lock_reclaimed(tmp_path: Path) -> None:
    corpse = subprocess.Popen([sys.executable, "-c", ""])
    corpse.wait()
    h = make_harness(tmp_path)
    h.daemon.root.mkdir(parents=True, exist_ok=True)
    h.daemon.lock_path.write_text(
        json.dumps(
            {
                "pid": corpse.pid,
                "started_at": NOW.isoformat(),
                "socket": str(h.daemon.socket_path),
            }
        )
    )
    assert h.daemon.start() == "acquired"
    assert json.loads(h.daemon.lock_path.read_text())["pid"] == os.getpid()
    stale = [
        event
        for event in h.daemon.store.events("_supervisor")
        if event["kind"] == "supervisor.stale_lock"
    ]
    assert stale and f"pid={corpse.pid}" in stale[0]["detail"]


# ---------------------------------------------------------------------------
# §17 row 8: the supervisor exits 60 s after the last seat stops
# ---------------------------------------------------------------------------

def test_supervisor_idle_exit_60s(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    h.daemon.start()
    up_default(h)
    h.daemon.down("dev")
    h.clock.advance(59)
    assert h.daemon.idle_check() is False
    assert h.daemon.lock_path.exists()
    h.clock.advance(2)
    assert h.daemon.idle_check() is True
    assert not h.daemon.lock_path.exists()
    exits = [
        event
        for event in h.daemon.store.events("_supervisor")
        if event["kind"] == "supervisor.exit"
    ]
    assert exits and exits[-1]["detail"] == "idle exit"


# ---------------------------------------------------------------------------
# §17 row 9: a crashed supervisor's seats are orphaned and keys revoked
# ---------------------------------------------------------------------------

def test_supervisor_crash_orphans_and_revokes(tmp_path: Path) -> None:
    first = make_harness(tmp_path)
    row = up_default(first)
    # A "new" supervisor process over the same state: no in-process handles.
    second = make_harness(tmp_path)
    second.daemon.adopt_orphans()
    stored = second.daemon.store.get_row("dev")
    assert stored is not None and stored.status == "orphaned"
    assert second.issuer.revoked == [row.key_id]
    assert "seat.orphaned" in kinds(second, "dev")


# ---------------------------------------------------------------------------
# §17 row 10: degraded mode — ps/logs read the store, up refuses
# ---------------------------------------------------------------------------

def _cli_deps(h: Harness, tmp_path: Path) -> SeatCliDependencies:
    return SeatCliDependencies(
        settings=HarnessPlaneSettings(enabled=True, registry_paths=[]),
        registry=load_registry(),
        seat_service=h.service,
        telemetry_store=h.telemetry,
        state_dir=tmp_path / "state",
        project_dir=tmp_path / PROJECT,
        gateway_url="http://127.0.0.1:8000",
        known_models=frozenset({MODEL}),
        now=h.clock.now,
    )


def test_degraded_mode_ps_and_logs(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    h = make_harness(tmp_path)
    row = up_default(h)
    home = Path(row.seat_home)
    home.mkdir(parents=True, exist_ok=True)
    (home / "pty.log").write_text("booting\nlistening\n")
    deps = _cli_deps(h, tmp_path)

    # ps: degraded direct operation, exit 3 with the prefix.
    code = run(["ps"], deps=deps)
    captured = capsys.readouterr()
    assert code == 3
    assert captured.out.startswith(DEGRADED_PREFIX)
    assert "dev" in captured.out

    # logs: same degraded contract, content from the pty log.
    code = run(["logs", "dev"], deps=deps)
    captured = capsys.readouterr()
    assert code == 3
    assert DEGRADED_PREFIX in captured.out
    assert "listening" in captured.out

    # up: needs live process ownership — a typed refusal, never a spawn.
    lines: list[str] = []
    code = run_supervisor_verb(
        ["up", "x", "--manifest", "opencode", "--model", MODEL],
        SupervisorCliDependencies(deps=deps, stdout=lines.append),
    )
    assert code == 2
    assert any("supervisor_unavailable" in line for line in lines)
    assert len(h.spawner.handles) == 1


def test_ps_summary_and_json_counts(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    # Tier 1 (SC-T1-03): "how many seats?" answers in text and JSON.
    from sabiroute.seat_supervisor_cli import ps_summary

    assert ps_summary([]) == {"total": 0, "by_state": {}, "needs_you": 0}
    assert ps_summary([{"state": "up"}, {"state": "up"}, {"state": "down"}]) == {
        "total": 3,
        "by_state": {"down": 1, "up": 2},
        "needs_you": 0,
    }
    h = make_harness(tmp_path)
    up_default(h)
    deps = _cli_deps(h, tmp_path)
    code = run(["ps", "--json"], deps=deps)
    captured = capsys.readouterr()
    assert code == 3
    payload = json.loads(captured.out.split("\n", 1)[1])
    assert payload["summary"]["total"] == 1
    assert payload["seats"][0]["name"] == "dev"
    assert "virtual_model" in payload["seats"][0]
    assert "uptime_s" in payload["seats"][0]


def test_readonly_bootstrap_needs_no_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Tier 1 (SC-T1-03): ps/logs bootstrap must not demand DATABASE_URL;
    # verbs that issue keys still must.
    from sabiroute.seat_cli import CliError, _bootstrap_supervisor_deps

    monkeypatch.delenv("DATABASE_URL", raising=False)
    empty = tmp_path / "empty.yaml"
    empty.write_text(
        "model_list:\n"
        "  - model_name: test-model\n"
        "    litellm_params:\n"
        "      model: openai/gpt-4o-mini\n"
        "harness_plane:\n  enabled: true\n",
        encoding="utf-8",
    )
    deps = _bootstrap_supervisor_deps(
        ["ps", "--config", str(empty), "--state-dir", str(tmp_path / "state")]
    )
    assert deps.settings.enabled is True
    with pytest.raises(CliError) as refused:
        _bootstrap_supervisor_deps(
            ["up", "x", "--config", str(empty), "--state-dir", str(tmp_path / "state")]
        )
    assert refused.value.code == "database_url_required"


# ---------------------------------------------------------------------------
# §17 row 11: attach names a tmux session after the seat
# ---------------------------------------------------------------------------

def test_attach_tmux_session_named(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h)
    result = h.daemon.attach("dev", tmux_available=True)
    assert result["mode"] == "tmux"
    assert result["session"] == f"sabiroute-{PROJECT}-dev"
    stored = h.daemon.store.get_row("dev")
    assert stored.attach_tmux_session == f"sabiroute-{PROJECT}-dev"
    assert stored.status == "up"


# ---------------------------------------------------------------------------
# §17 row 12: without tmux, attach degrades to foreground and stays up
# ---------------------------------------------------------------------------

def test_attach_fallback_without_tmux(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h)
    result = h.daemon.attach("dev", tmux_available=False)
    assert result["mode"] == "foreground"
    assert result["session"] is None
    assert "Ctrl-" in result["detail"]
    assert h.daemon.store.get_row("dev").status == "up"


# ---------------------------------------------------------------------------
# §17 row 13: ready states come from telemetry evidence only (§5)
# ---------------------------------------------------------------------------

def test_ready_states_from_telemetry() -> None:
    from sabiroute.harness.telemetry import InMemoryTelemetryStore

    def state(events: list[SeatEventRecord], *, alive: bool = True) -> str:
        store = InMemoryTelemetryStore()
        for event in events:
            store.record_event(event)
        return ready_state(
            "seat-1",
            store,
            now=NOW,
            idle_after_seconds=30,
            blocked_after_refusals=3,
            process_alive=alive,
        )

    # No evidence at all: never a claim.
    assert state([]) == "unknown"
    # In-flight start: working.
    assert (
        state(
            [
                SeatEventRecord(
                    seat_id="seat-1", at=NOW, kind="request.started", request_id="r1"
                )
            ]
        )
        == "working"
    )
    # Last outcome long past the idle window: idle.
    old = NOW.replace(hour=NOW.hour - 1)
    assert (
        state(
            [
                SeatEventRecord(
                    seat_id="seat-1", at=old, kind="request.started", request_id="r1"
                ),
                SeatEventRecord(
                    seat_id="seat-1", at=old, kind="usage.recorded", request_id="r1"
                ),
            ]
        )
        == "idle"
    )
    # Three consecutive refusals: blocked.
    refusals = [
        SeatEventRecord(
            seat_id="seat-1", at=NOW, kind="request.refused", request_id=f"r{i}"
        )
        for i in range(3)
    ]
    assert state(refusals) == "blocked"
    # Dead process: degraded regardless of telemetry.
    assert state(refusals, alive=False) == "degraded"


# ---------------------------------------------------------------------------
# §17 row 14: resume-supported restarts vs fresh starts (§18.8)
# ---------------------------------------------------------------------------

def test_resume_supported_vs_fresh(tmp_path: Path) -> None:
    resumable = replace(
        opencode_manifest(),
        resume={
            "kind": "session",
            "harness_version": "2.4.5",
            "protocols_tested": ("openai_chat",),
        },
    )

    # Resume path: declared resume + intact journal + unrevoked key.
    h = make_harness(tmp_path)
    h.daemon._manifest_for = lambda row: resumable  # type: ignore[method-assign]
    first = up_default(h)
    resumed = h.daemon.restart("dev")
    assert "seat.resumed" in kinds(h, "dev")
    assert resumed.restart_count == first.restart_count
    assert first.key_id not in h.issuer.revoked or resumed.key_id != first.key_id

    # Fresh path: opencode declares no resume — a counted fresh start.
    h2 = make_harness(tmp_path / "fresh")
    first2 = up_default(h2)
    fresh = h2.daemon.restart("dev")
    assert "seat restarted fresh after crash" in kinds(h2, "dev")
    assert fresh.restart_count == first2.restart_count + 1
    assert first2.key_id in h2.issuer.revoked
    assert fresh.key_id != first2.key_id


# ---------------------------------------------------------------------------
# §17 row 15: exit code and terminating signal are captured
# ---------------------------------------------------------------------------

def test_exit_code_and_signal_captured(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    # §7: restarts are opt-in, so the decision test opts in.
    up_default(h, restart_policy="on-failure")
    decision = h.daemon.seat_exit("dev", 137, None)
    assert decision.action == "restart"
    assert decision.delay_s == 30.0
    stored = h.daemon.store.get_row("dev")
    assert stored.status == "waiting_restart"
    assert stored.exit_code == 137
    assert stored.restart_count == 1

    # A handle reporting only a signal records the signal, not a code.
    h2 = make_harness(tmp_path / "sig")
    up_default(h2)
    h2.daemon.handles["dev"] = FakeSpawnHandle(
        4321, "/dev/pts/9", terminating_signal=9, output=""
    )
    closed = h2.daemon.down("dev")
    assert closed.exit_code is None
    assert closed.terminating_signal == 9

    # The stub fixture proves real teardown: SIGTERM ends the process group.
    h3 = make_harness(tmp_path / "real")
    from sabiroute.harness.supervisor import PtySpawner

    h3.daemon.options.spawner = PtySpawner()
    real_manifest = replace(
        opencode_manifest(),
        launch_argv=(sys.executable, str(STUB)),
    )
    row = up_default(h3, manifest=real_manifest)
    assert row.status == "up"
    closed = h3.daemon.down("dev")
    assert closed.terminating_signal == int(signal.SIGTERM)
    assert closed.status == "down"


# ---------------------------------------------------------------------------
# Dispatch addition: an up failure rolls back and revokes the issued key
# ---------------------------------------------------------------------------

def test_up_failure_rolls_back_and_revokes(tmp_path: Path) -> None:
    from sabiroute.harness.supervisor import SupervisorRefused

    h = make_harness(tmp_path)
    h.spawner.fail_with = OSError("spawn exploded")
    with pytest.raises(SupervisorRefused) as refused:
        up_default(h)
    assert refused.value.code == "spawn_failed"
    assert "rolled back" in refused.value.message
    # The key issued before the spawn is revoked; nothing live is recorded.
    assert len(h.issuer.records) == 1
    assert h.issuer.revoked == list(h.issuer.records)
    assert h.daemon.store.list_rows(PROJECT) == []
    assert h.daemon.handles == {}