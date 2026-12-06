"""TBR-03 — deny-by-default tool-call filtering decision.

Slice 1 is a leaf: no MCP server, no A2A/ACP transport, no request-path hook.
The returned reasons are stable words only; tool names and arguments never
appear in a reason, log or exception from this module.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

#: Honest state for the console: slice 1 proves the decision, not the wiring.
ENFORCEMENT_STATE = "filter_unwired_first_slice"

REASON_ALLOWED = "allowed"
REASON_NOT_ALLOWED = "tool_not_allowed"
REASON_MALFORMED = "malformed_tool_call"
REASON_DUPLICATE = "duplicate_tool_call_id"


@dataclass(frozen=True, slots=True)
class ToolDecision:
    """One call's terminal decision. ``index`` is the input position."""

    index: int
    allowed: bool
    reason: str


def filter_tool_calls(
    calls: Sequence[Any], allowlist: frozenset[str]
) -> tuple[tuple[dict[str, Any], ...], tuple[ToolDecision, ...]]:
    """Filter proposed calls without mutating any input object.

    A call is admitted only when it is a mapping with a non-empty string
    ``id`` and ``name``, its name is in the explicit allowlist, and its id has
    not already been admitted. An empty allowlist denies everything.
    """
    accepted: list[dict[str, Any]] = []
    decisions: list[ToolDecision] = []
    seen: set[str] = set()
    for index, call in enumerate(calls):
        if not isinstance(call, Mapping):
            decisions.append(ToolDecision(index, False, REASON_MALFORMED))
            continue
        call_id = call.get("id")
        name = call.get("name")
        if not isinstance(call_id, str) or not call_id:
            decisions.append(ToolDecision(index, False, REASON_MALFORMED))
            continue
        if not isinstance(name, str) or not name:
            decisions.append(ToolDecision(index, False, REASON_MALFORMED))
            continue
        if name not in allowlist:
            decisions.append(ToolDecision(index, False, REASON_NOT_ALLOWED))
            continue
        if call_id in seen:
            decisions.append(ToolDecision(index, False, REASON_DUPLICATE))
            continue
        seen.add(call_id)
        accepted.append(dict(call))
        decisions.append(ToolDecision(index, True, REASON_ALLOWED))
    return tuple(accepted), tuple(decisions)


__all__ = [
    "ENFORCEMENT_STATE",
    "REASON_ALLOWED",
    "REASON_DUPLICATE",
    "REASON_MALFORMED",
    "REASON_NOT_ALLOWED",
    "ToolDecision",
    "filter_tool_calls",
]
