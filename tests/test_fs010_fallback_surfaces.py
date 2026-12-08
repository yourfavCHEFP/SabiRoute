"""FS-010 phase 41: the three visibility surfaces and degraded stripping.

Spec §4 makes all three surfaces mandatory: a response that came from a local
model and does not carry the header, the body field **and** the decision-record
fields is a bug. These tests assert each surface, and that they all come from
one plan so a caller cannot produce two and forget the third.
"""

from __future__ import annotations

from sabiroute.capabilities import Capability, DeploymentCapabilities
from sabiroute.providers.base import ProviderDeployment
from sabiroute.routing.local_fallback import FallbackPlan, FallbackReason
from sabiroute.routing.local_fallback_exec import (
    FALLBACK_BODY_KEY,
    FALLBACK_DEGRADED_HEADER,
    FALLBACK_HEADER,
    FALLBACK_PROVIDER_HEADER,
    apply_fallback_to_body,
    build_local_decision,
    decision_record_fields,
    fallback_body_field,
    fallback_headers,
    strip_unsupported_features,
)


def _deployment() -> ProviderDeployment:
    return ProviderDeployment(
        name="ollama-local",
        provider="ollama",
        model="ollama/qwen2.5-coder:7b",
        api_base="http://127.0.0.1:11434/v1",
        kind="local",
        cost_basis="local",
        capabilities=DeploymentCapabilities(supported=frozenset({Capability.CHAT})),
    )


def _served(degraded: bool = False, stripped: tuple[str, ...] = ()) -> FallbackPlan:
    return FallbackPlan(
        attempted=True,
        reason=FallbackReason.SERVED,
        provider="ollama-local",
        degraded=degraded,
        stripped=stripped,
        deployment=_deployment(),
    )


def test_headers_name_the_fallback_and_provider() -> None:
    headers = fallback_headers(_served())
    assert headers[FALLBACK_HEADER] == "local"
    assert headers[FALLBACK_PROVIDER_HEADER] == "ollama-local"
    assert FALLBACK_DEGRADED_HEADER not in headers


def test_degraded_header_only_when_degraded() -> None:
    headers = fallback_headers(_served(degraded=True, stripped=("tool_use",)))
    assert headers[FALLBACK_DEGRADED_HEADER] == "true"


def test_body_field_is_additive_and_names_the_reason() -> None:
    field = fallback_body_field(_served())
    assert field[FALLBACK_BODY_KEY]["fallback"]["provider"] == "ollama-local"
    assert field[FALLBACK_BODY_KEY]["fallback"]["reason"] == "served"
    assert field[FALLBACK_BODY_KEY]["fallback"]["degraded"] is False


def test_body_field_merges_without_erasing_existing_keys() -> None:
    body = {FALLBACK_BODY_KEY: {"trace": "abc"}, "choices": []}
    merged = apply_fallback_to_body(body, _served())
    assert merged[FALLBACK_BODY_KEY]["trace"] == "abc"
    assert merged[FALLBACK_BODY_KEY]["fallback"]["provider"] == "ollama-local"
    assert merged["choices"] == []


def test_decision_record_fields_carry_the_trigger() -> None:
    fields = decision_record_fields(_served(degraded=True, stripped=("tool_use",)))
    assert fields["fallback_used"] is True
    assert fields["fallback_provider"] == "ollama-local"
    assert fields["fallback_reason"] == "served"
    assert fields["fallback_degraded"] is True
    assert fields["fallback_stripped"] == ["tool_use"]


def test_refused_plan_records_fallback_used_false() -> None:
    plan = FallbackPlan(attempted=False, reason=FallbackReason.CAPABILITY_MISMATCH)
    assert decision_record_fields(plan)["fallback_used"] is False


def test_local_decision_points_at_the_local_deployment() -> None:
    decision = build_local_decision(_served())
    assert decision.deployment == "ollama-local"
    assert decision.provider == "ollama"
    assert decision.metadata == {"kind": "local", "cost_basis": "local"}


def test_strip_removes_tools_from_extras() -> None:
    messages = [{"role": "user", "content": "hi"}]
    extras = {"tools": [{"type": "function"}], "tool_choice": "auto", "top_p": 1}
    new_messages, new_extras = strip_unsupported_features(
        messages, extras, ("tool_use",)
    )
    assert "tools" not in new_extras
    assert "tool_choice" not in new_extras
    assert new_extras["top_p"] == 1
    assert new_messages == messages


def test_strip_removes_image_parts_and_keeps_text() -> None:
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "what is this"},
                {"type": "image_url", "image_url": {"url": "data:..."}},
            ],
        }
    ]
    new_messages, _ = strip_unsupported_features(messages, {}, ("vision",))
    assert new_messages[0]["content"] == [{"type": "text", "text": "what is this"}]


def test_strip_leaves_an_image_only_turn_as_empty_text() -> None:
    messages = [
        {
            "role": "user",
            "content": [{"type": "image_url", "image_url": {"url": "data:..."}}],
        }
    ]
    new_messages, _ = strip_unsupported_features(messages, {}, ("vision",))
    assert new_messages[0]["content"] == [{"type": "text", "text": ""}]


def test_strip_does_not_mutate_the_original_messages() -> None:
    messages = [{"role": "user", "content": [{"type": "image_url"}]}]
    strip_unsupported_features(messages, {}, ("vision",))
    assert messages[0]["content"] == [{"type": "image_url"}]
