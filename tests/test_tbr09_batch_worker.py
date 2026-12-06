"""TBR-09 — bounded worker, default off, terminal failures, one egress path."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text

from sabiroute.jobs.batch import JobQueue, JobState
from sabiroute.jobs.store import PostgresJobStore
from sabiroute.jobs.worker import JobWorker, WorkerSettings

TENANT = "tenant-a"


def _store() -> PostgresJobStore:
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE sabiroute_api_keys (project_id VARCHAR(128))")
        )
        connection.execute(
            text("INSERT INTO sabiroute_api_keys (project_id) VALUES (:tenant)"),
            {"tenant": TENANT},
        )
    return PostgresJobStore(engine=engine)


def _request() -> Request:
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/v1/chat/completions",
            "raw_path": b"/v1/chat/completions",
            "query_string": b"",
            "headers": [],
        }
    )


def _worker(store: PostgresJobStore, pipeline: Any) -> JobWorker:
    return JobWorker(
        queue=JobQueue(8, store=store, tenant_id=TENANT),
        store=store,
        tenant_id=TENANT,
        pipeline=pipeline,
        request_factory=lambda _: _request(),
        model="primary",
    )


def test_worker_is_default_off_and_bounded() -> None:
    settings = WorkerSettings()
    assert settings.enabled is False
    assert (settings.concurrency, settings.poll_interval_seconds) == (2, 1.0)
    for invalid in ({"concurrency": 3}, {"poll_interval_seconds": 0}):
        try:
            WorkerSettings(**invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(f"invalid settings accepted: {invalid}")


def test_pipeline_is_the_only_executor_and_fifo_is_preserved() -> None:
    store = _store()
    seen: list[str] = []
    queue = JobQueue(8, store=store, tenant_id=TENANT)
    first, _ = queue.submit("first")
    second, _ = queue.submit("second")

    async def pipeline(payload: Any, request: Any) -> JSONResponse:
        del request
        seen.append(payload.messages[0]["content"])
        return JSONResponse(status_code=200, content={"ok": True})

    worker = _worker(store, pipeline)

    async def run() -> None:
        assert await worker.tick() == 2
        await asyncio.gather(*worker._running)

    asyncio.run(run())
    assert seen == ["first", "second"]
    assert [job["state"] for job in worker.queue.list()] == [
        JobState.SUCCEEDED.value,
        JobState.SUCCEEDED.value,
    ]
    assert worker.failure_categories == {}


def test_budget_rejection_is_terminal_and_not_retried() -> None:
    store = _store()
    queue = JobQueue(8, store=store, tenant_id=TENANT)
    job_id, _ = queue.submit("over budget")
    calls = 0

    async def pipeline(payload: Any, request: Any) -> JSONResponse:
        nonlocal calls
        calls += 1
        del payload, request
        return JSONResponse(
            status_code=400,
            content={"error": {"type": "budget_exceeded", "message": "no budget"}},
        )

    worker = _worker(store, pipeline)

    async def run() -> None:
        assert await worker.tick() == 1
        await asyncio.gather(*worker._running)
        assert await worker.tick() == 0

    asyncio.run(run())
    assert worker.queue.get(job_id)["state"] == JobState.FAILED.value  # type: ignore[union-attr]
    assert worker.failure_categories[job_id] == "budget_exceeded"
    assert calls == 1


def test_worker_has_no_http_routes() -> None:
    from sabiroute.main import create_app

    app = create_app()
    paths = {
        getattr(route, "path", "")
        for route in app.routes
        if getattr(route, "path", "").startswith("/v1/jobs")
    }
    assert paths == set()
