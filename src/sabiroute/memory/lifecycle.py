"""FS-006 phase 34 — durable memory facts with lifecycle controls.

Storage lives in the existing PostgreSQL (or test SQLite) database beside the
other SabiRoute tables, created additively by ``ensure_schema``. Every function
here takes an explicit ``now`` so tests are deterministic, and no exception or
log message ever carries fact content.

Trust posture comes from ADR-001 and the FS-006 acceptance:

- A client key can propose; only an admin principal can accept.
- A proposal is never visible to injection until accepted.
- Editing a fact resets it to ``proposed`` (Q3) and keeps the prior row for
  audit via ``supersedes``.
- Deletion is a status flip; the retention sweep purges expired content.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from ..security.store import _MEMORY_FACTS, _MEMORY_SETTINGS

#: FS-006 hard bound: 500 characters per fact.
MAX_FACT_CHARS = 500

#: ADR-001 defaults.
DEFAULT_RETENTION_DAYS = 90
DEFAULT_MAX_INJECTED_TOKENS = 800

#: Fact statuses. ``proposed`` and ``superseded`` extend the spec's
#: ``accepted|deleted`` pair with the two states the accepted Q1/Q3 defaults
#: require: proposals exist before acceptance, and an edit demotes the fact.
STATUS_PROPOSED = "proposed"
STATUS_ACCEPTED = "accepted"
STATUS_DELETED = "deleted"
STATUS_SUPERSEDED = "superseded"

_LIVE_STATUSES = (STATUS_PROPOSED, STATUS_ACCEPTED, STATUS_SUPERSEDED)


class LifecycleError(RuntimeError):
    """A lifecycle misuse (oversize fact, duplicate, unknown id).

    Never carries fact content — only the failure kind.
    """

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


def content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _new_fact_id() -> str:
    return str(uuid.uuid4())


def _as_utc(value: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes; treat them as UTC so comparisons
    with the aware ``now`` values never raise."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def _iso(value: datetime | None) -> str | None:
    """ISO-8601 text for a nullable timestamp, or None when absent."""
    normalized = _as_utc(value)
    return normalized.isoformat() if normalized is not None else None



def _row_to_dict(row: Any) -> dict[str, Any]:
    return {
        "fact_id": row.fact_id,
        "project_id": row.project_id,
        "content": row.content,
        "content_hash": row.content_hash,
        "status": row.status,
        "source_client": row.source_client,
        "proposed_by": row.proposed_by,
        "accepted_by": row.accepted_by,
        "accepted_at": _iso(row.accepted_at),
        "expires_at": _iso(row.expires_at),
        "supersedes": row.supersedes,
        "created_at": _iso(row.created_at),
    }


def _fetch(connection: Any, fact_id: str) -> Any:
    row = connection.execute(
        select(_MEMORY_FACTS).where(_MEMORY_FACTS.c.fact_id == fact_id)
    ).first()
    if row is None:
        raise LifecycleError("fact_not_found")
    return row


def propose(
    engine: Any,
    *,
    project_id: str,
    content: str,
    source_client: str,
    proposed_by: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Store a proposed fact. Never auto-accepted (FS-006 Q1)."""
    now = now or datetime.now(UTC)
    if not content or len(content) > MAX_FACT_CHARS:
        raise LifecycleError("fact_oversize")
    digest = content_hash(content)
    with engine.begin() as connection:
        existing = connection.execute(
            select(_MEMORY_FACTS).where(
                _MEMORY_FACTS.c.project_id == project_id,
                _MEMORY_FACTS.c.content_hash == digest,
                _MEMORY_FACTS.c.status.in_(_LIVE_STATUSES),
            )
        ).first()
        if existing is not None:
            raise LifecycleError("duplicate_fact")
        fact_id = _new_fact_id()
        connection.execute(
            _MEMORY_FACTS.insert().values(
                fact_id=fact_id,
                project_id=project_id,
                content=content,
                content_hash=digest,
                status=STATUS_PROPOSED,
                source_client=source_client,
                proposed_by=proposed_by,
                accepted_by=None,
                accepted_at=None,
                expires_at=None,
                supersedes=None,
                created_at=now,
            )
        )
        row = _fetch(connection, fact_id)
        return _row_to_dict(row)


def accept(
    engine: Any,
    *,
    fact_id: str,
    accepted_by: str,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Admin acceptance: only ``proposed`` facts can be accepted."""
    now = now or datetime.now(UTC)
    with engine.begin() as connection:
        row = _fetch(connection, fact_id)
        if row.status != STATUS_PROPOSED:
            raise LifecycleError("not_proposed")
        expires_at = now + timedelta(days=retention_days)
        connection.execute(
            _MEMORY_FACTS.update()
            .where(_MEMORY_FACTS.c.fact_id == fact_id)
            .values(
                status=STATUS_ACCEPTED,
                accepted_by=accepted_by,
                accepted_at=now,
                expires_at=expires_at,
            )
        )
        row = _fetch(connection, fact_id)
        return _row_to_dict(row)


def edit(
    engine: Any,
    *,
    fact_id: str,
    content: str,
    edited_by: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Edit content: new row, new hash, prior row kept, status back to
    ``proposed`` (FS-006 Q3 — an edit requires re-acceptance)."""
    now = now or datetime.now(UTC)
    if not content or len(content) > MAX_FACT_CHARS:
        raise LifecycleError("fact_oversize")
    with engine.begin() as connection:
        old = _fetch(connection, fact_id)
        if old.status in (STATUS_DELETED, STATUS_SUPERSEDED):
            raise LifecycleError("not_editable")
        new_id = _new_fact_id()
        connection.execute(
            _MEMORY_FACTS.update()
            .where(_MEMORY_FACTS.c.fact_id == fact_id)
            .values(status=STATUS_SUPERSEDED)
        )
        connection.execute(
            _MEMORY_FACTS.insert().values(
                fact_id=new_id,
                project_id=old.project_id,
                content=content,
                content_hash=content_hash(content),
                status=STATUS_PROPOSED,
                source_client=old.source_client,
                proposed_by=edited_by,
                accepted_by=None,
                accepted_at=None,
                expires_at=None,
                supersedes=fact_id,
                created_at=now,
            )
        )
        row = _fetch(connection, new_id)
        return _row_to_dict(row)


def delete_fact(engine: Any, *, fact_id: str) -> dict[str, Any]:
    """Soft delete: a status flip; content is purged by the retention sweep."""
    with engine.begin() as connection:
        _fetch(connection, fact_id)
        connection.execute(
            _MEMORY_FACTS.update()
            .where(_MEMORY_FACTS.c.fact_id == fact_id)
            .values(status=STATUS_DELETED)
        )
        row = _fetch(connection, fact_id)
        return _row_to_dict(row)


def delete_project_facts(engine: Any, *, project_id: str) -> int:
    """Delete every live fact for one project. Returns the flipped count."""
    with engine.begin() as connection:
        result = connection.execute(
            _MEMORY_FACTS.update()
            .where(
                _MEMORY_FACTS.c.project_id == project_id,
                _MEMORY_FACTS.c.status.in_(_LIVE_STATUSES),
            )
            .values(status=STATUS_DELETED)
        )
        return int(result.rowcount or 0)


def list_facts(
    engine: Any,
    *,
    project_id: str,
    include_deleted: bool = False,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Facts for one project. Expired rows are dropped at read time even
    before the sweep runs (FS-006 failure mode: retention sweep fails)."""
    now = now or datetime.now(UTC)
    with engine.connect() as connection:
        stmt = select(_MEMORY_FACTS).where(_MEMORY_FACTS.c.project_id == project_id)
        if not include_deleted:
            stmt = stmt.where(_MEMORY_FACTS.c.status != STATUS_DELETED)
        rows = connection.execute(stmt).all()
    out = []
    for row in rows:
        expires_at = _as_utc(row.expires_at)
        if (
            expires_at is not None
            and expires_at < now
            and row.status == STATUS_ACCEPTED
        ):
            continue
        out.append(_row_to_dict(row))
    out.sort(key=lambda item: item["created_at"] or "")
    return out


def accepted_facts(
    engine: Any, *, project_id: str, now: datetime | None = None
) -> list[dict[str, Any]]:
    """Accepted, unexpired facts ordered by ``accepted_at`` ascending — the
    order injection will use in phase 35."""
    facts = [
        fact
        for fact in list_facts(engine, project_id=project_id, now=now)
        if fact["status"] == STATUS_ACCEPTED
    ]
    facts.sort(key=lambda item: item["accepted_at"] or "")
    return facts


def export_jsonl(engine: Any, *, project_id: str, now: datetime | None = None) -> str:
    """JSON lines export of accepted facts with provenance (FS-006 API)."""
    lines = [
        json.dumps(fact, sort_keys=True)
        for fact in accepted_facts(engine, project_id=project_id, now=now)
    ]
    return "\n".join(lines) + ("\n" if lines else "")


def get_settings(engine: Any, *, project_id: str) -> dict[str, Any]:
    """Project memory settings. An absent row means disabled (ADR-001)."""
    with engine.connect() as connection:
        row = connection.execute(
            select(_MEMORY_SETTINGS).where(
                _MEMORY_SETTINGS.c.project_id == project_id
            )
        ).first()
    if row is None:
        return {
            "project_id": project_id,
            "enabled": False,
            "retention_days": DEFAULT_RETENTION_DAYS,
            "max_injected_tokens": DEFAULT_MAX_INJECTED_TOKENS,
        }
    return {
        "project_id": row.project_id,
        "enabled": bool(row.enabled),
        "retention_days": int(row.retention_days),
        "max_injected_tokens": int(row.max_injected_tokens),
    }


def put_settings(
    engine: Any,
    *,
    project_id: str,
    enabled: bool,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    max_injected_tokens: int = DEFAULT_MAX_INJECTED_TOKENS,
) -> dict[str, Any]:
    if retention_days < 1:
        raise LifecycleError("invalid_retention")
    # FS-006 phase 35 (work item 6): the hard ceiling is enforced at write.
    # Retrieval keeps ``min(max_injected_tokens, 800)`` as defence in depth.
    if max_injected_tokens < 1 or max_injected_tokens > DEFAULT_MAX_INJECTED_TOKENS:
        raise LifecycleError("invalid_token_cap")
    with engine.begin() as connection:
        existing = connection.execute(
            select(_MEMORY_SETTINGS).where(
                _MEMORY_SETTINGS.c.project_id == project_id
            )
        ).first()
        if existing is None:
            connection.execute(
                _MEMORY_SETTINGS.insert().values(
                    project_id=project_id,
                    enabled=enabled,
                    retention_days=retention_days,
                    max_injected_tokens=max_injected_tokens,
                )
            )
        else:
            connection.execute(
                _MEMORY_SETTINGS.update()
                .where(_MEMORY_SETTINGS.c.project_id == project_id)
                .values(
                    enabled=enabled,
                    retention_days=retention_days,
                    max_injected_tokens=max_injected_tokens,
                )
            )
    return get_settings(engine, project_id=project_id)


def sweep_expired(engine: Any, *, now: datetime | None = None) -> int:
    """Retention sweep: hard-delete expired accepted facts and purged
    deleted content. Returns rows removed."""
    now = now or datetime.now(UTC)
    with engine.begin() as connection:
        rows = connection.execute(select(_MEMORY_FACTS)).all()
        removed = 0
        for row in rows:
            expires_at = _as_utc(row.expires_at)
            expired = expires_at is not None and expires_at < now
            purged = row.status == STATUS_DELETED
            if expired or purged:
                connection.execute(
                    _MEMORY_FACTS.delete().where(
                        _MEMORY_FACTS.c.fact_id == row.fact_id
                    )
                )
                removed += 1
        return removed


__all__ = [
    "DEFAULT_MAX_INJECTED_TOKENS",
    "DEFAULT_RETENTION_DAYS",
    "MAX_FACT_CHARS",
    "LifecycleError",
    "STATUS_ACCEPTED",
    "STATUS_DELETED",
    "STATUS_PROPOSED",
    "STATUS_SUPERSEDED",
    "accept",
    "accepted_facts",
    "content_hash",
    "delete_fact",
    "delete_project_facts",
    "edit",
    "export_jsonl",
    "get_settings",
    "list_facts",
    "propose",
    "put_settings",
    "sweep_expired",
]
