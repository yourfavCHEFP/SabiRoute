"""FS-002 Part 2: the normalized, queryable route-decision record.

The existing ``sabiroute_request_usage.routing_decisions`` JSON column stays
exactly as it is -- it remains the transport, so no reader of that column
changes and there is no dual-write consistency question to answer. This module
additionally writes one decision row and N event rows, so a decision becomes
queryable by deployment, policy and reason code instead of only readable by
opening one request's blob.

Every write here is **fail-soft**. The spec is explicit that a debugging
surface must not be able to fail the traffic it observes: a storage failure
during the normalized write must leave the response untouched and increment a
counter, never raise into the request path.

Redaction is structural rather than a post-hoc filter: the builders below can
only accept deployment identities, reason codes and policy metadata. There is
no parameter through which prompt or user content could arrive.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

logger = logging.getLogger(__name__)

#: Bumped when the record's shape changes incompatibly. Stored on every row so
#: a replay knows which reader semantics apply.
DECISION_VERSION = 1

#: The closed action vocabulary. Anything outside it is a programming error,
#: not a provider string to be stored raw.
ACTIONS: frozenset[str] = frozenset(
    {"considered", "excluded", "selected", "attempted", "failed", "succeeded"}
)


@dataclass(frozen=True, slots=True)
class DecisionEventRecord:
    """One attempt-level fact about a decision."""

    deployment_id: str | None
    action: str
    reason_code: str | None = None
    evidence_ref: str | None = None
    attempt: int = 0
    ordinal: int = 0

    def __post_init__(self) -> None:
        if self.action not in ACTIONS:
            raise ValueError(f"Unknown decision action {self.action!r}.")


@dataclass(frozen=True, slots=True)
class DecisionRecord:
    """One decision per logical request, plus the events it produced."""

    logical_request_id: str
    request_type: str | None = None
    policy_id: str | None = None
    policy_version: str | None = None
    scoring_policy_version: str | None = None
    scoring_as_of: datetime | None = None
    classifier_source: str | None = None
    requirements: tuple[str, ...] = ()
    candidates: tuple[dict[str, Any], ...] = ()
    selected_deployment: str | None = None
    selection_reason: str | None = None
    decision_version: int = DECISION_VERSION
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    events: tuple[DecisionEventRecord, ...] = ()

    def __post_init__(self) -> None:
        if not self.logical_request_id or not self.logical_request_id.strip():
            raise ValueError("DecisionRecord requires a logical_request_id.")

    def ordered_events(self) -> tuple[DecisionEventRecord, ...]:
        """Events with a monotonic ordinal assigned in insertion order.

        Ordinals are assigned here rather than by the caller so every writer
        gets a gap-free total order, and a retried write produces the same
        ordinals -- which is what makes the unique constraint idempotent.
        """
        return tuple(
            DecisionEventRecord(
                deployment_id=event.deployment_id,
                action=event.action,
                reason_code=event.reason_code,
                evidence_ref=event.evidence_ref,
                attempt=event.attempt,
                ordinal=index,
            )
            for index, event in enumerate(self.events)
        )


def redacted_candidates(
    capability_excluded: dict[str, Iterable[str]] | None,
    eligible: Iterable[str] | None = None,
    unhealthy: Iterable[str] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Build the candidate list from routing facts, nothing else.

    Deployment names and closed-vocabulary reason codes only. This function
    has no access to the request body, so nothing user-supplied can reach the
    stored record through it.
    """
    excluded = {
        name: sorted(set(reasons))
        for name, reasons in (capability_excluded or {}).items()
    }
    eligible_set = set(eligible or ())
    unhealthy_set = set(unhealthy or ())
    names = sorted(set(excluded) | eligible_set | unhealthy_set)
    return tuple(
        {
            "deployment": name,
            "eligible": name in eligible_set,
            "unhealthy": name in unhealthy_set,
            "excluded_reasons": excluded.get(name, []),
        }
        for name in names
    )


def events_from_attempts(
    attempts: Iterable[dict[str, Any]],
) -> tuple[DecisionEventRecord, ...]:
    """Convert per-attempt routing facts into ordered decision events.

    Each attempt contributes an ``attempted`` event and, when it ended, a
    terminal ``succeeded`` or ``failed`` event. Unknown failure categories map
    to a generic code rather than being stored raw, keeping the vocabulary
    closed.
    """
    events: list[DecisionEventRecord] = []
    for index, attempt in enumerate(attempts):
        attempt_number = attempt.get("attempt")
        if not isinstance(attempt_number, int):
            attempt_number = index + 1
        deployment = attempt.get("deployment")
        deployment_id = str(deployment) if deployment else None
        events.append(
            DecisionEventRecord(
                deployment_id=deployment_id,
                action="attempted",
                attempt=attempt_number,
                reason_code=_closed_reason(attempt.get("selection_reason")),
            )
        )
        outcome = str(attempt.get("outcome") or "").strip().lower()
        if outcome == "success":
            events.append(
                DecisionEventRecord(
                    deployment_id=deployment_id,
                    action="succeeded",
                    attempt=attempt_number,
                )
            )
        elif outcome:
            events.append(
                DecisionEventRecord(
                    deployment_id=deployment_id,
                    action="failed",
                    attempt=attempt_number,
                    reason_code=_closed_reason(attempt.get("failure_category")),
                )
            )
    return tuple(events)


#: Failure categories this module will store. Anything else becomes
#: ``upstream_error`` so a provider string is never persisted raw.
_CLOSED_FAILURE_CODES: frozenset[str] = frozenset(
    {
        "client_cancelled",
        "deadline_exceeded",
        "stream_interrupted",
        "upstream_error",
        "rate_limited",
        "redis_unavailable",
        "no_deployments",
        "unknown_alias",
        "budget_config_unavailable",
        "budget_output_cap_required",
        "budget_request_unsupported",
        "usage_store_unavailable",
        "request_identity_unavailable",
        "quota_exceeded",
        "evidence_missing",
        "evidence_expired",
        "evidence_conflict",
    }
)


def _closed_reason(value: Any) -> str | None:
    """Map to the closed vocabulary, or None. Never stores a raw provider string."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text in _CLOSED_FAILURE_CODES:
        return text
    # Router reason codes are already a closed shape: "<code>:<capability>".
    head = text.split(":", 1)[0]
    if head in {"unsupported", "unknown"}:
        return text
    return "upstream_error"


def write_decision(bind: Any, record: DecisionRecord) -> bool:
    """Write one decision and its events. Returns True when stored.

    Never raises: a storage failure here must not affect traffic. The caller
    keeps the JSON column, so the record is not lost -- only its queryable
    projection is.
    """
    from sqlalchemy import insert

    from .security.store import _DECISION_EVENT, _ROUTE_DECISION

    decision_id = str(uuid4())
    try:
        with bind.begin() as connection:
            connection.execute(
                insert(_ROUTE_DECISION).values(
                    decision_id=decision_id,
                    logical_request_id=record.logical_request_id,
                    decision_version=record.decision_version,
                    request_type=record.request_type,
                    policy_id=record.policy_id,
                    policy_version=record.policy_version,
                    scoring_policy_version=record.scoring_policy_version,
                    scoring_as_of=record.scoring_as_of,
                    classifier_source=record.classifier_source,
                    requirements_json_redacted=list(record.requirements),
                    candidates_json_redacted=[
                        dict(item) for item in record.candidates
                    ],
                    selected_deployment=record.selected_deployment,
                    selection_reason=record.selection_reason,
                    created_at=record.created_at,
                )
            )
            for event in record.ordered_events():
                connection.execute(
                    insert(_DECISION_EVENT).values(
                        event_id=str(uuid4()),
                        decision_id=decision_id,
                        logical_request_id=record.logical_request_id,
                        attempt=event.attempt,
                        deployment_id=event.deployment_id,
                        action=event.action,
                        reason_code=event.reason_code,
                        evidence_ref=event.evidence_ref,
                        ordinal=event.ordinal,
                        created_at=record.created_at,
                    )
                )
    except Exception:
        # Fail-soft by contract, but never silent: a dropped record is a
        # diagnostics gap the operator has to be able to see. The counter is
        # incremented by the caller; this line leaves the trace on record.
        logger.exception(
            "decision record write failed for logical_request_id=%s",
            record.logical_request_id,
        )
        return False
    return True


__all__ = [
    "ACTIONS",
    "DECISION_VERSION",
    "DecisionEventRecord",
    "DecisionRecord",
    "events_from_attempts",
    "query_decisions",
    "read_decision",
    "redacted_candidates",
    "write_decision",
]


def read_decision(bind: Any, logical_request_id: str) -> dict[str, Any] | None:
    """One decision plus its ordered events, or None when absent.

    Read-only. Returns the redacted projection only -- the stored rows never
    contain prompt or user content, so there is nothing further to strip.
    """
    from sqlalchemy import select

    from .security.store import _DECISION_EVENT, _ROUTE_DECISION

    with bind.begin() as connection:
        row = connection.execute(
            select(_ROUTE_DECISION).where(
                _ROUTE_DECISION.c.logical_request_id == logical_request_id
            )
        ).first()
        if row is None:
            return None
        events = connection.execute(
            select(_DECISION_EVENT)
            .where(_DECISION_EVENT.c.decision_id == row.decision_id)
            .order_by(_DECISION_EVENT.c.ordinal)
        ).all()
    return {
        "logical_request_id": row.logical_request_id,
        "decision_version": row.decision_version,
        "request_type": row.request_type,
        "policy_id": row.policy_id,
        "policy_version": row.policy_version,
        "scoring_policy_version": row.scoring_policy_version,
        "scoring_as_of": _iso(row.scoring_as_of),
        "classifier_source": row.classifier_source,
        "requirements": row.requirements_json_redacted or [],
        "candidates": row.candidates_json_redacted or [],
        "selected_deployment": row.selected_deployment,
        "selection_reason": row.selection_reason,
        "created_at": _iso(row.created_at),
        "events": [
            {
                "ordinal": event.ordinal,
                "attempt": event.attempt,
                "deployment": event.deployment_id,
                "action": event.action,
                "reason_code": event.reason_code,
                "evidence_ref": event.evidence_ref,
            }
            for event in events
        ],
    }


def query_decisions(
    bind: Any,
    *,
    deployment: str | None = None,
    reason_code: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    """Bounded, filtered listing of decisions. Returns (items, total).

    A deployment or reason filter matches any event in the decision, so a
    query for "everything that excluded D on evidence_expired" returns the
    whole decision rather than an orphaned event row.
    """
    from sqlalchemy import func, select

    from .security.store import _DECISION_EVENT, _ROUTE_DECISION

    filters = []
    if since is not None:
        filters.append(_ROUTE_DECISION.c.created_at >= since)
    if until is not None:
        filters.append(_ROUTE_DECISION.c.created_at <= until)
    if deployment:
        filters.append(
            _ROUTE_DECISION.c.decision_id.in_(
                select(_DECISION_EVENT.c.decision_id).where(
                    _DECISION_EVENT.c.deployment_id == deployment
                )
            )
        )
    if reason_code:
        filters.append(
            _ROUTE_DECISION.c.decision_id.in_(
                select(_DECISION_EVENT.c.decision_id).where(
                    _DECISION_EVENT.c.reason_code == reason_code
                )
            )
        )

    statement = select(_ROUTE_DECISION)
    count_statement = select(func.count()).select_from(_ROUTE_DECISION)
    for condition in filters:
        statement = statement.where(condition)
        count_statement = count_statement.where(condition)

    with bind.begin() as connection:
        total = connection.execute(count_statement).scalar_one()
        rows = connection.execute(
            statement.order_by(_ROUTE_DECISION.c.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    return (
        [
            {
                "logical_request_id": row.logical_request_id,
                "decision_version": row.decision_version,
                "request_type": row.request_type,
                "policy_id": row.policy_id,
                "selected_deployment": row.selected_deployment,
                "selection_reason": row.selection_reason,
                "created_at": _iso(row.created_at),
            }
            for row in rows
        ],
        int(total),
    )


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    moment = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return moment.isoformat()
