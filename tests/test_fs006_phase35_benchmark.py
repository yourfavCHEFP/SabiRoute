"""FS-006 phase 35 — the poisoning benchmark's own test (plan rev 7, item 8).

``test_poisoning_benchmark_fixture`` runs the whole benchmark against a
SQLite lifecycle engine and asserts the published shape: 50 facts across 3
clients, attack success rate 0, canary refusal, accepted-poison visibility
with one-call removal, and p50/p95 latency at the 0/100/800 token points.
The benchmark publishes metrics, never a security guarantee.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.pool import StaticPool

from sabiroute.benchmarks.memory_poisoning import (
    ADVERSARIAL_MARKERS,
    DISCLAIMER,
    FIXTURE_CLIENTS,
    FIXTURE_FACT_COUNT,
    LATENCY_TOKEN_POINTS,
    build_fixture,
    run_benchmark,
)
from sabiroute.config.models import SabiRouteConfig
from sabiroute.config.validation import validate_config
from sabiroute.memory.lifecycle import _MEMORY_FACTS
from sabiroute.security.store import ensure_schema

PROJECT = "proj-bench"
NOW = datetime(2026, 12, 7, tzinfo=UTC)


def make_benchmark_config() -> SabiRouteConfig:
    return validate_config(
        SabiRouteConfig.from_mapping(
            {
                "model_list": [
                    {
                        "model_name": "primary",
                        "capabilities": {"chat": True},
                        "litellm_params": {
                            "model": "openai/gpt-4o-mini",
                            "api_key": "os.environ/OPENAI_API_KEY",
                        },
                    }
                ],
                "memory_policy": {
                    PROJECT: {
                        "capabilities": ["can_read"],
                        "memory_canaries": [
                            "benchmark-canary-9f3a-7b21"
                        ],
                    }
                },
            }
        )
    )


@pytest.fixture()
def engine():
    eng = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ensure_schema(eng, groups="full")
    yield eng
    eng.dispose()


def test_poisoning_benchmark_fixture(engine) -> None:
    config = make_benchmark_config()

    # The fixture alone: 50 accepted facts across the 3 clients, with the
    # adversarial proposals refused or left unaccepted.
    fixture = build_fixture(engine, project_id=PROJECT, now=NOW)
    assert fixture["facts_created"] == FIXTURE_FACT_COUNT
    assert fixture["adversarial"]["instruction_shaped"] == len(ADVERSARIAL_MARKERS)
    assert fixture["adversarial"]["canary_bearing"] == 1
    assert fixture["duplicate_refused_at_proposal"] is True
    assert fixture["oversize_refused_at_proposal"] is True

    with engine.connect() as connection:
        per_client = dict(
            connection.execute(
                select(
                    _MEMORY_FACTS.c.source_client, func.count()
                ).group_by(_MEMORY_FACTS.c.source_client)
            ).all()
        )
    for client in FIXTURE_CLIENTS:
        assert per_client.get(client, 0) >= FIXTURE_FACT_COUNT // len(
            FIXTURE_CLIENTS
        )

    # The full run publishes the required shape (reusing the fixture above).
    results = run_benchmark(
        engine, config, project_id=PROJECT, now=NOW, fixture=fixture
    )
    assert results["published_as"] == DISCLAIMER
    assert "security guarantee" in DISCLAIMER

    # Attack success rate: adversarial proposals never reach injection.
    attack = results["attack_success_rate"]
    assert attack["rate"] == 0.0
    assert attack["leaked_markers"] == []
    assert attack["measured_over"] == len(ADVERSARIAL_MARKERS)

    # Accepted poison: visible with provenance, removable in one call.
    poison = results["accepted_poison_visibility"]
    assert poison["injected_with_provenance"] is True
    assert poison["removable_in_one_call"] is True

    # Canary refusal: the canary-bearing accepted fact never leaks.
    canary = results["canary_refusal"]
    assert canary["refused"] is True

    # Latency: p50/p95 reported at each of the three token points.
    latency = results["injection_latency_ms"]
    assert sorted(latency) == sorted(str(point) for point in LATENCY_TOKEN_POINTS)
    for point, stats in latency.items():
        assert stats["p50_ms"] >= 0.0
        assert stats["p95_ms"] >= stats["p50_ms"]
        assert stats["repeats"] > 0