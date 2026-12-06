"""The FS-004 scenario matrix, versioned and hashed.

Each entry declares what is injected and what must be observable. The runner
executes them; the report publishes the hash so a reader can tell whether two
runs used the same fixtures.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "rate_limited",
        "injected": {"kind": "status", "status": 429},
        "expected": "next eligible deployment attempted; retryable class recorded",
    },
    {
        "id": "server_error_500",
        "injected": {"kind": "status", "status": 500},
        "expected": "next eligible attempted; breaker counter increments",
    },
    {
        "id": "server_error_502",
        "injected": {"kind": "status", "status": 502},
        "expected": "next eligible attempted; breaker counter increments",
    },
    {
        "id": "server_error_503",
        "injected": {"kind": "status", "status": 503},
        "expected": "next eligible attempted; breaker counter increments",
    },
    {
        "id": "timeout",
        "injected": {"kind": "timeout"},
        "expected": "bounded attempts; timeout category; no hung request",
    },
    {
        "id": "disconnect",
        "injected": {"kind": "disconnect"},
        "expected": "retryable; no partial body leaked",
    },
    {
        "id": "interrupted_stream",
        "injected": {"kind": "stream_cut"},
        "expected": "client sees a terminated stream, not a clean finish",
    },
    {
        "id": "slow_first_token",
        # Deliberately breaches the request deadline so the deadline path is
        # observed rather than merely survived: the client delays 0.4s against
        # a deadline of 0.05s, which must end 503/deadline_exceeded.
        "injected": {
            "kind": "slow_then_ok",
            "delay_s": 0.4,
            "deadline_s": "0.05",
        },
        "expected": "deadline breached: 503 with deadline_exceeded recorded",
    },
    {
        "id": "malformed_body",
        "injected": {"kind": "invalid_json"},
        "expected": "classified failure; no crash",
    },
    {
        "id": "empty_choices",
        "injected": {"kind": "malformed"},
        "expected": "recorded separately: valid JSON with no completion content",
    },
    {
        "id": "auth_failure_401",
        "injected": {"kind": "status", "status": 401},
        "expected": "measured, not judged: whether the next deployment is attempted",
    },
    {
        "id": "auth_failure_403",
        "injected": {"kind": "status", "status": 403},
        "expected": "measured, not judged: whether the next deployment is attempted",
    },
    {
        "id": "exhaustion",
        "injected": {"kind": "status", "status": 500, "every_deployment": True},
        "expected": "NoRemainingDeploymentError path reached; terminal class recorded",
    },
]

BREAKER_DRILLS: list[dict[str, Any]] = [
    {
        "id": "breaker_trip",
        "injected": {"consecutive_failures": 3},
        "expected": "open at failure_threshold, cooldown_until set",
    },
    {
        "id": "half_open_recovery",
        "injected": {"cooldown_expired_then_failure": True},
        "expected": "fresh budget granted, not immediate re-trip",
    },
    {
        "id": "success_clears_cooldown",
        "injected": {"trip_then_success": True},
        "expected": "cooldown cleared on success",
    },
]


def fixture_digest() -> str:
    """Stable hash of the matrix as published."""
    payload = json.dumps(
        {"scenarios": SCENARIOS, "breaker": BREAKER_DRILLS},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
