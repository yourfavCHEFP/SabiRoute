"""FS-016 S1: terminal provider + ``sabicrew terminal open`` verb.

Provider-level: honest refusals (stopped seat, missing relay), exit
codes 0/3/2. Verb-level: unknown seat refused by name with candidates,
stopped seat refused, usage refused — all via injected fakes, no tmux.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from fs008_support import MODEL, PROJECT, Harness, make_harness, up_default

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.harness.loader import load_registry
from sabiroute.harness.terminal import SeatTerminal, TmuxProvider
from sabiroute.seat_cli import SeatCliDependencies
from sabiroute.seat_supervisor_cli import SupervisorCliDependencies, run_supervisor_verb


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


def _fake_runner(calls: list[list[str]]):
    def run(argv, **kwargs):  # noqa: ANN001
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    return run


def test_provider_opens_running_seat_and_refuses_stopped() -> None:
    calls: list[list[str]] = []
    provider = TmuxProvider(runner=_fake_runner(calls))  # type: ignore[arg-type]
    result = provider.open(
        [
            SeatTerminal("dev", "/tmp/dev.sock", "/tmp", "up"),
            SeatTerminal("old", None, "/tmp", "down"),
            SeatTerminal("bare", None, "/tmp", "up"),
        ]
    )
    assert result.exit_code == 3
    assert result.opened == ["dev"]
    reasons = {r["name"]: r["reason"] for r in result.refused}
    assert reasons["old"] == "state=down"
    assert reasons["bare"] == "no relay"


def test_provider_none_opened_exit_2() -> None:
    calls: list[list[str]] = []
    provider = TmuxProvider(runner=_fake_runner(calls))  # type: ignore[arg-type]
    result = provider.open([SeatTerminal("old", None, "/tmp", "down")])
    assert result.exit_code == 2
    assert result.opened == []
    assert calls == []


def test_terminal_open_unknown_seat_refuses_with_candidates(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    up_default(h, name="dev")
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    code = run_supervisor_verb(["terminal", "open", "ghost"], cli)
    assert code == 2
    assert any("ghost" in line and "dev" in line for line in lines)


def test_terminal_open_usage_refused(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    lines: list[str] = []
    cli = SupervisorCliDependencies(
        deps=_cli_deps(h, tmp_path), stdout=lines.append, daemon=h.daemon
    )
    assert run_supervisor_verb(["terminal"], cli) == 64
    assert run_supervisor_verb(["terminal", "open"], cli) == 64
    assert any("usage" in line for line in lines)
