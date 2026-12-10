"""FS-010 phase 41: local-model fallback.

Covers the decision layer (spec §1, §3, §5) and the config validation that
makes a mislabelled local provider a startup fault rather than a request-time
surprise. The request-path integration and the three visibility surfaces are
asserted in the completions tests.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from sabiroute.capabilities import Capability, DeploymentCapabilities
from sabiroute.config.models import (
    DeploymentConfig,
    LiteLLMParams,
    LocalFallbackConfig,
    SabiRouteConfig,
)
from sabiroute.providers.base import ProviderDeployment, ProviderInfo
from sabiroute.providers.registry import ProviderRegistry
from sabiroute.routing.local_fallback import (
    FallbackReason,
    RequestRequirements,
    exclude_local_deployments,
    plan_fallback,
)


def _local_deployment(
    name: str = "ollama-local",
    supported: frozenset[Capability] = frozenset({Capability.CHAT}),
) -> ProviderDeployment:
    return ProviderDeployment(
        name=name,
        provider="ollama",
        model="ollama/qwen2.5-coder:7b",
        api_base="http://127.0.0.1:11434/v1",
        kind="local",
        cost_basis="local",
        capabilities=DeploymentCapabilities(supported=supported),
    )


def _cloud_deployment(name: str = "gpt-4o") -> ProviderDeployment:
    return ProviderDeployment(
        name=name,
        provider="openai",
        model="openai/gpt-4o",
        capabilities=DeploymentCapabilities(supported=frozenset({Capability.CHAT})),
    )


def _registry(*deployments: ProviderDeployment) -> ProviderRegistry:
    providers: dict[str, ProviderInfo] = {}
    for deployment in deployments:
        providers.setdefault(
            deployment.provider,
            ProviderInfo(
                name=deployment.provider,
                display_name=deployment.provider.title(),
            ),
        )
    return ProviderRegistry(
        deployments=list(deployments), providers=list(providers.values())
    )


# --- decision layer -------------------------------------------------------


def test_disabled_fallback_never_attempts() -> None:
    """Spec §8: flag off is byte-identical to pre-feature behaviour."""
    plan = plan_fallback(
        LocalFallbackConfig(),
        _registry(_local_deployment()),
        RequestRequirements(),
    )
    assert plan.attempted is False
    assert plan.reason is FallbackReason.DISABLED
    assert plan.refused is True


def test_enabled_without_a_resolvable_provider_refuses() -> None:
    plan = plan_fallback(
        LocalFallbackConfig(enabled=True, providers=("missing",)),
        _registry(_local_deployment()),
        RequestRequirements(),
    )
    assert plan.attempted is False
    assert plan.reason is FallbackReason.NO_PROVIDERS


def test_non_local_provider_id_is_not_used_as_a_fallback() -> None:
    """A cloud deployment named in ``providers`` must never be called."""
    plan = plan_fallback(
        LocalFallbackConfig(enabled=True, providers=("gpt-4o",)),
        _registry(_cloud_deployment(), _local_deployment()),
        RequestRequirements(),
    )
    assert plan.attempted is False
    assert plan.reason is FallbackReason.NO_PROVIDERS


def test_capability_match_serves_the_request() -> None:
    plan = plan_fallback(
        LocalFallbackConfig(enabled=True, providers=("ollama-local",)),
        _registry(_local_deployment()),
        RequestRequirements(),
    )
    assert plan.attempted is True
    assert plan.reason is FallbackReason.SERVED
    assert plan.provider == "ollama-local"
    assert plan.degraded is False
    assert plan.stripped == ()


def test_capability_mismatch_refuses_by_default() -> None:
    """Spec §3.4: ``refuse`` is the default, and tools are not silently dropped."""
    plan = plan_fallback(
        LocalFallbackConfig(enabled=True, providers=("ollama-local",)),
        _registry(_local_deployment()),
        RequestRequirements(tools=True),
    )
    assert plan.attempted is False
    assert plan.reason is FallbackReason.CAPABILITY_MISMATCH


def test_allow_degraded_strips_and_labels() -> None:
    plan = plan_fallback(
        LocalFallbackConfig(
            enabled=True,
            providers=("ollama-local",),
            on_capability_mismatch="allow-degraded",
        ),
        _registry(_local_deployment()),
        RequestRequirements(tools=True),
    )
    assert plan.attempted is True
    assert plan.degraded is True
    assert plan.stripped == ("tool_use",)


def test_unknown_capability_counts_as_missing() -> None:
    """An unproven capability is not evidence of one (spec §3.2)."""
    deployment = ProviderDeployment(
        name="ollama-local",
        provider="ollama",
        model="ollama/qwen2.5-coder:7b",
        kind="local",
        capabilities=DeploymentCapabilities(
            supported=frozenset({Capability.CHAT}),
            unsupported=frozenset(),
        ),
    )
    plan = plan_fallback(
        LocalFallbackConfig(enabled=True, providers=("ollama-local",)),
        _registry(deployment),
        RequestRequirements(streaming=True),
    )
    assert plan.attempted is False
    assert plan.reason is FallbackReason.CAPABILITY_MISMATCH


def test_context_overflow_refuses_rather_than_truncates() -> None:
    """Spec §3.3: truncation would answer a different question."""
    plan = plan_fallback(
        LocalFallbackConfig(
            enabled=True, providers=("ollama-local",), max_prompt_tokens=100
        ),
        _registry(_local_deployment()),
        RequestRequirements(estimated_prompt_tokens=101),
    )
    assert plan.attempted is False
    assert plan.reason is FallbackReason.CONTEXT_OVERFLOW


def test_prompt_at_the_ceiling_is_allowed() -> None:
    plan = plan_fallback(
        LocalFallbackConfig(
            enabled=True, providers=("ollama-local",), max_prompt_tokens=100
        ),
        _registry(_local_deployment()),
        RequestRequirements(estimated_prompt_tokens=100),
    )
    assert plan.attempted is True


def test_first_capable_provider_in_order_wins() -> None:
    first = _local_deployment("ollama-a", frozenset({Capability.CHAT}))
    second = _local_deployment("ollama-b", frozenset({Capability.CHAT}))
    plan = plan_fallback(
        LocalFallbackConfig(enabled=True, providers=("ollama-a", "ollama-b")),
        _registry(first, second),
        RequestRequirements(),
    )
    assert plan.provider == "ollama-a"


# --- routing exclusion ----------------------------------------------------


def test_local_deployments_are_excluded_from_normal_routing() -> None:
    """Spec §5: a local model is never a primary route."""
    registry = _registry(_cloud_deployment(), _local_deployment())
    kept = exclude_local_deployments(["gpt-4o", "ollama-local"], registry)
    assert kept == ["gpt-4o"]


def test_unknown_candidates_are_left_for_the_router_to_report() -> None:
    registry = _registry(_cloud_deployment())
    kept = exclude_local_deployments(["gpt-4o", "typo-name"], registry)
    assert kept == ["gpt-4o", "typo-name"]


# --- config validation ----------------------------------------------------


def test_enabled_with_no_providers_is_a_config_fault() -> None:
    with pytest.raises(ValidationError, match="at least one provider"):
        LocalFallbackConfig(enabled=True, providers=())


def test_provider_ids_are_stripped_and_deduplicated() -> None:
    config = LocalFallbackConfig(
        enabled=True, providers=(" ollama-local ", "ollama-local")
    )
    assert config.providers == ("ollama-local",)


def test_empty_provider_id_is_refused() -> None:
    with pytest.raises(ValidationError, match="empty id"):
        LocalFallbackConfig(enabled=True, providers=("  ",))


def test_local_deployment_must_be_loopback() -> None:
    with pytest.raises(ValidationError, match="loopback"):
        DeploymentConfig(
            model_name="remote-local",
            litellm_params=LiteLLMParams(
                model="ollama/qwen", api_base="http://10.0.0.5:11434/v1"
            ),
            kind="local",
        )


def test_local_deployment_must_not_carry_an_api_key() -> None:
    with pytest.raises(ValidationError, match="keyless"):
        DeploymentConfig(
            model_name="keyed-local",
            litellm_params=LiteLLMParams(
                model="ollama/qwen",
                api_base="http://127.0.0.1:11434/v1",
                api_key="os.environ/OLLAMA_KEY",
            ),
            kind="local",
        )


def test_local_deployment_accepts_loopback_and_no_key() -> None:
    config = DeploymentConfig(
        model_name="ollama-local",
        litellm_params=LiteLLMParams(
            model="ollama/qwen2.5-coder:7b",
            api_base="http://127.0.0.1:11434/v1",
        ),
        kind="local",
        cost_basis="local",
    )
    assert config.kind == "local"
    assert config.cost_basis == "local"


def test_unknown_kind_is_refused() -> None:
    with pytest.raises(ValidationError, match="kind must be 'local'"):
        DeploymentConfig(
            model_name="weird",
            litellm_params=LiteLLMParams(model="openai/gpt-4o"),
            kind="remote",
        )


def test_config_section_defaults_to_off() -> None:
    config = SabiRouteConfig()
    assert config.local_fallback.enabled is False
    assert config.local_fallback.providers == ()
    assert config.local_fallback.on_capability_mismatch == "refuse"
