"""P-7 slice 2 (phase 55) — the scheduler: bounded concurrency, per-job gates.

Per ``docs/planning/parking-lot/P-7_batch_scheduler.md`` §3:

* Bounded concurrency; a test proves the cap.
* Budgets and health are enforced per job.
* No second queue store.
"""

from __future__ import annotations

import threading
import time
from decimal import Decimal
from pathlib import Path

import pytest

from sabiroute.queue.jobs import JobFacade
from sabiroute.queue.scheduler import BatchScheduler, SchedulerConfig
from sabiroute.queue.store import QueueStore


def _facade(tmp_path: Path, jobs: int = 6) -> JobFacade:
    facade = JobFacade(QueueStore(tmp_path / "q.db"))
    for i in range(jobs):
        result = facade.submit(
            idempotency_key=f"job-{i}",
            scope="acme",
            body={"prompt": f"p{i}"},
        )
        assert result.accepted, result
    return facade


def test_the_concurrency_cap_is_never_exceeded(tmp_path: Path) -> None:
    scheduler = BatchScheduler(
        _facade(tmp_path), config=SchedulerConfig(max_concurrency=2)
    )
    lock = threading.Lock()
    in_flight = 0
    peak = 0

    def slow(entry) -> bool:
        nonlocal in_flight, peak
        with lock:
            in_flight += 1
            peak = max(peak, in_flight)
        time.sleep(0.05)
        with lock:
            in_flight -= 1
        return True

    report = scheduler.run_pending(slow)

    assert report.attempted == 6
    assert report.delivered == 6
    assert peak <= 2
    assert report.max_in_flight_observed <= 2


def test_a_cap_of_one_runs_serially(tmp_path: Path) -> None:
    scheduler = BatchScheduler(
        _facade(tmp_path, jobs=3), config=SchedulerConfig(max_concurrency=1)
    )

    report = scheduler.run_pending(lambda entry: True)

    assert report.delivered == 3
    assert report.max_in_flight_observed == 1


def test_a_failing_executor_is_counted_not_raised(tmp_path: Path) -> None:
    scheduler = BatchScheduler(_facade(tmp_path))

    def broken(entry) -> bool:
        raise RuntimeError("provider down")

    report = scheduler.run_pending(broken)

    assert report.attempted == 6
    assert report.failed == 6
    assert report.delivered == 0


def test_a_false_result_is_a_failure(tmp_path: Path) -> None:
    scheduler = BatchScheduler(_facade(tmp_path, jobs=2))

    report = scheduler.run_pending(lambda entry: False)

    assert report.failed == 2


def test_an_unhealthy_job_is_refused_before_the_executor(tmp_path: Path) -> None:
    calls: list[str] = []
    scheduler = BatchScheduler(
        _facade(tmp_path, jobs=3),
        healthy=lambda entry: entry.idempotency_key != "job-1",
    )

    report = scheduler.run_pending(lambda e: calls.append(e.queue_id) or True)

    assert len(report.refused) == 1
    assert report.attempted == 2
    assert len(calls) == 2


def test_an_over_budget_job_is_refused_before_the_executor(tmp_path: Path) -> None:
    scheduler = BatchScheduler(
        _facade(tmp_path, jobs=3),
        config=SchedulerConfig(max_cost_per_job_usd=Decimal("0.50")),
        cost_of=lambda e: (
            Decimal("0.10") if e.idempotency_key == "job-0" else Decimal("9.99")
        ),
    )

    report = scheduler.run_pending(lambda entry: True)

    assert report.attempted == 1
    assert len(report.refused) == 2


def test_max_jobs_per_run_bounds_the_run(tmp_path: Path) -> None:
    scheduler = BatchScheduler(
        _facade(tmp_path), config=SchedulerConfig(max_jobs_per_run=2)
    )

    assert scheduler.run_pending(lambda e: True).attempted == 2


def test_a_paused_job_is_never_run(tmp_path: Path) -> None:
    facade = _facade(tmp_path, jobs=2)
    entries = facade._store.entries(state="pending")
    facade.pause(entries[1].queue_id)
    scheduler = BatchScheduler(facade)

    report = scheduler.run_pending(lambda e: True)

    assert report.attempted == 1
    assert scheduler.pending_count() == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_concurrency": 0},
        {"max_jobs_per_run": 0},
        {"max_cost_per_job_usd": Decimal("-1")},
    ],
)
def test_an_invalid_config_is_refused(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        SchedulerConfig(**kwargs)


def test_the_report_carries_no_bodies(tmp_path: Path) -> None:
    scheduler = BatchScheduler(_facade(tmp_path, jobs=1))

    payload = scheduler.run_pending(lambda e: True).as_dict()

    assert "body" not in str(payload)
    assert set(payload) == {
        "attempted",
        "delivered",
        "failed",
        "refused",
        "job_ids",
        "max_in_flight_observed",
    }
