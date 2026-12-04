"""A6 — the compression pipeline, measured instead of claimed.

``request_transform`` already implements the whole pipeline and ships dark:
``OptimizationPolicy.enabled`` defaults to ``False``, so ``run`` returns the
original messages untouched. What was missing is not the transform — it is any
way to see what it *would* do without flipping the flag for every client.

This module answers that in one call: run the pipeline under a given policy and
report tokens before and after, which messages would be dropped, and the reason
nothing happened when nothing happened. Two properties make it safe to expose:

* **It changes nothing.** ``run`` is pure over its inputs; the endpoint builds
  its own policy value and never writes ``state.optimization``.
* **It refuses to guess.** When the token counter declines (a multimodal or
  otherwise unmeasurable request), savings are reported as ``null``, never as
  zero — the same rule the cost table follows.
"""

from __future__ import annotations

import logging
from typing import Any

from ..capabilities import Capability
from ..config.validation import OptimizationPolicy
from .pipeline import default_token_counter, run

_PREVIEW_LOGGER = logging.getLogger("sabiroute.request_transform.preview")


def _saved(before: int | None, after: int | None) -> dict[str, Any]:
    if before is None or after is None:
        return {"before": before, "after": after, "saved": None, "saved_percent": None}
    saved = before - after
    percent = round(100.0 * saved / before, 1) if before else None
    return {"before": before, "after": after, "saved": saved, "saved_percent": percent}


def preview(
    messages: list[dict[str, Any]],
    *,
    policy: OptimizationPolicy,
    required_capabilities: frozenset[Capability] = frozenset(),
    request_id: str = "preview",
) -> dict[str, Any]:
    """Run the pipeline once and describe the difference, without applying it."""
    outcome = run(
        messages=messages,
        policy=policy,
        required_capabilities=required_capabilities,
        request_id=request_id,
        logger=_PREVIEW_LOGGER,
    )

    before = default_token_counter(messages)
    after = default_token_counter(outcome.messages)
    record = outcome.record

    return {
        "policy": {
            "enabled": policy.enabled,
            "strategy": policy.strategy,
            "version": policy.version,
            "max_ratio": policy.max_ratio,
        },
        "bypassed": outcome.bypass.bypassed,
        "bypass_reason": outcome.bypass.reason,
        "fallback_reason": record.fallback_reason if record is not None else None,
        "messages": {
            "before": len(messages),
            "after": len(outcome.messages),
            "dropped": len(messages) - len(outcome.messages),
            "changed": outcome.messages != messages,
        },
        "tokens": _saved(before, after),
        "effective": {
            "shrunk": outcome.effective.shrunk if outcome.effective is not None else None,
            "policy_id": (
                outcome.effective.policy_id if outcome.effective is not None else None
            ),
        },
        "messages_preview": outcome.messages,
        "definitions": {
            "bypassed": (
                "True means the pipeline declined to run; the messages are "
                "byte-identical to the input."
            ),
            "tokens.saved": (
                "null when the request is unmeasurable (e.g. multimodal). "
                "Never reported as zero."
            ),
        },
    }


__all__ = ["preview"]
