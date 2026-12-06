"""TBR-07 — terminal tool-call policy for the projected response path.

The decision is made after translation and fallback resolution, immediately
before the client sees a tool call. Provider requests are untouched. Tool names
and arguments never appear in a header, reason, log or audit row: only stable
reason words and counts cross this boundary.
"""

from __future__ import annotations

import json
import logging
from collections import deque
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from typing import Any

from ..config.models import SabiRouteConfig
from .tool_firewall import ToolDecision, filter_tool_calls

logger = logging.getLogger(__name__)

ENFORCEMENT_STATE = "filter_wired_tbr07"
HEADER_DECISIONS = "X-Sabiroute-Tool-Decisions"
HEADER_DENIALS = "X-Sabiroute-Tool-Denials"
STREAM_HEADER = "X-Sabiroute-Tool-Filter"
CATEGORY_CONFIGURATION = "configuration_error"
CATEGORY_INTERNAL = "sabiroute_internal"


class ToolPolicyError(RuntimeError):
    """A SabiRoute-side filter failure, never a provider failure."""

    def __init__(self, message: str, *, category: str = CATEGORY_INTERNAL) -> None:
        super().__init__(message)
        self.category = category


@dataclass(frozen=True, slots=True)
class AuditRow:
    """One bounded, content-free audit record for denied tool calls."""

    project_id: str
    request_id: str
    allowed: int
    denied: int
    reasons: tuple[str, ...]


class ToolAuditLog:
    """Process-local bounded ring; recording never raises into a request."""

    def __init__(self, maxlen: int = 500) -> None:
        self._rows: deque[AuditRow] = deque(maxlen=maxlen)

    def record(
        self,
        *,
        project_id: str,
        request_id: str,
        decisions: tuple[ToolDecision, ...],
    ) -> AuditRow | None:
        denied = tuple(
            decision.reason for decision in decisions if not decision.allowed
        )
        if not denied:
            return None
        row = AuditRow(
            project_id=project_id,
            request_id=request_id,
            allowed=sum(1 for decision in decisions if decision.allowed),
            denied=len(denied),
            reasons=tuple(sorted(set(denied))),
        )
        try:
            self._rows.append(row)
        except Exception:  # pragma: no cover - defensive tracing boundary
            logger.warning("tool audit row dropped")
        return row

    def snapshot(self) -> tuple[AuditRow, ...]:
        return tuple(self._rows)


def allowlist_for(
    config: SabiRouteConfig, project_id: str | None
) -> frozenset[str] | None:
    """Resolve the project's allowlist; ``None`` means no policy is configured.

    Absence preserves the pre-TBR-07 path. A configured policy with an empty
    allowlist denies every tool call; a configuration failure also denies all.
    """
    if not isinstance(project_id, str) or not project_id:
        raise ToolPolicyError(
            "tool policy has no authenticated project",
            category=CATEGORY_CONFIGURATION,
        )
    try:
        policy = config.tool_policy.get(project_id)
    except Exception as exc:
        raise ToolPolicyError(
            "tool policy configuration could not be read",
            category=CATEGORY_CONFIGURATION,
        ) from exc
    if policy is None:
        return None
    try:
        return frozenset(policy.allowlist)
    except Exception as exc:
        raise ToolPolicyError(
            "tool policy allowlist could not be read",
            category=CATEGORY_CONFIGURATION,
        ) from exc


def _flatten(call: Mapping[str, Any]) -> dict[str, Any]:
    function = call.get("function")
    function = function if isinstance(function, Mapping) else {}
    return {
        "id": call.get("id"),
        "name": function.get("name"),
        "arguments": function.get("arguments", ""),
    }


def apply_to_body(
    body: dict[str, Any], allowlist: frozenset[str]
) -> tuple[dict[str, Any], tuple[ToolDecision, ...]]:
    """Filter every projected chat-completions `tool_calls` list in place.

    The chat body is the single projection all four protocol surfaces share,
    so this is the only place a proposed tool call becomes visible to a client.
    """
    decisions: list[ToolDecision] = []
    choices = body.get("choices")
    if not isinstance(choices, list):
        return body, ()
    for choice in choices:
        if not isinstance(choice, Mapping):
            continue
        message = choice.get("message")
        if not isinstance(message, dict):
            continue
        calls = message.get("tool_calls")
        if not isinstance(calls, list):
            continue
        flat = tuple(
            _flatten(call) if isinstance(call, Mapping) else call for call in calls
        )
        accepted, decided = filter_tool_calls(flat, allowlist)
        rebuilt: list[dict[str, Any]] = []
        for position, call in enumerate(accepted):
            original = flat[decided[position].index]
            rebuilt.append(
                {
                    "id": call["id"],
                    "type": "function",
                    "function": {
                        "name": call["name"],
                        "arguments": call["arguments"],
                    },
                }
            )
            if isinstance(original, Mapping):
                for key, value in original.items():
                    if key not in {"id", "name", "arguments", "function"}:
                        rebuilt[-1][key] = value
        message["tool_calls"] = rebuilt
        decisions.extend(decided)
    return body, tuple(decisions)


def decision_headers(decisions: tuple[ToolDecision, ...]) -> dict[str, str]:
    """Stable, content-free trace in the existing X-Sabiroute vocabulary."""
    if not decisions:
        return {}
    allowed = sum(1 for decision in decisions if decision.allowed)
    denied = len(decisions) - allowed
    headers = {HEADER_DECISIONS: f"allowed={allowed},denied={denied}"}
    if denied:
        reasons = sorted(
            {decision.reason for decision in decisions if not decision.allowed}
        )
        headers[HEADER_DENIALS] = ",".join(reasons)
    return headers


async def filter_stream_frames(
    frames: AsyncIterator[bytes],
    *,
    allowlist: frozenset[str],
    audit: ToolAuditLog | None = None,
    project_id: str,
    request_id: str,
) -> AsyncIterator[bytes]:
    """Buffer tool-call deltas and emit only complete, admitted calls.

    Text, usage and non-tool frames pass through in order. A tool call is
    emitted once, as one terminal delta, after all its fragments arrive; a
    denied call is never emitted. `[DONE]` is held until buffering resolves so
    no admitted call can land after the stream's terminal frame.
    """
    buffered: dict[Any, dict[str, Any]] = {}
    terminal: bytes | None = None
    async for frame in frames:
        text = (
            frame.decode("utf-8", errors="replace")
            if isinstance(frame, bytes)
            else str(frame)
        )
        if "[DONE]" in text:
            terminal = frame
            continue
        chunk: Any = None
        for line in text.splitlines():
            if not line.startswith("data:"):
                continue
            try:
                chunk = json.loads(line[5:].strip())
            except json.JSONDecodeError:
                chunk = None
            break
        choices = chunk.get("choices") if isinstance(chunk, Mapping) else None
        delta = (
            choices[0].get("delta")
            if isinstance(choices, list)
            and choices
            and isinstance(choices[0], Mapping)
            else None
        )
        calls = delta.get("tool_calls") if isinstance(delta, Mapping) else None
        if not isinstance(calls, list) or not calls:
            yield frame
            continue
        for call in calls:
            if not isinstance(call, Mapping):
                continue
            index = call.get("index")
            item = buffered.setdefault(index, {"id": "", "name": "", "arguments": ""})
            if isinstance(call.get("id"), str):
                item["id"] = call["id"]
            function = call.get("function")
            if isinstance(function, Mapping):
                if isinstance(function.get("name"), str):
                    item["name"] = function["name"]
                if isinstance(function.get("arguments"), str):
                    item["arguments"] += function["arguments"]

    candidates = [
        item
        for _, item in sorted(buffered.items(), key=lambda pair: str(pair[0]))
    ]
    accepted, decisions = filter_tool_calls(candidates, allowlist)
    if audit is not None:
        audit.record(project_id=project_id, request_id=request_id, decisions=decisions)
    for position, call in enumerate(accepted):
        source = candidates[decisions[position].index]
        emitted = json.dumps(
            {
                "choices": [
                    {
                        "index": 0,
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": position,
                                    "id": call["id"],
                                    "type": "function",
                                    "function": {
                                        "name": call["name"],
                                        "arguments": source["arguments"],
                                    },
                                }
                            ]
                        },
                    }
                ]
            },
            separators=(",", ":"),
        )
        yield f"data: {emitted}\n\n".encode()
    if terminal is not None:
        yield terminal


__all__ = [
    "CATEGORY_CONFIGURATION",
    "CATEGORY_INTERNAL",
    "ENFORCEMENT_STATE",
    "HEADER_DECISIONS",
    "HEADER_DENIALS",
    "STREAM_HEADER",
    "AuditRow",
    "ToolAuditLog",
    "ToolPolicyError",
    "allowlist_for",
    "apply_to_body",
    "decision_headers",
    "filter_stream_frames",
]
