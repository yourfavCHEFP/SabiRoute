"""A2 — a per-request routing trace a human can open.

``RecentRequests`` (api/completions.py) answers "what just happened" with six
fields. The durable ledger answers "what did this key spend" with a row per
request. Neither answers the support question this module exists for: *why did
this particular request go where it went* — which candidates were considered,
which were excluded and on what grounds, how many attempts ran, and what each
attempt cost.

Design rules, each pinned by a test:

* **No content, ever.** No prompt, no completion, no message text, no header,
  no client address. This is a routing trace, not a transcript.
* **Bounded.** A fixed-size ring; the process is the scope and a restart is the
  boundary, exactly like ``RecentRequests``.
* **Never raises into the request path.** A tracing bug must not fail a request
  that would otherwise have succeeded.
* **Derived, not duplicated.** The explanation fields are read out of the
  attempt events the gateway already builds (``_routing_attempt_event``), so
  this log cannot disagree with the ledger about what the router decided.
"""

from __future__ import annotations

import logging
from collections import deque
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_MAX_ENTRIES = 500

#: Ordered severities. ``level=warn`` means "warn and above", matching the
#: console's ``Info+``/``Warn+`` vocabulary rather than an exact match.
_LEVEL_RANK = {"info": 1, "warn": 2, "error": 3}

#: Failure classes that are failures even when the client-facing status is 4xx.
_ERROR_CATEGORIES = frozenset(
    {"server", "timeout", "transport", "provider_unavailable", "upstream_error"}
)


def level_for(status: int, failure_category: str | None) -> str:
    """Map an outcome to one severity word. Never invents a fourth level."""
    if status >= 500 or failure_category in _ERROR_CATEGORIES:
        return "error"
    if status >= 400:
        return "warn"
    return "info"


def _explanation(attempts: list[dict[str, Any]]) -> dict[str, Any]:
    """Read the routing explanation out of the attempt events, defensively.

    Every field is optional here: a request denied before any attempt has no
    decision to explain, and saying so is more honest than an empty object
    that looks like a decision with no exclusions. Non-mapping entries are
    dropped: the gateway pads the attempt tuple to the feature count for its
    own integrity check, and a pad is not a decision.
    """
    attempts = [item for item in attempts if isinstance(item, dict)]
    if not attempts:
        return {
            "policy": None,
            "candidates": [],
            "capability_excluded": {},
            "unhealthy": [],
            "selection_reason": None,
        }
    first = attempts[0]
    candidates: list[str] = []
    for attempt in attempts:
        for name in attempt.get("candidate_deployments") or ():
            if name not in candidates:
                candidates.append(name)
    excluded: dict[str, list[str]] = {}
    for attempt in attempts:
        for name, reasons in (attempt.get("capability_excluded_deployments") or {}).items():
            merged = excluded.setdefault(name, [])
            for reason in reasons or ():
                if reason not in merged:
                    merged.append(reason)
    unhealthy: list[str] = []
    for attempt in attempts:
        for name in attempt.get("unhealthy_deployments") or ():
            if name not in unhealthy:
                unhealthy.append(name)
    return {
        "policy": first.get("routing_policy_id"),
        "candidates": candidates,
        "capability_excluded": excluded,
        "unhealthy": unhealthy,
        "selection_reason": first.get("selection_reason"),
    }


class RequestLog:
    """Bounded, newest-first record of finished requests and their routing trace."""

    __slots__ = ("_items", "_maxlen")

    def __init__(self, maxlen: int = DEFAULT_MAX_ENTRIES) -> None:
        self._maxlen = maxlen
        self._items: deque[dict[str, Any]] = deque(maxlen=maxlen)

    @property
    def capacity(self) -> int:
        return self._maxlen

    def record(
        self,
        *,
        request_id: str,
        protocol: str,
        requested_model: str | None,
        deployment: str | None,
        status: int,
        failure_category: str | None,
        tokens: tuple[int | None, int | None, int | None],
        actual_cost_usd: Decimal | None,
        latency_ms: float,
        attempts: list[dict[str, Any]],
        surface: str | None = None,
    ) -> None:
        """Append one settled request. Never raises into the request path.

        ``surface`` names the console surface that originated the call
        (TBR-17: ``playground``). It is a label on the trace, never an
        authorization input, and it defaults to the protocol.
        """
        try:
            attempts = [item for item in attempts if isinstance(item, dict)]
            detail = _explanation(attempts)
            self._items.append(
                {
                    "request_id": request_id,
                    "ts": datetime.now(UTC),
                    "level": level_for(status, failure_category),
                    "protocol": protocol,
                    "requested_model": requested_model,
                    "deployment": deployment,
                    "status": int(status),
                    "surface": surface or protocol,
                    "failure_category": failure_category,
                    "prompt_tokens": tokens[0],
                    "completion_tokens": tokens[1],
                    "total_tokens": tokens[2],
                    "actual_cost_usd": (
                        str(actual_cost_usd) if actual_cost_usd is not None else None
                    ),
                    "latency_ms": int(round(latency_ms)),
                    "attempts": len(attempts),
                    **detail,
                }
            )
        except Exception:  # pragma: no cover - tracing must never break a request
            logger.debug("request-log record failed", exc_info=True)

    def query(
        self,
        *,
        level: str = "all",
        since: datetime | None = None,
        until: datetime | None = None,
        before: datetime | None = None,
        q: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Newest first, filtered by minimum level, time floor and a literal substring.

        ``q`` matches deployment, requested model, request id and failure
        category. It never matches content, because content is never stored.
        ``until`` is the pause watermark: an upper bound on entry time, so a
        paused view stops moving while new requests keep arriving behind it.
        ``before`` is the paging cursor: strictly older than the instant given,
        so a "load more" appends the next page without re-reading the newest
        one. It is exclusive where ``until`` is inclusive, because a page that
        repeated its own boundary would duplicate a row on every click.
        """
        threshold = _LEVEL_RANK.get(level, 0)
        needle = (q or "").strip().lower()
        out: list[dict[str, Any]] = []
        for entry in reversed(self._items):
            if threshold and _LEVEL_RANK[entry["level"]] < threshold:
                continue
            if since is not None and entry["ts"] < since:
                continue
            if until is not None and entry["ts"] > until:
                continue
            if before is not None and entry["ts"] >= before:
                continue
            if needle:
                haystack = " ".join(
                    str(entry.get(field) or "")
                    for field in (
                        "deployment",
                        "requested_model",
                        "request_id",
                        "failure_category",
                    )
                ).lower()
                if needle not in haystack:
                    continue
            out.append(dict(entry))
            if len(out) >= limit:
                break
        return out

    def snapshot(self) -> list[dict[str, Any]]:
        """Newest first, unfiltered."""
        return [dict(entry) for entry in reversed(self._items)]

    def clear(self) -> None:
        self._items.clear()


def serialise(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert timestamps to ISO strings for a JSON response."""
    out: list[dict[str, Any]] = []
    for entry in entries:
        item = dict(entry)
        ts = item.get("ts")
        if isinstance(ts, datetime):
            item["ts"] = ts.isoformat(timespec="seconds")
        out.append(item)
    return out


#: Process-wide ring read by ``GET /admin/requests``.
REQUEST_LOG = RequestLog()

__all__ = ["DEFAULT_MAX_ENTRIES", "REQUEST_LOG", "RequestLog", "level_for", "serialise"]
