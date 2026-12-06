"""TBR-05 — the fleet product is accepted as a boundary, not absorbed."""

from __future__ import annotations

import sabiroute.gateway as gateway
import sabiroute.main as main


def test_gateway_exposes_no_fleet_supervisor_or_conductor() -> None:
    for symbol in ("conductor", "fleet", "seat_supervisor", "cloud_agents"):
        assert not hasattr(gateway, symbol)


def test_cli_has_no_fleet_command() -> None:
    assert "fleet" not in main.CLI_USAGE
