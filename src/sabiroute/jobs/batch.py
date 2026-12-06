"""TBR-04 — bounded batch job state machine, now with optional TBR-06 storage.

Without a store this remains the in-memory state machine slice 1 proved. With
one, every transition is persisted and a new instance rehydrates the same jobs;
neither mode submits work or calls a provider.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
 from .store import JobStore

TERMINAL = frozenset({"succeeded", "failed", "cancelled"})

FULL = "full"
ACCEPTED = "accepted"
UNKNOWN_JOB = "unknown_job"
NOT_PENDING = "not_pending"
NOT_RUNNING = "not_running"


class JobState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class Job:
    id: str
    spec: str
    state: JobState


class JobQueue:
    """FIFO, fixed capacity, deterministic ids, no implicit transitions."""

    def __init__(
        self,
        capacity: int,
        *,
        store: JobStore | None = None,
        tenant_id: str | None = None,
    ) -> None:
        if not isinstance(capacity, int) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        if (store is None) != (tenant_id is None):
            raise ValueError("store and tenant_id must be supplied together")
        self.capacity = capacity
        self.store = store
        self.tenant_id = tenant_id
        self._jobs: dict[str, Job] = {}
        self._counter = 0
        if store is not None and tenant_id is not None:
            from .store import UnknownTenantError

            if tenant_id not in store.known_tenants():
                raise UnknownTenantError(f"unknown tenant: {tenant_id}")
            for record in store.list(tenant_id):
                self._jobs[record.job_id] = record.as_job()
                suffix = record.job_id.rsplit("-", 1)[-1]
                if suffix.isdigit():
                    self._counter = max(self._counter, int(suffix))

    def _persist(self, job: Job) -> None:
        if self.store is not None and self.tenant_id is not None:
            self.store.save(self.tenant_id, job)

    def _replace(self, job_id: str, state: JobState) -> str:
        job = self._jobs.get(job_id)
        if job is None and self.store is not None and self.tenant_id is not None:
            record = self.store.load(self.tenant_id, job_id)
            if record is not None:
                job = record.as_job()
                self._jobs[job_id] = job
        if job is None:
            return UNKNOWN_JOB
        if job.state.value in TERMINAL:
            return NOT_PENDING if state is JobState.RUNNING else NOT_RUNNING
        if state is JobState.RUNNING and job.state is not JobState.PENDING:
            return NOT_PENDING
        if state is not JobState.RUNNING and job.state is not JobState.RUNNING:
            return NOT_RUNNING
        job = Job(job.id, job.spec, state)
        self._jobs[job_id] = job
        self._persist(job)
        return ACCEPTED

    def submit(self, spec: str) -> tuple[str | None, str]:
        if not isinstance(spec, str) or not spec:
            raise ValueError("spec must be a non-empty string")
        if len(self._jobs) >= self.capacity:
            return None, FULL
        self._counter += 1
        job_id = f"job-{self._counter:06d}"
        job = Job(job_id, spec, JobState.PENDING)
        self._jobs[job_id] = job
        self._persist(job)
        return job_id, ACCEPTED

    def start(self, job_id: str) -> str:
        return self._replace(job_id, JobState.RUNNING)

    def succeed(self, job_id: str) -> str:
        return self._replace(job_id, JobState.SUCCEEDED)

    def fail(self, job_id: str) -> str:
        return self._replace(job_id, JobState.FAILED)

    def cancel(self, job_id: str) -> str:
        return self._replace(job_id, JobState.CANCELLED)

    def get(self, job_id: str) -> dict[str, Any] | None:
        job = self._jobs.get(job_id)
        return None if job is None else {"id": job.id, "spec": job.spec, "state": job.state.value}

    def list(self) -> tuple[dict[str, Any], ...]:
        """FIFO order by id, which is the deterministic submission sequence."""
        return tuple(self.get(job_id) for job_id in sorted(self._jobs))  # type: ignore[misc]


__all__ = [
    "ACCEPTED",
    "FULL",
    "Job",
    "JobQueue",
    "JobState",
    "NOT_PENDING",
    "NOT_RUNNING",
    "UNKNOWN_JOB",
]
