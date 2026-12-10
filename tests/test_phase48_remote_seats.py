"""Phase 48 (ADR-006): --host refused typed on every seat verb."""

from __future__ import annotations

from pathlib import Path

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.harness.loader import ManifestRegistry
from sabiroute.seat_cli import SeatCliDependencies
from sabiroute.seat_supervisor_cli import (
    SUPERVISOR_VERBS,
    SupervisorCliDependencies,
    run_supervisor_verb,
)


def _deps(tmp_path: Path, enabled: bool = True):
    out: list[str] = []
    seat_deps = SeatCliDependencies(
        settings=HarnessPlaneSettings(enabled=enabled),
        registry=ManifestRegistry([]),
        seat_service=None,  # type: ignore[arg-type]
        telemetry_store=None,  # type: ignore[arg-type]
        state_dir=tmp_path / "state",
        project_dir=tmp_path,
        gateway_url="http://127.0.0.1:9",
    )
    cli = SupervisorCliDependencies(deps=seat_deps, stdout=out.append)
    return cli, out


def test_host_refused_on_every_verb(tmp_path: Path) -> None:
    cli, out = _deps(tmp_path)
    for verb in sorted(SUPERVISOR_VERBS):
        out.clear()
        code = run_supervisor_verb([verb, "--host", "elsewhere"], cli)
        assert code == 2, verb
        assert any("remote_seats_unsupported" in line for line in out), verb


def test_host_refused_even_when_flag_off(tmp_path: Path) -> None:
    cli, out = _deps(tmp_path, enabled=False)
    code = run_supervisor_verb(["ps", "--host=elsewhere"], cli)
    assert code == 2
    assert any("remote_seats_unsupported" in line for line in out)


def test_no_host_flag_in_usage() -> None:
    from sabiroute.seat_cli import SEAT_USAGE

    assert "--host" not in SEAT_USAGE
