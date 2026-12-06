"""TBR-04 — bounded, deterministic, no worker and no automatic retry."""

from __future__ import annotations

import pytest

from sabiroute.jobs.batch import (
    ACCEPTED,
    FULL,
    NOT_PENDING,
    NOT_RUNNING,
    UNKNOWN_JOB,
    JobQueue,
    JobState,
)


def test_capacity_is_enforced_and_order_is_fifo() -> None:
    queue = JobQueue(2)

    first, first_status = queue.submit("first")
    second, second_status = queue.submit("second")
    third, third_status = queue.submit("third")

    assert (first_status, second_status, third_status) == (ACCEPTED, ACCEPTED, FULL)
    assert third is None
    assert [item["spec"] for item in queue.list()] == ["first", "second"]
    assert [item["id"] for item in queue.list()] == [first, second]


def test_ids_are_deterministic_across_queues() -> None:
    left = JobQueue(2)
    right = JobQueue(2)
    assert [left.submit(x)[0] for x in ("a", "b")] == [
        right.submit(x)[0] for x in ("a", "b")
    ]


def test_terminal_states_are_terminal() -> None:
    queue = JobQueue(1)
    job_id, _ = queue.submit("work")

    assert queue.start(job_id) == ACCEPTED
    assert queue.fail(job_id) == ACCEPTED
    assert queue.succeed(job_id) == NOT_RUNNING
    assert queue.start(job_id) == NOT_PENDING
    assert queue.cancel(job_id) == NOT_RUNNING
    assert queue.get(job_id)["state"] == JobState.FAILED.value  # type: ignore[union-attr]


def test_invalid_transitions_and_unknown_jobs_are_refused() -> None:
    queue = JobQueue(1)
    job_id, _ = queue.submit("work")

    assert queue.succeed(job_id) == NOT_RUNNING
    assert queue.start("job-999999") == UNKNOWN_JOB
    assert queue.get("job-999999") is None


def test_invalid_capacity_and_spec_are_rejected() -> None:
    with pytest.raises(ValueError):
        JobQueue(0)
    with pytest.raises(ValueError):
        JobQueue(1).submit("")
