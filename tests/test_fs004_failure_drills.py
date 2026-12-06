"""FS-004 acceptance tests for the failure-drill harness.

The drills themselves live in `tests/drills/`; this file asserts the properties
the spec requires of them, so a drill that silently stops observing something
turns red here rather than in the artifact.
"""

from __future__ import annotations

import asyncio

import pytest
from drills.client import DrillClient, DrillMode
from drills.runner import DRILL_COOLDOWN_SECONDS, run_all, run_breaker_drills, run_request_drills
from drills.scenarios import BREAKER_DRILLS, SCENARIOS, fixture_digest

from sabiroute.providers.litellm_client import LiteLLMClientError
from sabiroute.routing.health import HealthRegistry

# --- unit: the breaker state machine -------------------------------------


def test_breaker_trips_at_the_threshold_and_sets_cooldown() -> None:
    health = HealthRegistry(cooldown_seconds=30)
    health.register("primary")
    for _ in range(2):
        health.mark_failure("primary", "server")
    below = health.snapshot()["primary"]
    # Below the threshold the deployment stays unobserved (None), never a
    # premature "true": health is only claimed after a success or a trip.
    assert below["healthy"] is None
    assert below["consecutive_failures"] == 2
    assert health.available("primary") is True

    health.mark_failure("primary", "server")
    snap = health.snapshot()["primary"]
    assert snap["healthy"] is False
    assert snap["available"] is False
    assert snap["cooldown_until"] is not None


def test_half_open_grants_a_fresh_budget_rather_than_retripping() -> None:
    health = HealthRegistry(cooldown_seconds=0)
    health.register("primary")
    for _ in range(3):
        health.mark_failure("primary", "server")

    assert health.available("primary") is True
    snap = health.snapshot()["primary"]
    assert snap["consecutive_failures"] == 0
    assert snap["cooldown_until"] is None


def test_success_clears_cooldown() -> None:
    health = HealthRegistry(cooldown_seconds=30)
    health.register("primary")
    for _ in range(3):
        health.mark_failure("primary", "server")
    health.mark_success("primary")
    snap = health.snapshot()["primary"]
    assert snap["healthy"] is True
    assert snap["cooldown_until"] is None


# --- unit: retry classification, incl. 401/403 as today's behaviour ------

def test_401_and_403_are_retryable_today() -> None:
    """Measured, not judged: the spec records today's set rather than endorsing it."""
    from sabiroute.api.completions import RETRYABLE_STATUS_CODES

    assert {401, 403, 429} <= RETRYABLE_STATUS_CODES


# --- integration: every matrix scenario runs and terminates --------------


def test_every_matrix_scenario_produces_a_result() -> None:
    results = run_request_drills()
    assert {r["scenario"] for r in results} == {s["id"] for s in SCENARIOS}
    for result in results:
        assert result["verdict"] in {"pass", "fail", "unknown", "observed"}
        assert result["attempts_per_request"] >= 1


def test_no_request_drill_fails() -> None:
    """A failed verdict is a product finding, not a flake: keep the suite honest."""
    failed = [r["scenario"] for r in run_request_drills() if r["verdict"] == "fail"]
    assert failed == []


def test_exhaustion_reaches_a_terminal_error() -> None:
    result = next(r for r in run_request_drills() if r["scenario"] == "exhaustion")
    assert result["http_status"] >= 500
    assert len(result["deployments_attempted"]) > 1
    assert result["terminal_class"] is not None


def test_slow_first_token_breaches_the_deadline_and_says_so() -> None:
    """The row claims deadline behaviour measured, so a breach must be observed.

    A delay shorter than the deadline would return 200 and prove nothing: the
    scenario breaches a 0.05s deadline with a 0.4s delay.
    """
    result = next(
        r for r in run_request_drills() if r["scenario"] == "slow_first_token"
    )
    assert result["http_status"] == 503
    assert result["terminal_class"] == "deadline_exceeded"
    assert result["verdict"] == "pass"


def test_interrupted_stream_reports_an_error_rather_than_a_clean_answer() -> None:
    result = next(
        r for r in run_request_drills() if r["scenario"] == "interrupted_stream"
    )
    assert result["stream_reported_error"] is True
    assert "error" in (result["stream_body_tail"] or "")


# --- reproducibility -----------------------------------------------------


def test_second_run_produces_identical_verdicts() -> None:
    first = run_all()
    second = run_all()

    def shape(doc: dict) -> list:
        return [(s["scenario"], s["verdict"]) for s in doc["scenarios"]] + [
            (b["scenario"], b["verdict"]) for b in doc["breaker"]
        ]

    assert shape(first) == shape(second)
    assert first["fixture_sha256"] == second["fixture_sha256"] == fixture_digest()


def test_drill_client_records_every_call() -> None:
    """Drive a real scripted call and assert it was recorded, not a fresh client's silence."""

    class _Decision:
        deployment = "primary"

    client = DrillClient(script={"primary": [DrillMode(kind="status", status=500)]})
    with pytest.raises(LiteLLMClientError):
        asyncio.run(client.chat_completion(_Decision(), []))

    assert client.calls == ["primary"]


# --- the published artifact runs ----------------------------------------


def test_drill_cli_runs_end_to_end(tmp_path) -> None:
    """The CLI is the artifact the spec publishes, so it gets executed.

    This crashed on its first real invocation (``No module named 'tests'``)
    and nothing in the suite noticed, because no test ran it.
    """
    import json
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    out = tmp_path / "drill.json"
    markdown = tmp_path / "drill.md"

    completed = subprocess.run(
        [
            sys.executable,
            str(root / "scripts" / "phase25_failure_drills.py"),
            "--json",
            str(out),
            "--markdown",
            str(markdown),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert completed.returncode == 0, completed.stderr
    assert f"{len(SCENARIOS)} request scenarios" in completed.stdout

    payload = json.loads(out.read_text())
    assert len(payload["scenarios"]) == len(SCENARIOS)
    assert len(payload["breaker"]) == len(BREAKER_DRILLS)
    assert payload["fixture_sha256"] == fixture_digest()
    # Goal 3 names these; the seed is present and explained, not dropped.
    assert payload["machine"]
    assert payload["config"]
    assert payload["seed_note"]
    assert markdown.read_text().startswith("# Failure-drill results")


def test_cooldown_substitution_shortens_the_shipped_value() -> None:
    """The report must disclose the substituted cooldown; this pins the value."""
    assert DRILL_COOLDOWN_SECONDS < 30
    assert len(BREAKER_DRILLS) == 3
    assert all(b["verdict"] == "pass" for b in run_breaker_drills())
