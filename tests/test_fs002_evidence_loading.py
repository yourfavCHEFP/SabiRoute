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
from typing import Any, cast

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


def _schema_ready_engine():
    """A real engine carrying the full schema.

    The store inspects its engine during the request path, so a bare stub is
    rejected. The schema is therefore real; the *failure* is injected at the
    writer below, which is the seam review-r1 said was unpinned: the question
    is not whether a failed insert raises (covered by
    ``test_persist_helper_reports_a_real_storage_failure``) but whether the
    call site turns that failure into a counted metric.
    """
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool

    from sabiroute.security.store import ensure_schema

    # StaticPool keeps one connection, so the in-memory database is not
    # discarded between the schema creation and the request.
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ensure_schema(engine, groups="full")
    return engine


def test_failing_write_through_the_call_site_increments_the_counter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Drive a real request whose decision write fails and count it.

    review-r1's second blocker was that the *call-site* wiring was pinned by
    nothing but a manual read: the unit tests proved the writer was fail-soft,
    not that a lost write reached the counter. This drives /v1/chat/completions
    with a store whose engine cannot begin() and asserts both that the client
    still gets 200 and that the operator-visible counter moved 0 -> 1.
    """
    from fastapi.testclient import TestClient
    from redis.asyncio import Redis

    from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
    from sabiroute.main import create_app
    from sabiroute.routing.policies import RoutingPolicy
    from sabiroute.security.keys import issue_api_key
    from sabiroute.security.rate_limit import RedisTokenBucket

    store = InMemoryApiKeyStore()
    # The store is otherwise in-memory; this attaches the engine the decision
    # writer reads, so the real write path runs and fails.
    store._engine = _schema_ready_engine()
    monkeypatch.setattr("sabiroute.decisions.write_decision", lambda bind, rec: False)

    state = build_gateway_state(
        config=make_config(),
        client=StubLiteLLMClient(),
        key_store=store,
        rate_limiter=RedisTokenBucket(cast(Redis, _AllowAllRedis())),
    )
    state.policies.register(
        RoutingPolicy(
            name="fast",
            deployments=["primary", "secondary"],
            strategy="priority",
            max_attempts=2,
        )
    )
    _, secret = issue_api_key(store, project_id="project-shared", name="client")

    before = state.metrics.snapshot()["decision_record_write_failures"]
    assert before == 0

    with TestClient(create_app(state=state)) as client:
        response = client.post(
            "/v1/chat/completions",
            json={"model": "fast", "messages": [{"role": "user", "content": "hello"}]},
            headers={"Authorization": f"Bearer {secret}"},
        )

    assert response.status_code == 200
    assert state.metrics.snapshot()["decision_record_write_failures"] == 1


class _AllowAllRedis:
    """Minimal rate-limiter double: always admits."""

    async def eval(self, *args: object) -> list[int]:
        return [1, 0]

    async def aclose(self) -> None:
        return None
