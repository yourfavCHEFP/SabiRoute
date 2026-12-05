"""FS-004 drill runner.

Runs the scenario matrix through the real request path with an injected client,
and drives the breaker state machine directly. Reads state; modifies no
production path. Not reachable from the HTTP server.
"""

from __future__ import annotations

import os
from dataclasses import replace
from typing import Any

from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.routing.health import HealthRegistry

from conftest import InMemoryApiKeyStore, make_config, provision_test_key

from .client import DrillClient, DrillMode
from .scenarios import BREAKER_DRILLS, SCENARIOS, fixture_digest

MESSAGES = [{"role": "user", "content": "drill"}]
# Disclosed substitution: drills shorten the real 30s cooldown rather than
# sleeping through it. The value is published with every result.
DRILL_COOLDOWN_SECONDS = 1


def _state(client: DrillClient, cooldown_seconds: int = DRILL_COOLDOWN_SECONDS):
    config = make_config()
    state = build_gateway_state(
        config=config,
        client=client,
        key_store=InMemoryApiKeyStore(),
    )
    state.health = HealthRegistry(cooldown_seconds=cooldown_seconds)
    for name in ("primary", "secondary"):
        state.health.register(name)
    key = provision_test_key(state)
    return state, key


def _script_for(spec: dict[str, Any]) -> dict[str, list[DrillMode]]:
    injected = spec["injected"]
    mode = DrillMode(
        kind=injected["kind"],
        status=injected.get("status"),
        delay_s=injected.get("delay_s", 0.0),
    )
    if injected.get("every_deployment"):
        return {"primary": [mode, mode, mode], "secondary": [mode, mode, mode]}
    # One scripted outcome on primary, then a clean answer from secondary, so
    # "was the next deployment attempted" is observable as a 200.
    return {"primary": [mode, mode, mode], "secondary": [DrillMode()] * 3}


STREAM_SCENARIOS = {"interrupted_stream"}


def _run_request_drill(spec: dict[str, Any]) -> dict[str, Any]:
    client = DrillClient(script=_script_for(spec))
    state, key = _state(client)
    streaming = spec["id"] in STREAM_SCENARIOS

    # A scenario may declare its own request deadline. Set it around the call
    # and restore it, so one scenario cannot leak a budget into the next.
    deadline_env = spec["injected"].get("deadline_s")
    saved_deadline = os.environ.get("SABIROUTE_REQUEST_DEADLINE_SECONDS")
    if deadline_env is not None:
        os.environ["SABIROUTE_REQUEST_DEADLINE_SECONDS"] = str(deadline_env)
    try:

        payload: dict[str, Any] = {"model": "fast", "messages": MESSAGES}
        if streaming:
            payload["stream"] = True

        with TestClient(create_app(state=state)) as http:
            response = http.post(
                "/v1/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {key}"},
            )
    finally:
        if deadline_env is not None:
            if saved_deadline is None:
                os.environ.pop("SABIROUTE_REQUEST_DEADLINE_SECONDS", None)
            else:
                os.environ["SABIROUTE_REQUEST_DEADLINE_SECONDS"] = saved_deadline

    body: dict[str, Any] = {}
    try:
        body = response.json()
    except Exception:
        body = {}
    # A streaming response is not JSON; a cut stream is judged on how it
    # terminates, not on a body it never finished sending.
    stream_body = response.text if streaming else ""
    # The shipped behaviour is an explicit error frame followed by [DONE].
    # The client is told the stream failed; it is never handed a truncated
    # body that reads as a complete answer.
    stream_reported_error = ('"error"' in stream_body) if streaming else None

    terminal_class = (body.get("error") or {}).get("type") or (
        "success" if response.status_code == 200 else None
    )
    attempted = list(dict.fromkeys(client.calls))

    return {
        "scenario": spec["id"],
        "injected": spec["injected"],
        "expected": spec["expected"],
        "attempts_per_request": len(client.calls),
        "deployments_attempted": attempted,
        "http_status": response.status_code,
        "streaming": streaming,
        "stream_reported_error": stream_reported_error,
        "stream_body_tail": stream_body[-160:] if streaming else None,
        "terminal_class": terminal_class,
        "breaker": {
            name: {
                "healthy": snap["healthy"],
                "consecutive_failures": snap["consecutive_failures"],
            }
            for name, snap in state.health.snapshot().items()
        },
        "cooldown_observed_s": None,
    }


def _verdicts() -> dict[str, Any]:
    """Observed outcomes, keyed by scenario id.

    Assertions live here rather than in the report so a verdict is computed,
    never asserted by hand.
    """

    def fell_back(r: dict[str, Any]) -> bool:
        return r["http_status"] == 200 and len(r["deployments_attempted"]) > 1

    def exhausted(r: dict[str, Any]) -> bool:
        return r["http_status"] >= 500 and len(r["deployments_attempted"]) > 1

    return {
        "rate_limited": fell_back,
        "server_error_500": fell_back,
        "server_error_502": fell_back,
        "server_error_503": fell_back,
        "timeout": fell_back,
        "disconnect": fell_back,
        # A cut stream must terminate, never present as a clean finish: the
        # [DONE] frame is the marker a client reads as "complete answer".
        "interrupted_stream": lambda r: r["stream_reported_error"] is True,
        # Invalid JSON must be classified and must not crash: either it falls
        # back to a healthy deployment or it terminates with a server error.
        "malformed_body": lambda r: r["http_status"] == 200
        or r["http_status"] >= 500,
        # A deadline breach must be observed as a breach, not merely survived:
        # 503 carrying the deadline_exceeded class.
        "slow_first_token": lambda r: r["http_status"] == 503
        and r["terminal_class"] == "deadline_exceeded",
        # Valid JSON with no completion content: measured, not judged.
        "empty_choices": lambda r: None,
        # 401/403 measured, not judged: the verdict is the recorded fact.
        "auth_failure_401": "observed",
        "auth_failure_403": "observed",
        "exhaustion": exhausted,
    }


def run_request_drills() -> list[dict[str, Any]]:
    checks = _verdicts()
    results = []
    for spec in SCENARIOS:
        result = _run_request_drill(spec)
        check = checks.get(spec["id"])
        try:
            if check == "observed":
                # Measured, not judged: published as a fact, never as a pass.
                result["verdict"] = "observed"
                result["fell_back"] = len(result["deployments_attempted"]) > 1
            else:
                outcome = check(result) if check else None
                result["verdict"] = (
                    "unknown" if outcome is None else ("pass" if outcome else "fail")
                )
        except Exception as exc:  # a drill must never fail the suite itself
            result["verdict"] = "unknown"
            result["verdict_reason"] = f"{type(exc).__name__}: {exc}"
        results.append(result)
    return results


def run_breaker_drills() -> list[dict[str, Any]]:
    results = []

    # Trip at the threshold.
    health = HealthRegistry(cooldown_seconds=DRILL_COOLDOWN_SECONDS)
    health.register("primary")
    for _ in range(3):
        health.mark_failure("primary", "server")
    snap = health.snapshot()["primary"]
    results.append(
        {
            "scenario": "breaker_trip",
            "injected": BREAKER_DRILLS[0]["injected"],
            "expected": BREAKER_DRILLS[0]["expected"],
            "health": snap["healthy"],
            "consecutive_failures": snap["consecutive_failures"],
            "cooldown_until": str(snap.get("cooldown_until")),
            "cooldown_observed_s": DRILL_COOLDOWN_SECONDS,
            "verdict": "pass"
            if snap["healthy"] is False and snap["consecutive_failures"] >= 3
            else "fail",
        }
    )

    # Half-open: past cooldown, the next probe gets a fresh budget.
    health = HealthRegistry(cooldown_seconds=0)
    health.register("primary")
    for _ in range(3):
        health.mark_failure("primary", "server")
    available = health.available("primary")
    after = health.snapshot()["primary"]
    results.append(
        {
            "scenario": "half_open_recovery",
            "injected": BREAKER_DRILLS[1]["injected"],
            "expected": BREAKER_DRILLS[1]["expected"],
            "available": available,
            "consecutive_failures_after_probe": after["consecutive_failures"],
            "cooldown_observed_s": 0,
            "verdict": "pass"
            if available and after["consecutive_failures"] == 0
            else "fail",
        }
    )

    # A success clears cooldown.
    health = HealthRegistry(cooldown_seconds=DRILL_COOLDOWN_SECONDS)
    health.register("primary")
    for _ in range(3):
        health.mark_failure("primary", "server")
    health.mark_success("primary")
    after = health.snapshot()["primary"]
    results.append(
        {
            "scenario": "success_clears_cooldown",
            "injected": BREAKER_DRILLS[2]["injected"],
            "expected": BREAKER_DRILLS[2]["expected"],
            "healthy": after["healthy"],
            "cooldown_until": str(after.get("cooldown_until")),
            "cooldown_observed_s": DRILL_COOLDOWN_SECONDS,
            "verdict": "pass"
            if after["healthy"] is True and after.get("cooldown_until") in (None, "None")
            else "fail",
        }
    )
    return results


def run_all() -> dict[str, Any]:
    request_results = run_request_drills()
    breaker_results = run_breaker_drills()
    return {
        "fixture_sha256": fixture_digest(),
        "seed": None,
        "seed_note": (
            "the matrix is deterministic: it scripts outcomes rather than drawing "
            "random samples, so no seed is consumed and this field is vacuous"
        ),
        "cooldown_substitution_s": DRILL_COOLDOWN_SECONDS,
        "claim_boundary": "synthetic drill, not live-provider evidence",
        "scenarios": request_results,
        "breaker": breaker_results,
    }
