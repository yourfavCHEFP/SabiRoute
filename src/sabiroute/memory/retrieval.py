"""FS-006 phase 35 — retrieval assembly for cross-client memory injection.

``assemble`` is the only function the request path calls. It reads the
project's settings and its accepted facts from the durable store, applies
the scope filter *before* truncation so no filtered block is ever charged,
and hands the surviving blocks to ``build_injection_payload`` with the
project's declared capabilities and canaries.

Units, stated once (D9, plan rev 7 work item 1):

- ``cost(record) = ceil(len(record.encode("utf-8")) / 4)`` — the **cost
  unit** is quarter-bytes. The retrieval ``cap`` lives in this unit.
- ``estimate_input_tokens`` (``security/budgets.py``) is **byte-based**.
  The two are different units and are never added directly. The only
  conversion between them is ``memory_cap = 4 * cap`` in the request path,
  because ``reserved_tokens`` is byte-based.

A store failure degrades to zero facts and logs the exception category only
(ADR-001 rule 16, D4): no content ever reaches a log or an exception.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from math import ceil
from typing import Any

from ..config.models import SabiRouteConfig
from .injection import UNTRUSTED_LABEL, _scope_allowed, build_injection_payload
from .lifecycle import accepted_facts, get_settings
from .trust import Capability, MemoryBlock, MemoryScope, can_read, encode_block

logger = logging.getLogger(__name__)

#: FS-006 hard ceiling: "at most 800 tokens" (D3). Enforced at settings
#: write (``put_settings``) and again at read as defence in depth.
HARD_TOKEN_CAP = 800


@dataclass(frozen=True, slots=True)
class RetrievalOutcome:
    """One retrieval decision.

    ``tokens_used`` is in the cost unit (quarter-bytes) and covers the
    encoded block records only — the label is charged against the cap but
    is not part of ``tokens_used``'s reported sum. ``reason`` is a stable
    category, never fact content.
    """

    injected: bool
    payload: str | None = None
    included_ids: tuple[str, ...] = ()
    tokens_used: int = 0
    reason: str = "disabled"


def estimate_block_tokens(record: str) -> int:
    """Cost of one encoded record in the cost unit (quarter-bytes).

    The one documented function for the cap arithmetic (plan rev 7, work
    item 1). Deterministic by construction (D1): no tokenizer dependency.
    """
    return ceil(len(record.encode("utf-8")) / 4)


def memory_cap_bytes(settings: dict[str, Any]) -> int:
    """Reservation size in bytes for a settings row: ``4 * cap`` (D9).

    ``reserved_tokens`` is byte-based (``estimate_input_tokens``), the cap
    is in quarter-bytes; this is the one and only conversion.
    """
    cap = min(int(settings["max_injected_tokens"]), HARD_TOKEN_CAP)
    return 4 * cap


def assemble(
    engine: Any,
    config: SabiRouteConfig,
    project_id: str,
    now: datetime | None = None,
) -> RetrievalOutcome:
    """Build the injection payload for one project, or explain the refusal.

    Canaries come from ``config.memory_policy[project_id].memory_canaries``
    inside the call, so the caller cannot pass a different set than the one
    the config declares (R5 H1). An absent policy entry means no policy:
    empty canary tuple and no injection.
    """
    settings = get_settings(engine, project_id=project_id)
    if not settings["enabled"]:
        return RetrievalOutcome(injected=False, reason="disabled")

    policy = config.memory_policy.get(project_id)
    if policy is None:
        return RetrievalOutcome(injected=False, reason="policy_absent")

    try:
        capabilities = frozenset(Capability(name) for name in policy.capabilities)
    except ValueError:
        logger.warning("memory_capability_invalid project=%s", project_id)
        return RetrievalOutcome(injected=False, reason="capability_invalid")

    if not can_read(capabilities):
        return RetrievalOutcome(injected=False, reason="no_can_read")

    canaries = tuple(policy.memory_canaries)

    if engine is None:
        logger.warning("memory_store_unavailable category=EngineMissing")
        return RetrievalOutcome(injected=False, reason="store_unavailable")

    try:
        facts = accepted_facts(engine, project_id=project_id, now=now)
    except Exception as exc:  # degrade, never carry content (D4, rule 16)
        logger.warning(
            "memory_store_unavailable category=%s", type(exc).__name__
        )
        return RetrievalOutcome(injected=False, reason="store_unavailable")

    blocks: list[MemoryBlock] = []
    for fact in facts:
        accepted_at = fact.get("accepted_at")
        if accepted_at is None:
            # A null value skips the fact (work item 1): it is never
            # injected, and the skip is not an error.
            continue
        try:
            parsed = datetime.fromisoformat(accepted_at)
        except ValueError:
            continue
        source = fact.get("proposed_by") or fact.get("source_client") or "unknown"
        blocks.append(
            MemoryBlock(
                text=fact["content"],
                source=source,
                # A model-proposed fact is eligible under ASSIGN, the only
                # scope a model may write (ADR-001 §4.1).
                scope=(
                    MemoryScope.ASSIGN if source == "model" else MemoryScope.PROJECT
                ),
                created_on=parsed.date(),
                fact_id=fact["fact_id"],
            )
        )

    # Scope filtering runs BEFORE truncation (R4 H2): a filtered block is
    # never charged, so the payload cannot shrink for no reason.
    eligible = [
        block for block in blocks if _scope_allowed(block.scope, block.source)
    ]
    if not eligible:
        return RetrievalOutcome(injected=False, reason="no_facts")

    cap = min(int(settings["max_injected_tokens"]), HARD_TOKEN_CAP)
    label_cost = estimate_block_tokens(UNTRUSTED_LABEL)
    tokens_used = 0
    included: list[MemoryBlock] = []
    for block in eligible:
        cost = estimate_block_tokens(encode_block(block))
        # Prefix semantics (work item 1): the first fact that does not fit
        # ends the walk; a later smaller fact is not pulled forward and a
        # fact is never split.
        if tokens_used + label_cost + cost > cap:
            break
        tokens_used += cost
        included.append(block)

    if not included:
        return RetrievalOutcome(injected=False, reason="no_facts", tokens_used=0)

    outcome = build_injection_payload(included, capabilities, canaries)
    if not outcome.injected:
        # The only remaining refusal is a surviving canary: fail closed.
        return RetrievalOutcome(injected=False, reason="canary_refused")

    return RetrievalOutcome(
        injected=True,
        payload=outcome.payload,
        included_ids=outcome.included_ids,
        tokens_used=tokens_used,
        reason="ok",
    )


__all__ = [
    "HARD_TOKEN_CAP",
    "RetrievalOutcome",
    "assemble",
    "estimate_block_tokens",
    "memory_cap_bytes",
]