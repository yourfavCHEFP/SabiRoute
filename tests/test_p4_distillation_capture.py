"""P-4 slice 1 (phase 52) — opt-in, redacted distillation capture.

Per ``docs/planning/parking-lot/P-4_traffic_distillation.md``:

* Capture is off by default, and a test proves it (§4).
* Opt-in is per tenant *and* per route (D-P4-B).
* Redaction runs before anything is stored; secrets never reach a digest
  or a captured text.
* The FS-011 payload carries no content fields — the outcome store would
  refuse them, and this module must not launder prompt text through a
  renamed key.
* ``training_authorized`` stays ``False`` (D-P4-C, Phase 13 gate): there
  is no setting that changes it, and this module never trains.
"""

from __future__ import annotations

import hashlib
from typing import Any

import pytest

from sabiroute.config.models import DistillationSettings
from sabiroute.intelligence.distillation import (
    CAPTURE_SOURCE,
    CaptureInput,
    CaptureReason,
    plan_capture,
)
from sabiroute.outcomes import CONTENT_FIELDS, normalize


def _enabled(**overrides: Any) -> DistillationSettings:
    base: dict[str, Any] = {
        "enabled": True,
        "capture_routes": ("acme:fast",),
    }
    base.update(overrides)
    return DistillationSettings(**base)


def _capture(**overrides: Any) -> CaptureInput:
    base: dict[str, Any] = {
        "tenant_id": "acme",
        "route": "fast",
        "model": "teacher-large",
        "logical_request_id": "req-1",
        "prompt_text": "Summarise the report.",
        "response_text": "The report says revenue grew.",
    }
    base.update(overrides)
    return CaptureInput(**base)


# ---------------------------------------------------------------------------
# Off by default (§4 acceptance)
# ---------------------------------------------------------------------------


def test_capture_is_off_by_default() -> None:
    plan = plan_capture(DistillationSettings(), _capture())
    assert plan.reason is CaptureReason.DISABLED
    assert not plan.captured
    assert plan.prompt_text is None
    assert plan.outcome_payload() is None


def test_enabled_without_a_scope_is_a_config_fault() -> None:
    with pytest.raises(ValueError, match="at least one capture scope"):
        DistillationSettings(enabled=True)


def test_malformed_scope_is_a_config_fault() -> None:
    with pytest.raises(ValueError, match="tenant:route"):
        DistillationSettings(enabled=True, capture_routes=("acme",))
    with pytest.raises(ValueError, match="tenant:route"):
        DistillationSettings(enabled=True, capture_routes=(":fast",))


def test_duplicate_scopes_are_deduped() -> None:
    settings = _enabled(capture_routes=("acme:fast", "acme:fast"))
    assert settings.capture_routes == ("acme:fast",)


# ---------------------------------------------------------------------------
# Per-tenant, per-route opt-in (D-P4-B)
# ---------------------------------------------------------------------------


def test_named_scope_captures() -> None:
    plan = plan_capture(_enabled(), _capture())
    assert plan.captured
    assert plan.prompt_digest and plan.response_digest
    assert plan.prompt_digest != plan.response_digest
    assert plan.prompt_text == "Summarise the report."


def test_other_tenant_is_out_of_scope() -> None:
    plan = plan_capture(_enabled(), _capture(tenant_id="globex"))
    assert plan.reason is CaptureReason.OUT_OF_SCOPE
    assert plan.outcome_payload() is None


def test_other_route_is_out_of_scope() -> None:
    plan = plan_capture(_enabled(), _capture(route="slow"))
    assert plan.reason is CaptureReason.OUT_OF_SCOPE


# ---------------------------------------------------------------------------
# Refusals (§1/§4)
# ---------------------------------------------------------------------------


def test_failed_upstream_is_not_a_target() -> None:
    plan = plan_capture(_enabled(), _capture(succeeded=False))
    assert plan.reason is CaptureReason.UPSTREAM_FAILED


def test_empty_content_is_refused() -> None:
    assert plan_capture(_enabled(), _capture(prompt_text="  ")).reason is (
        CaptureReason.EMPTY_CONTENT
    )
    assert plan_capture(_enabled(), _capture(response_text="")).reason is (
        CaptureReason.EMPTY_CONTENT
    )


def test_refusal_order_disabled_then_scope_then_failure() -> None:
    assert (
        plan_capture(DistillationSettings(), _capture(tenant_id="x", succeeded=False)).reason
        is CaptureReason.DISABLED
    )
    assert (
        plan_capture(_enabled(), _capture(tenant_id="x", succeeded=False)).reason
        is CaptureReason.OUT_OF_SCOPE
    )


# ---------------------------------------------------------------------------
# Redaction before storage (phase 17)
# ---------------------------------------------------------------------------


def test_secrets_are_masked_before_digesting() -> None:
    capture = _capture(
        prompt_text="Use sk-abcdef123456 please",
        response_text="Done with Bearer abcdefgh12345678token",
    )
    plan = plan_capture(_enabled(), capture)
    assert plan.captured
    assert "sk-abcdef" not in (plan.prompt_text or "")
    assert "abcdefgh12345678" not in (plan.response_text or "")
    # The digest is of the redacted text, never the raw secret-bearing text.
    raw_digest = hashlib.sha256(b"Use sk-abcdef123456 please").hexdigest()
    assert plan.prompt_digest != raw_digest


def test_redact_off_is_explicit() -> None:
    plan = plan_capture(_enabled(redact=False), _capture(prompt_text="plain text"))
    assert plan.prompt_text == "plain text"


# ---------------------------------------------------------------------------
# FS-011 integration: no content fields, ever
# ---------------------------------------------------------------------------


def test_outcome_payload_carries_no_content_fields() -> None:
    plan = plan_capture(_enabled(), _capture())
    payload = plan.outcome_payload()
    assert payload is not None
    assert payload["source"] == CAPTURE_SOURCE
    for field in CONTENT_FIELDS:
        assert field not in payload
    # FS-011's own validator accepts it (normalize is the content gate;
    # storing additionally needs a decision row, a DB concern).
    normalized = normalize(payload)
    assert normalized["source"] == CAPTURE_SOURCE
    assert normalized["outcome"] == "success"


def test_refused_capture_has_no_payload() -> None:
    plan = plan_capture(DistillationSettings(), _capture())
    assert plan.outcome_payload() is None


# ---------------------------------------------------------------------------
# The Phase 13 gate is unchanged (D-P4-C)
# ---------------------------------------------------------------------------


def test_training_authorized_is_pinned_false() -> None:
    settings = _enabled()
    assert settings.training_authorized is False
    with pytest.raises(Exception):  # noqa: B017 - pydantic ValidationError
        DistillationSettings(training_authorized=True)  # type: ignore[call-arg]
