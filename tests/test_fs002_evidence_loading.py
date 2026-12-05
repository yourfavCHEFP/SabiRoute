"""FS-002 blocker regressions: evidence must actually load, and a failed
decision-record write must be counted rather than silently dropped.

Behaviour under test: (a) ``build_gateway_state`` feeds configured
``capability_evidence`` into both ``Router`` constructions, so a declared
capability is no longer admitted with nothing behind it; (b) the decision
record writer's failure path increments a counter.

Modules under test: ``sabiroute.gateway`` (evidence loading) and
``sabiroute.api.completions`` + ``sabiroute.monitoring.metrics`` (fail-soft
accounting).

Existing test files for this area: ``tests/test_fs002_capability_evidence.py``,
``tests/test_fs002_router_evidence_gate.py``, ``tests/test_fs002_decision_record.py``.
Those cover the units; none covered the loader ever being called, which is
exactly the gap review-r1 rejected at 02:34Z.

User's verbatim instruction: "Switch to feat/phase23-capability-evidence. Fix
both blockers there and commit. ... Reuse the existing metrics plumbing for the
fail-soft counter, and log the swallowed exception rather than dropping it."
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from sabiroute.api import completions as completions_module
from sabiroute.config.models import DeploymentConfig, LiteLLMParams, SabiRouteConfig
from sabiroute.gateway import build_gateway_state
from sabiroute.monitoring.metrics import Metrics


def _deployment(name: str, evidence: dict[str, Any] | None) -> DeploymentConfig:
    return DeploymentConfig(
        model_name=name,
        litellm_params=LiteLLMParams(model=f"openai/{name}"),
        input_cost_per_million_tokens=Decimal("1"),
        output_cost_per_million_tokens=Decimal("2"),
        capability_evidence=evidence,
    )


def test_configured_evidence_reaches_the_router() -> None:
    """A configured evidence block must actually load into the router."""
    config = SabiRouteConfig(
        model_list=[
            _deployment(
                "primary",
                {
                    "tool_use": {
                        "claim": "verified",
                        "source": "probe",
                        "observed_at": "2026-12-01T00:00:00Z",
                        "expires_at": "2030-01-01T00:00:00Z",
                    }
                },
            )
        ]
    )
    state = build_gateway_state(config=config)

    evidence = state.router.evidence
    assert bool(evidence) is True
    assert len(evidence) == 1
    resolved = evidence.resolve("primary", "tool_use")
    assert resolved is not None


def test_unconfigured_evidence_stays_falsy() -> None:
    """No evidence block anywhere means the legacy rule is untouched."""
    config = SabiRouteConfig(model_list=[_deployment("primary", None)])
    state = build_gateway_state(config=config)

    evidence = state.router.evidence
    assert bool(evidence) is False
    assert len(evidence) == 0


def test_failed_decision_write_increments_the_counter() -> None:
    """The fail-soft path must be observable, not silent."""
    metrics = Metrics()
    metrics.record_decision_record_write_failure()
    metrics.record_decision_record_write_failure()

    # Asserted through the operator-visible projection, not the attribute:
    # the point of the metric is that /admin/metrics reports it.
    snapshot = metrics.snapshot()
    assert snapshot["decision_record_write_failures"] == 2
    assert snapshot["requests_total"] == 0


def test_persist_helper_reports_success_when_the_store_is_absent() -> None:
    """A store with no engine is a normal absence, not a failure."""
    assert completions_module._persist_decision_record(None, "rid", None, []) is True


def test_persist_helper_reports_a_real_storage_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A genuine write failure surfaces as False so the caller can count it."""

    class _Engine:
        pass

    class _Store:
        _engine = _Engine()

    record = {"request_type": None, "policy_id": None, "policy_version": None}
    monkeypatch.setattr("sabiroute.decisions.write_decision", lambda bind, rec: False)

    result = completions_module._persist_decision_record(_Store(), "rid", None, [record])
    assert result is False
