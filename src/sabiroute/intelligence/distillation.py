"""P-4 (phase 52) slice 1 — distillation capture, opt-in and redacted.

The value of distillation is real and the Phase 13 ML gate is closed, so
this module builds only the capture half (D-P4-A): no training, no labels,
no invented timestamps or propensities.

Capture is opt-in per tenant and per route (D-P4-B). A pair is captured
only when ``distillation.enabled`` is set *and* ``tenant:route`` is named
in ``capture_routes``; every refusal carries a named reason.

The captured pair goes into the FS-011 outcome store, which is
metadata-only and refuses content fields (its D-2 rule). So this module
stores a reference, not raw text: the outcome payload (source
``distillation``) plus sha256 digests of the redacted texts. The redacted
prompt/response texts themselves are returned on the ``CapturedPair`` for
the caller that owns storage; they are never written into the outcome
store, and secrets are masked with the phase-17 redactor first.

``training_authorized`` stays pinned ``False`` (D-P4-C). Nothing here can
change it; dataset export is slice 2, and training remains the Phase 13
gate's decision.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ..config.models import DistillationSettings
from ..security.redaction import redact_secrets

#: FS-011 source tag for distillation capture rows.
CAPTURE_SOURCE = "distillation"


class CaptureReason(StrEnum):
    """Closed set of reasons a capture decision carries."""

    #: The pair may be captured into the outcome store.
    CAPTURED = "captured"
    #: Distillation capture is switched off.
    DISABLED = "disabled"
    #: This tenant:route scope is not named in ``capture_routes``.
    OUT_OF_SCOPE = "out_of_scope"
    #: The prompt or response is empty after redaction: nothing to teach from.
    EMPTY_CONTENT = "empty_content"
    #: Upstream failed: a failed answer is not a distillation target.
    UPSTREAM_FAILED = "upstream_failed"


@dataclass(frozen=True, slots=True)
class CaptureInput:
    """One completed request a caller wants to consider capturing."""

    tenant_id: str
    route: str
    model: str
    logical_request_id: str
    prompt_text: str
    response_text: str
    succeeded: bool = True
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    cost_usd: Any = None


@dataclass(frozen=True, slots=True)
class CapturedPair:
    """A captured pair: references and digests, never the outcome payload's
    content fields. ``prompt_text``/``response_text`` are the *redacted*
    texts, carried for the storage-owning caller (slice 2 export)."""

    reason: CaptureReason
    tenant_id: str
    route: str
    model: str
    logical_request_id: str
    prompt_digest: str | None = None
    response_digest: str | None = None
    prompt_text: str | None = None
    response_text: str | None = None

    @property
    def captured(self) -> bool:
        return self.reason is CaptureReason.CAPTURED

    def outcome_payload(self) -> dict[str, Any] | None:
        """The FS-011 payload for this capture, or ``None`` when refused.

        Carries no content fields: FS-011 refuses them, and this module
        must not launder prompt text through a renamed key.
        """
        if not self.captured:
            return None
        return {
            "logical_request_id": self.logical_request_id,
            "source": CAPTURE_SOURCE,
            "outcome": "success",
        }


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def plan_capture(config: DistillationSettings, capture: CaptureInput) -> CapturedPair:
    """Decide whether ``capture`` may be stored, and build the pair.

    Refusal order: disabled, out of scope, upstream failed, empty content.
    Redaction always runs before digesting, so a digest can never be of
    unredacted text.
    """
    base = dict(
        tenant_id=capture.tenant_id,
        route=capture.route,
        model=capture.model,
        logical_request_id=capture.logical_request_id,
    )
    if not config.enabled:
        return CapturedPair(reason=CaptureReason.DISABLED, **base)
    scope = f"{capture.tenant_id}:{capture.route}"
    if scope not in config.capture_routes:
        return CapturedPair(reason=CaptureReason.OUT_OF_SCOPE, **base)
    if not capture.succeeded:
        return CapturedPair(reason=CaptureReason.UPSTREAM_FAILED, **base)

    prompt = redact_secrets(capture.prompt_text) if config.redact else capture.prompt_text
    response = redact_secrets(capture.response_text) if config.redact else capture.response_text
    if not prompt.strip() or not response.strip():
        return CapturedPair(reason=CaptureReason.EMPTY_CONTENT, **base)

    return CapturedPair(
        reason=CaptureReason.CAPTURED,
        prompt_digest=_digest(prompt),
        response_digest=_digest(response),
        prompt_text=prompt,
        response_text=response,
        **base,
    )


__all__ = [
    "CAPTURE_SOURCE",
    "CaptureInput",
    "CaptureReason",
    "CapturedPair",
    "plan_capture",
]
