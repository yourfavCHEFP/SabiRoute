"""FS-002 acceptance: the evidence gate inside the router's capability filter.

Pins the interaction between a config declaration and runtime evidence: a
required capability needs both. Also pins the regression the spec calls out --
legacy chat has no required capabilities and must be completely unaffected.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from sabiroute.capabilities import Capability
from sabiroute.evidence import (
    REASON_EVIDENCE_CONFLICT,
    REASON_EVIDENCE_EXPIRED,
    REASON_EVIDENCE_MISSING,
    CapabilityEvidence,
    EvidenceRecord,
)
from sabiroute.providers.base import ProviderDeployment, ProviderInfo
from sabiroute.providers.registry import ProviderRegistry
from sabiroute.capabilities import DeploymentCapabilities
from sabiroute.routing.router import Router

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
FUTURE = NOW + timedelta(days=30)
PAST = NOW - timedelta(days=1)


def _evidence(deployment: str, capability: str, **overrides) -> EvidenceRecord:
    base = {
        "deployment_id": deployment,
        "capability": capability,
        "claim": "verified",
        "source": "test",
        "evidence_sha256": "a" * 64,
        "expires_at": FUTURE,
    }
    base.update(overrides)
    return EvidenceRecord(**base)


def _router(supported=(), unsupported=(), evidence=None) -> Router:
    registry = ProviderRegistry()
    registry.register_provider(
        ProviderInfo(name="openai", display_name="OpenAI")
    )
    registry.register(
        ProviderDeployment(
            name="capable",
            provider="openai",
            model="openai/gpt-4o",
            capabilities=DeploymentCapabilities(
                supported=frozenset(supported), unsupported=frozenset(unsupported)
            ),
        )
    )
    return Router(registry, evidence=evidence)


# --- legacy chat is untouched ------------------------------------------------


def test_no_evidence_configured_keeps_declaration_only_behaviour():
    """An empty evidence set must behave exactly as before FS-002."""
    router = _router(supported={Capability.TOOL_USE})
    evaluation = router.evaluate_candidates(
        ["capable"], required_capabilities=[Capability.TOOL_USE]
    )
    assert evaluation.capability_eligible_deployments == ("capable",)


def test_legacy_chat_with_no_required_capabilities_is_unaffected_by_evidence():
    """Spec: 'Legacy chat is unchanged. This spec adds evidence, not requirements.'"""
    router = _router(supported=set(), evidence=CapabilityEvidence())
    evaluation = router.evaluate_candidates(["capable"], required_capabilities=[])
    assert evaluation.capability_eligible_deployments == ("capable",)


def test_legacy_chat_unaffected_even_when_evidence_is_configured_elsewhere():
    evidence = CapabilityEvidence([_evidence("other", "tool_use")])
    router = _router(supported=set(), evidence=evidence)
    evaluation = router.evaluate_candidates(["capable"], required_capabilities=[])
    assert evaluation.capability_eligible_deployments == ("capable",)


# --- the gate ----------------------------------------------------------------


def test_declared_and_verified_evidence_is_eligible():
    evidence = CapabilityEvidence([_evidence("capable", "tool_use")])
    router = _router(supported={Capability.TOOL_USE}, evidence=evidence)
    evaluation = router.evaluate_candidates(
        ["capable"], required_capabilities=[Capability.TOOL_USE], evidence_now=NOW
    )
    assert evaluation.capability_eligible_deployments == ("capable",)
    assert evaluation.capability_excluded_deployments == {}


def test_declared_but_missing_evidence_is_excluded_with_evidence_missing():
    evidence = CapabilityEvidence([_evidence("someone-else", "tool_use")])
    router = _router(supported={Capability.TOOL_USE}, evidence=evidence)
    evaluation = router.evaluate_candidates(
        ["capable"], required_capabilities=[Capability.TOOL_USE], evidence_now=NOW
    )
    assert evaluation.capability_eligible_deployments == ()
    assert evaluation.capability_excluded_deployments["capable"] == (
        REASON_EVIDENCE_MISSING,
    )


def test_declared_but_expired_evidence_is_excluded_with_evidence_expired():
    evidence = CapabilityEvidence([_evidence("capable", "tool_use", expires_at=PAST)])
    router = _router(supported={Capability.TOOL_USE}, evidence=evidence)
    evaluation = router.evaluate_candidates(
        ["capable"], required_capabilities=[Capability.TOOL_USE], evidence_now=NOW
    )
    assert evaluation.capability_excluded_deployments["capable"] == (
        REASON_EVIDENCE_EXPIRED,
    )


def test_conflicting_evidence_is_excluded_with_evidence_conflict():
    evidence = CapabilityEvidence(
        [
            _evidence("capable", "tool_use", evidence_sha256="b" * 64),
            _evidence(
                "capable", "tool_use", claim="unsupported", evidence_sha256="c" * 64
            ),
        ]
    )
    router = _router(supported={Capability.TOOL_USE}, evidence=evidence)
    evaluation = router.evaluate_candidates(
        ["capable"], required_capabilities=[Capability.TOOL_USE], evidence_now=NOW
    )
    assert evaluation.capability_excluded_deployments["capable"] == (
        REASON_EVIDENCE_CONFLICT,
    )


def test_undeclared_capability_is_excluded_even_with_verified_evidence():
    """Evidence never overrides a declaration; the two are conjunctive."""
    evidence = CapabilityEvidence([_evidence("capable", "tool_use")])
    router = _router(supported=set(), unsupported={Capability.TOOL_USE}, evidence=evidence)
    evaluation = router.evaluate_candidates(
        ["capable"], required_capabilities=[Capability.TOOL_USE], evidence_now=NOW
    )
    assert evaluation.capability_eligible_deployments == ()
    assert "unsupported:tool_use" in evaluation.capability_excluded_deployments["capable"]


def test_unknown_source_config_evidence_does_not_grant_eligibility():
    """Q4 through the router: a config row alone is not runtime evidence."""
    evidence = CapabilityEvidence(
        [_evidence("capable", "tool_use", source="config")]
    )
    router = _router(supported={Capability.TOOL_USE}, evidence=evidence)
    evaluation = router.evaluate_candidates(
        ["capable"], required_capabilities=[Capability.TOOL_USE], evidence_now=NOW
    )
    assert evaluation.capability_eligible_deployments == ()


# --- multiple capabilities ---------------------------------------------------


def test_every_required_capability_must_have_evidence():
    evidence = CapabilityEvidence([_evidence("capable", "tool_use")])
    router = _router(
        supported={Capability.TOOL_USE, Capability.STREAMING}, evidence=evidence
    )
    evaluation = router.evaluate_candidates(
        ["capable"],
        required_capabilities=[Capability.TOOL_USE, Capability.STREAMING],
        evidence_now=NOW,
    )
    assert evaluation.capability_eligible_deployments == ()
    assert evaluation.capability_excluded_deployments["capable"] == (
        REASON_EVIDENCE_MISSING,
    )


def test_reasons_are_deduplicated_across_capabilities():
    # Configured, but with evidence for another deployment only. An entirely
    # empty set would mean "evidence layer off" and skip the gate.
    evidence = CapabilityEvidence([_evidence("other", "tool_use")])
    router = _router(
        supported={Capability.TOOL_USE, Capability.STREAMING}, evidence=evidence
    )
    evaluation = router.evaluate_candidates(
        ["capable"],
        required_capabilities=[Capability.TOOL_USE, Capability.STREAMING],
        evidence_now=NOW,
    )
    # Two missing capabilities, one reason code: the vocabulary is a set of
    # codes, not a per-capability tally.
    assert evaluation.capability_excluded_deployments["capable"] == (
        REASON_EVIDENCE_MISSING,
    )


# --- routing still refuses ----------------------------------------------------


def test_choose_deployment_raises_no_capable_when_evidence_blocks_everything():
    # Non-empty set for another deployment: the gate is armed, and this
    # deployment has no evidence of its own.
    evidence = CapabilityEvidence([_evidence("other", "tool_use")])
    router = _router(supported={Capability.TOOL_USE}, evidence=evidence)
    with pytest.raises(Exception) as excinfo:
        router.choose_deployment(
            ["capable"], required_capabilities=[Capability.TOOL_USE]
        )
    assert type(excinfo.value).__name__ == "NoCapableDeploymentError"


def test_empty_evidence_set_means_unconfigured_and_does_not_arm_the_gate():
    """The distinction that makes the feature additive: off is falsy."""
    router = _router(supported={Capability.TOOL_USE}, evidence=CapabilityEvidence([]))
    decision = router.choose_deployment(
        ["capable"], required_capabilities=[Capability.TOOL_USE]
    )
    assert decision.deployment == "capable"
