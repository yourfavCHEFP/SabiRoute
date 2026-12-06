"""TBR-06 — tenant-keyed persistence, fail-closed startup, manual deletion."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, select, text

from sabiroute.jobs.batch import (
    ACCEPTED,
    FULL,
    NOT_PENDING,
    JobQueue,
    JobState,
)
from sabiroute.jobs.store import (
    _JOBS,
    PostgresJobStore,
    UnknownTenantError,
)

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


def test_round_trip_survives_new_queue_and_preserves_fifo() -> None:
    store = _store()
    queue = JobQueue(2, store=store, tenant_id=TENANT)
    first, first_status = queue.submit("first")
    second, _ = queue.submit("second")
    assert queue.submit("third")[1] == FULL
    assert first_status == ACCEPTED
    assert queue.start(first) == ACCEPTED
    assert queue.succeed(first) == ACCEPTED

    reloaded = JobQueue(3, store=store, tenant_id=TENANT)
    assert [item["spec"] for item in reloaded.list()] == ["first", "second"]
    assert reloaded.get(first)["state"] == JobState.SUCCEEDED.value  # type: ignore[union-attr]
    assert reloaded.start(first) == NOT_PENDING
    next_id, _ = reloaded.submit("third")
    assert next_id == "job-000003"
    assert reloaded.start(second) == ACCEPTED
    store.close()


def test_unknown_tenant_and_incomplete_wiring_fail_closed() -> None:
    store = _store()
    with pytest.raises(UnknownTenantError):
        JobQueue(1, store=store, tenant_id="tenant-b")
    with pytest.raises(ValueError):
        JobQueue(1, store=store)
    with pytest.raises(ValueError):
        JobQueue(1, tenant_id=TENANT)
    store.close()


def test_secret_shaped_spec_never_reaches_the_store() -> None:
    store = _store()
    queue = JobQueue(2, store=store, tenant_id=TENANT)
    with pytest.raises(ValueError, match="secret-shaped"):
        queue.submit("api_key=sr_live_0123456789abcdef01234567")
    with store.engine.connect() as connection:
        assert connection.execute(select(_JOBS.c.job_id)).scalars().all() == []
    store.close()


def test_delete_is_manual_and_admin_authenticated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _store()
    queue = JobQueue(1, store=store, tenant_id=TENANT)
    job_id, _ = queue.submit("work")
    assert not hasattr(queue, "delete")
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", "test-admin-key")
    with pytest.raises(PermissionError):
        store.delete(TENANT, job_id, admin_key="wrong")
    assert store.delete(TENANT, job_id, admin_key="test-admin-key") is True
    assert store.load(TENANT, job_id) is None
    assert JobQueue(1, store=store, tenant_id=TENANT).list() == ()
    store.close()


def test_without_store_behavior_is_unchanged() -> None:
    queue = JobQueue(1)
    job_id, status = queue.submit("work")
    assert status == ACCEPTED
    assert queue.list() == (
        {"id": job_id, "spec": "work", "state": JobState.PENDING.value},
    )


@pytest.mark.skipif(
    not os.environ.get("SABIROUTE_TEST_PG_URL"),
    reason="SABIROUTE_TEST_PG_URL is unset",
)
def test_optional_postgres_gate() -> None:
    store = PostgresJobStore(os.environ["SABIROUTE_TEST_PG_URL"])
    assert store.engine.dialect.name == "postgresql"
    store.close()
