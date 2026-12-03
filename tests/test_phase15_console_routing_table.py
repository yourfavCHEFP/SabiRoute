"""Behavioural coverage for the Phase 15 routing table.

The table is rendered by ``web/dashboard/dashboard.js``, a closed IIFE with no
test seam. Rather than model a DOM in Python, this suite drives the shipped
bundle in headless Chrome through ``scripts/phase15_console_table_probe.mjs``,
which serves the real static files and answers the admin endpoints from in-page
fixtures. Every assertion therefore runs against the DOM the browser actually
built, not against the source text.

Skips when Node or Chrome is unavailable; both are optional on CI runners.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "scripts" / "phase15_console_table_probe.mjs"


def _run(scenario: str) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    if not PROBE.exists():
        pytest.fail(f"probe missing: {PROBE}")
    proc = subprocess.run(
        [node, str(PROBE), "--scenario", scenario, "--root", str(ROOT)],
        capture_output=True,
        text=True,
        timeout=180,
    )
    if proc.returncode == 2 and "SKIP" in proc.stderr:
        pytest.skip(proc.stderr.strip())
    if proc.returncode != 0:
        pytest.fail(
            f"probe failed for scenario {scenario!r} (exit {proc.returncode})\n"
            f"--- stdout ---\n{proc.stdout[-4000:]}\n--- stderr ---\n{proc.stderr[-2000:]}"
        )
    return json.loads(proc.stdout)


@pytest.fixture(scope="module")
def default_run() -> dict:
    return _run("default")


def _assert_check(result: dict, check_id: str) -> None:
    for check in result.get("checks", []):
        if check["id"] == check_id:
            assert check["ok"], f"{check_id}: {check['detail']}"
            return
    pytest.fail(f"probe did not report check {check_id!r}")


# --------------------------------------------------------------------------
# The fixture set renders four deployments:
#   beta/down    healthy=false            -> down
#   gamma/held   healthy=false + cooldown -> held (cooldown wins)
#   delta/cold   observed=false           -> unknown
#   alpha/up     healthy=true             -> up
# --------------------------------------------------------------------------


def test_probe_reports_checks(default_run: dict) -> None:
    assert default_run["scenario"] == "default"
    assert len(default_run["checks"]) >= 12


def test_column_order(default_run: dict) -> None:
    _assert_check(default_run, "column-order")


def test_one_row_per_deployment(default_run: dict) -> None:
    _assert_check(default_run, "one-row-per-deployment")
    assert len(default_run["rows"]) == 4


def test_state_up(default_run: dict) -> None:
    _assert_check(default_run, "state-up")


def test_state_down(default_run: dict) -> None:
    _assert_check(default_run, "state-down")


def test_cooldown_precedence(default_run: dict) -> None:
    _assert_check(default_run, "cooldown-beats-unavailable")


def test_unobserved_is_unknown(default_run: dict) -> None:
    _assert_check(default_run, "unobserved-is-unknown")


def test_latency_is_joined_by_route(default_run: dict) -> None:
    _assert_check(default_run, "latency-joined")
    _assert_check(default_run, "latency-joined-second")


def test_unmeasured_renders_em_dash_not_zero(default_run: dict) -> None:
    _assert_check(default_run, "unknown-is-em-dash-not-zero")


def test_severity_then_name_ordering(default_run: dict) -> None:
    _assert_check(default_run, "severity-order")


def test_hold_seconds_from_cooldown(default_run: dict) -> None:
    _assert_check(default_run, "hold-seconds")


def test_health_counters_render(default_run: dict) -> None:
    _assert_check(default_run, "up-counters")


def test_empty_ledger_states_itself() -> None:
    result = _run("empty")
    _assert_check(result, "empty-state")
    _assert_check(result, "empty-no-table")


def test_filter_narrows_the_table() -> None:
    result = _run("filter")
    _assert_check(result, "filter-narrows")
