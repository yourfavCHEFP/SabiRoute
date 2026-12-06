"""TBR-04 — bounded in-memory batch job state machine.

No worker, persistence, sockets or provider calls exist in slice 1. The queue
exists to prove the state transitions and capacity rule before an HTTP surface
or an execution plane is added.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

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

    def __init__(self, capacity: int) -> None:
        if not isinstance(capacity, int) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self.capacity = capacity
        self._jobs: dict[str, Job] = {}
        self._counter = 0

    def _replace(self, job_id: str, state: JobState) -> str:
        job = self._jobs.get(job_id)
        if job is None:
            return UNKNOWN_JOB
        if job.state.value in TERMINAL:
            return NOT_PENDING if state is JobState.RUNNING else NOT_RUNNING
        if state is JobState.RUNNING and job.state is not JobState.PENDING:
            return NOT_PENDING
        if state is not JobState.RUNNING and job.state is not JobState.RUNNING:
            return NOT_RUNNING
        self._jobs[job_id] = Job(job.id, job.spec, state)
        return ACCEPTED

    def submit(self, spec: str) -> tuple[str | None, str]:
        if not isinstance(spec, str) or not spec:
            raise ValueError("spec must be a non-empty string")
        if len(self._jobs) >= self.capacity:
            return None, FULL
        self._counter += 1
        job_id = f"job-{self._counter:06d}"
        self._jobs[job_id] = Job(job_id, spec, JobState.PENDING)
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
