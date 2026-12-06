"""TBR-06 — durable, tenant-keyed batch job state.

The tenant key is the existing admin/project key's ``project_id``: it is the
same boundary the request path already uses, not a new credential type. Only
opaque ids, specs, states and timestamps reach PostgreSQL; a secret-shaped
spec is refused before any SQL is issued. There is no TTL sweep and no HTTP
route: deletion is an explicit admin-authenticated call on this adapter.
"""

from __future__ import annotations

import hmac
import os
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import (
    Column,
    DateTime,
    MetaData,
    String,
    Table,
    create_engine,
    delete,
    insert,
    select,
    update,
)
from sqlalchemy.engine import Engine

from .batch import Job, JobState

_JOB_STATES = frozenset(state.value for state in JobState)
_METADATA = MetaData()
_JOBS = Table(
    "sabiroute_batch_jobs",
    _METADATA,
    Column("tenant_id", String(128), primary_key=True),
    Column("job_id", String(64), primary_key=True),
    Column("spec", String(4096), nullable=False),
    Column("state", String(16), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)
#: Read-only view of the existing key table, used to resolve the tenant from
#: an existing admin key. It is never created or written by this adapter.
_KEYS = Table(
    "sabiroute_api_keys",
    MetaData(),
    Column("project_id", String(128)),
)
_SECRET_SHAPED = re.compile(
    r"(sr_live_[a-f0-9]{24}|sk-[A-Za-z0-9]{16,}|Bearer\s+\S+"
    r"|(?:api[_-]?key|password|secret)\s*[:=])",
    re.IGNORECASE,
)


class UnknownTenantError(ValueError):
    """A job store was opened for a tenant with no existing admin key."""


class JobStore(Protocol):
    """Storage contract used by :class:`~sabiroute.jobs.batch.JobQueue`."""

    def known_tenants(self) -> frozenset[str]: ...

    def load(self, tenant_id: str, job_id: str) -> JobRecord | None: ...

    def save(self, tenant_id: str, job: Job) -> None: ...

    def list(self, tenant_id: str) -> tuple[JobRecord, ...]: ...

    def delete(self, tenant_id: str, job_id: str, *, admin_key: str) -> bool: ...


@dataclass(frozen=True, slots=True)
class JobRecord:
    """Persisted job plus the timestamps the in-memory model does not carry."""

    tenant_id: str
    job_id: str
    spec: str
    state: JobState
    created_at: datetime
    updated_at: datetime

    def as_job(self) -> Job:
        return Job(self.job_id, self.spec, self.state)


def ensure_schema(engine: Engine) -> None:
    """Create only this adapter's job table; never touch the key table."""
    _JOBS.create(engine, checkfirst=True)


def _connect(database_url: str, engine: Engine | None) -> Engine:
    if engine is not None:
        return engine
    url = database_url
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    elif url.startswith("postgres://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgres://")
    return create_engine(url, pool_pre_ping=True)


def _check_tenant(tenant_id: str) -> str:
    if not isinstance(tenant_id, str) or not tenant_id:
        raise ValueError("tenant_id must be a non-empty string")
    return tenant_id


def _check_spec(spec: str) -> str:
    if not isinstance(spec, str) or not spec:
        raise ValueError("spec must be a non-empty string")
    if _SECRET_SHAPED.search(spec):
        raise ValueError("spec contains a secret-shaped value")
    return spec


def _require_admin(admin_key: str) -> None:
    expected = os.environ.get("SABIROUTE_ADMIN_KEY")
    if not expected or not isinstance(admin_key, str) or not hmac.compare_digest(
        expected, admin_key
    ):
        raise PermissionError("job deletion requires the admin key")


class PostgresJobStore:
    """PostgreSQL-backed job store behind the project's SQLAlchemy conventions.

    Tests may inject a SQLite engine; production uses the database URL from
    ``SABIROUTE_JOB_DATABASE_URL`` (or the ``SABIROUTE_TEST_PG_URL`` pattern).
    """

    def __init__(
        self, database_url: str | None = None, engine: Engine | None = None
    ) -> None:
        url = (
            database_url
            or os.environ.get("SABIROUTE_JOB_DATABASE_URL")
            or os.environ.get("SABIROUTE_TEST_PG_URL")
            or ""
        )
        if not url and engine is None:
            raise ValueError("a database URL or engine is required")
        self.engine = _connect(url, engine)
        ensure_schema(self.engine)

    def close(self) -> None:
        self.engine.dispose()

    def known_tenants(self) -> frozenset[str]:
        """Tenants with an existing admin/project key in the shared database."""
        with self.engine.connect() as connection:
            rows: Sequence[str] = (
                connection.execute(select(_KEYS.c.project_id)).scalars().all()
            )
        return frozenset(str(row) for row in rows if row)

    def load(self, tenant_id: str, job_id: str) -> JobRecord | None:
        _check_tenant(tenant_id)
        with self.engine.connect() as connection:
            row = connection.execute(
                select(_JOBS).where(
                    _JOBS.c.tenant_id == tenant_id, _JOBS.c.job_id == job_id
                )
            ).mappings().one_or_none()
        return None if row is None else self._record(row)

    def save(self, tenant_id: str, job: Job) -> None:
        _check_tenant(tenant_id)
        _check_spec(job.spec)
        if job.state.value not in _JOB_STATES:
            raise ValueError("unknown job state")
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            existing = connection.execute(
                select(_JOBS.c.created_at).where(
                    _JOBS.c.tenant_id == tenant_id, _JOBS.c.job_id == job.id
                )
            ).scalar_one_or_none()
            values: dict[str, Any] = {
                "spec": job.spec,
                "state": job.state.value,
                "updated_at": now,
            }
            if existing is None:
                connection.execute(
                    insert(_JOBS).values(
                        tenant_id=tenant_id,
                        job_id=job.id,
                        created_at=now,
                        **values,
                    )
                )
            else:
                connection.execute(
                    update(_JOBS)
                    .where(
                        _JOBS.c.tenant_id == tenant_id, _JOBS.c.job_id == job.id
                    )
                    .values(**values)
                )

    def list(self, tenant_id: str) -> tuple[JobRecord, ...]:
        _check_tenant(tenant_id)
        with self.engine.connect() as connection:
            rows = (
                connection.execute(
                    select(_JOBS)
                    .where(_JOBS.c.tenant_id == tenant_id)
                    .order_by(_JOBS.c.job_id)
                )
                .mappings()
                .all()
            )
        return tuple(self._record(row) for row in rows)

    def delete(self, tenant_id: str, job_id: str, *, admin_key: str) -> bool:
        _require_admin(admin_key)
        _check_tenant(tenant_id)
        with self.engine.begin() as connection:
            result = connection.execute(
                delete(_JOBS).where(
                    _JOBS.c.tenant_id == tenant_id, _JOBS.c.job_id == job_id
                )
            )
        return result.rowcount > 0

    @staticmethod
    def _record(row: Any) -> JobRecord:
        return JobRecord(
            tenant_id=row["tenant_id"],
            job_id=row["job_id"],
            spec=row["spec"],
            state=JobState(row["state"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )


__all__ = [
    "JobRecord",
    "JobStore",
    "PostgresJobStore",
    "UnknownTenantError",
    "ensure_schema",
]
