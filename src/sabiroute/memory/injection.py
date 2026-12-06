"""TBR-10 — memory injection into the final system block.

Injection belongs here so it cannot be used by tools: only the gateway's
final system block receives memory. Every payload is built with
``encode_block`` (delimiters escaped by the trust primitive) and checked
against ``redact_canaries`` so a canary secret never reaches the model or
a log. Injection stays inert until a project opts in through config; with
capabilities empty the gateway output remains byte-identical.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..config.models import SabiRouteConfig
from .trust import (
    Capability,
    MemoryBlock,
    MemoryScope,
    encode_block,
    redact_canaries,
)

#: Header the admin surface and tests may inspect. It never carries text:
#: the presence of the header only says memory was injected.
INJECTION_HEADER = "X-SabiRoute-Memory"

#: A model block may only ever target ASSIGN (ADR-001 §4.1, D-10-B).
_MODEL_SCOPE = MemoryScope.ASSIGN


class MemoryInjectionError(RuntimeError):
    """Injection refused by policy. Carries no block text."""


@dataclass(frozen=True, slots=True)
class InjectionOutcome:
    """One injection decision: whether it produced a payload, and the payload."""

    injected: bool
    payload: str | None = None
    injected_count: int = 0


def _scope_allowed(scope: MemoryScope, source: str) -> bool:
    """ADR-001 §4.1: ``assign`` is the only scope a model can write."""
    if source != "model":
        return scope in (MemoryScope.USER, MemoryScope.PROJECT, MemoryScope.ASSIGN)
    return scope is _MODEL_SCOPE


def build_injection_payload(
    blocks: list[MemoryBlock],
    capabilities: frozenset[Capability],
    canaries: tuple[str, ...] = (),
) -> InjectionOutcome:
    """Render eligible stored blocks into the final system-block payload.

    A block is eligible when its scope matches its source (models only
    ``assign``) and the project opted into ``can_read``. The payload is the
    concatenation of ``encode_block`` outputs; if a canary survives in it,
    the whole injection is refused (fail closed) and ``injected`` is False.
    """
    if Capability.CAN_READ not in capabilities:
        return InjectionOutcome(injected=False)

    eligible = [
        block for block in blocks if _scope_allowed(block.scope, block.source)
    ]
    if not eligible:
        return InjectionOutcome(injected=False)

    payload = "".join(encode_block(block) for block in eligible)
    if redact_canaries(payload, canaries) != payload:
        return InjectionOutcome(injected=False)
    return InjectionOutcome(
        injected=True, payload=payload, injected_count=len(eligible)
    )


def memory_payload_for_request(
    config: SabiRouteConfig,
    project_id: str,
    blocks: list[MemoryBlock],
    canaries: tuple[str, ...] = (),
) -> InjectionOutcome:
    """Resolve the project's memory capabilities and build the payload.

    Absent config means empty capabilities, which means no injection and a
    byte-identical request path.
    """
    policy = config.memory_policy.get(project_id)
    capabilities = (
        frozenset(Capability(name) for name in policy.capabilities)
        if policy is not None
        else frozenset()
    )
    return build_injection_payload(blocks, capabilities, canaries)


__all__ = [
    "INJECTION_HEADER",
    "InjectionOutcome",
    "MemoryInjectionError",
    "build_injection_payload",
    "memory_payload_for_request",
]
