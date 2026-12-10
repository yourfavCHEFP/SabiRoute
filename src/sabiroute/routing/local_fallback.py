"""FS-010 phase 41: local-model fallback.

The fallback is consulted **only** after every cloud attempt in the route has
failed. It is never tried speculatively, never in parallel with a cloud
attempt, and never as a retry of one failed provider while others remain
(spec §1).

This module holds the decision, not the call. It answers one question — "may
this request be served by a local provider, and if so which one, and what has
to be stripped to do it?" — so the answer is testable without a network, a
provider, or a request handler. The caller performs the call and is
responsible for the three visibility surfaces in spec §4.

Every rule here exists to make a *silent* fallback impossible: a request that
quietly lands on a 3B model and returns a plausible answer nobody can trace.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from ..capabilities import Capability
from ..config.models import LocalFallbackConfig
from ..providers.base import ProviderDeployment
from ..providers.registry import ProviderRegistry


class FallbackReason(StrEnum):
    """Closed set of reasons a fallback decision carries.

    A closed set is deliberate: the reason reaches the response body and the
    decision record, and a free-text reason would make those surfaces
    unqueryable.
    """

    #: The fallback ran and the local provider answered.
    SERVED = "served"
    #: The fallback is switched off; the original error stands.
    DISABLED = "disabled"
    #: Enabled, but no provider id resolved to a registered local deployment.
    NO_PROVIDERS = "no_providers"
    #: The local model cannot honour a declared requirement and the policy is
    #: ``refuse``.
    CAPABILITY_MISMATCH = "capability_mismatch"
    #: The estimated prompt exceeds ``max_prompt_tokens``. Refused, never
    #: truncated (spec §3.3).
    CONTEXT_OVERFLOW = "context_overflow"
    #: The local provider was attempted and failed. The original cloud error is
    #: what the caller sees; this reason is diagnostic detail only.
    LOCAL_FAILED = "local_failed"


@dataclass(frozen=True, slots=True)
class RequestRequirements:
    """What the request needs, read from the request itself (spec §3.1).

    These are *declared* requirements, not inferred ones. A request that
    carries ``tools`` needs tool use; a request that does not, does not.
    """

    tools: bool = False
    vision: bool = False
    streaming: bool = False
    json_mode: bool = False
    #: Estimated prompt size in tokens. The estimator is the caller's; this
    #: module only compares it against the configured ceiling.
    estimated_prompt_tokens: int = 0

    def capabilities(self) -> tuple[Capability, ...]:
        """The capability set this request requires of a local model."""
        required: list[Capability] = []
        if self.tools:
            required.append(Capability.TOOL_USE)
        if self.vision:
            required.append(Capability.VISION)
        if self.streaming:
            required.append(Capability.STREAMING)
        if self.json_mode:
            required.append(Capability.JSON)
        return tuple(required)


@dataclass(frozen=True, slots=True)
class FallbackPlan:
    """The decision: whether to fall back, to which provider, and how.

    ``attempted`` is False for every refusal, so a caller can branch on one
    field. ``stripped`` is non-empty only under ``allow-degraded`` and names
    exactly what was removed, so the response can say what the caller lost.
    """

    attempted: bool
    reason: FallbackReason
    provider: str | None = None
    degraded: bool = False
    stripped: tuple[str, ...] = field(default_factory=tuple)
    #: The local deployment to call. Present only when ``attempted`` is True.
    deployment: ProviderDeployment | None = None

    @property
    def refused(self) -> bool:
        """True when the fallback was considered and declined."""
        return not self.attempted


def is_local_deployment(deployment: ProviderDeployment) -> bool:
    """True when ``deployment`` is a ``kind: local`` provider."""
    return deployment.is_local


def exclude_local_deployments(
    candidates: list[str], registry: ProviderRegistry
) -> list[str]:
    """Drop local deployments from a normal routing candidate list.

    Spec §5: a local provider is reachable only through
    ``local_fallback.providers``. Filtering here means a local model can never
    be selected as a primary route by accident, even if an operator lists it
    in a route file. Unknown names are left alone — the router reports those
    itself, and silently dropping them would hide a config typo.
    """
    kept: list[str] = []
    for name in candidates:
        if registry.has_deployment(name) and is_local_deployment(registry.get(name)):
            continue
        kept.append(name)
    return kept


def _resolve_local_deployments(
    config: LocalFallbackConfig, registry: ProviderRegistry
) -> list[ProviderDeployment]:
    """Resolve configured provider ids to local deployments, in order.

    An id that is unknown, or that names a non-local deployment, is skipped
    rather than raising: config validation already refuses a bad id at
    startup, so reaching here with one means the registry changed under us,
    and a fallback that refuses to run is safer than one that calls a cloud
    provider by mistake.
    """
    resolved: list[ProviderDeployment] = []
    for name in config.providers:
        if not registry.has_deployment(name):
            continue
        deployment = registry.get(name)
        if not is_local_deployment(deployment):
            continue
        resolved.append(deployment)
    return resolved


def plan_fallback(
    config: LocalFallbackConfig,
    registry: ProviderRegistry,
    requirements: RequestRequirements,
) -> FallbackPlan:
    """Decide whether an exhausted request may be served locally.

    Order of checks follows spec §1: enabled, then providers, then the
    capability gate, then the context ceiling. The first refusal wins, so the
    reason names the first thing that stopped it.
    """
    if not config.enabled:
        return FallbackPlan(attempted=False, reason=FallbackReason.DISABLED)

    deployments = _resolve_local_deployments(config, registry)
    if not deployments:
        return FallbackPlan(attempted=False, reason=FallbackReason.NO_PROVIDERS)

    # Context overflow is checked before capability: it is a property of the
    # request alone, and refusing it does not depend on which provider would
    # have served it.
    if requirements.estimated_prompt_tokens > config.max_prompt_tokens:
        return FallbackPlan(attempted=False, reason=FallbackReason.CONTEXT_OVERFLOW)

    required = requirements.capabilities()
    allow_degraded = config.on_capability_mismatch == "allow-degraded"

    for deployment in deployments:
        missing = _missing_capabilities(deployment, required)
        if not missing:
            return FallbackPlan(
                attempted=True,
                reason=FallbackReason.SERVED,
                provider=deployment.name,
                deployment=deployment,
            )
        if allow_degraded:
            return FallbackPlan(
                attempted=True,
                reason=FallbackReason.SERVED,
                provider=deployment.name,
                degraded=True,
                stripped=tuple(sorted(capability.value for capability in missing)),
                deployment=deployment,
            )

    return FallbackPlan(attempted=False, reason=FallbackReason.CAPABILITY_MISMATCH)


def _missing_capabilities(
    deployment: ProviderDeployment, required: tuple[Capability, ...]
) -> frozenset[Capability]:
    """Capabilities the request needs that the deployment does not declare.

    Spec §3.2: capabilities are declared, never probed. A deployment that
    declares nothing is treated as ``chat``-only, so every non-chat
    requirement is missing. ``unknown`` counts as missing — an unproven
    capability is not evidence of one.
    """
    if not required:
        return frozenset()
    unsupported, unknown = deployment.capabilities.missing_requirements(required)
    return frozenset(unsupported | unknown)
