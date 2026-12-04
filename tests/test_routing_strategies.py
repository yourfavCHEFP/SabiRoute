"""The two ranking policies added for the Phase 14 comparison.

`tests/test_router.py` covers `priority` and `measured`. These cover the
branches added so that a benchmark has strategies which rank on *different*
quantities: observed latency, and declared price. Each test also pins the
fallback, because a policy that silently degrades into priority order while
claiming to be something else is worse than one that refuses to rank.
"""

from __future__ import annotations

import pytest
from conftest import make_config

from sabiroute.config.models import SabiRouteConfig
from sabiroute.config.validation import validate_config
from sabiroute.monitoring.latency import LatencyTracker
from sabiroute.providers.registry import registry_from_config
from sabiroute.routing.health import HealthRegistry
from sabiroute.routing.router import Router


def _priced_config():
    """primary is expensive, secondary is cheap; both answer chat."""
    return validate_config(
        SabiRouteConfig.from_mapping(
            {
                "model_list": [
                    {
                        "model_name": "primary",
                        "input_cost_per_million_tokens": 5.0,
                        "output_cost_per_million_tokens": 15.0,
                        "capabilities": {"chat": True},
                        "litellm_params": {
                            "model": "openai/gpt-4o-mini",
                            "api_key": "os.environ/OPENAI_API_KEY",
                        },
                    },
                    {
                        "model_name": "secondary",
                        "input_cost_per_million_tokens": 0.1,
                        "output_cost_per_million_tokens": 0.2,
                        "capabilities": {"chat": True},
                        "litellm_params": {
                            "model": "groq/llama-3.1-8b-instant",
                            "api_key": "os.environ/GROQ_API_KEY",
                        },
                    },
                ]
            }
        )
    )


def test_latency_strategy_picks_the_faster_deployment():
    latency = LatencyTracker()
    routing = Router(registry_from_config(make_config()), health=HealthRegistry(), latency=latency)
    for _ in range(5):
        latency.record("primary", 900.0)
        latency.record("secondary", 120.0)

    decision = routing.choose_deployment(["primary", "secondary"], strategy="latency")

    assert decision.deployment == "secondary"
    assert decision.explanation is not None
    assert decision.explanation.scoring_policy_version == "latency-v1"
    assert decision.explanation.scoring_fallback_reason is None


def test_latency_strategy_says_so_when_nothing_has_been_observed():
    routing = Router(registry_from_config(make_config()), health=HealthRegistry())

    decision = routing.choose_deployment(["primary", "secondary"], strategy="latency")

    assert decision.deployment == "primary"
    assert decision.explanation is not None
    assert decision.explanation.scoring_fallback_reason == "latency_unobserved"


def test_latency_strategy_puts_an_unobserved_candidate_behind_a_measured_one():
    latency = LatencyTracker()
    routing = Router(registry_from_config(make_config()), health=HealthRegistry(), latency=latency)
    latency.record("secondary", 8000.0)  # measured, and slow

    decision = routing.choose_deployment(["primary", "secondary"], strategy="latency")

    # primary has no sample at all, so it cannot be called fast: it loses to a
    # measured candidate rather than winning on absence of evidence.
    assert decision.deployment == "secondary"
    assert decision.explanation.ranked_candidates == ("secondary", "primary")


def test_cost_strategy_picks_the_cheaper_declared_deployment():
    routing = Router(registry_from_config(_priced_config()), health=HealthRegistry())

    decision = routing.choose_deployment(["primary", "secondary"], strategy="cost")

    assert decision.deployment == "secondary"
    assert decision.explanation is not None
    assert decision.explanation.scoring_policy_version == "cost-v1"
    assert decision.explanation.scoring_fallback_reason is None


def test_cost_strategy_refuses_to_rank_when_a_price_is_missing():
    routing = Router(registry_from_config(make_config()), health=HealthRegistry())

    decision = routing.choose_deployment(["primary", "secondary"], strategy="cost")

    assert decision.deployment == "primary"
    assert decision.explanation is not None
    assert decision.explanation.scoring_fallback_reason == "cost_undeclared"


def test_an_unknown_strategy_is_still_refused():
    routing = Router(registry_from_config(make_config()), health=HealthRegistry())

    with pytest.raises(ValueError, match="Unsupported routing strategy"):
        routing.choose_deployment(["primary", "secondary"], strategy="cheapest")
