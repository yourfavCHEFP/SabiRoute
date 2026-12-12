"""P-7 slice 3 (phase 55) — submit / poll / cancel / pause over HTTP.

Per ``docs/planning/parking-lot/P-7_batch_scheduler.md`` §3:

* Submit, poll, cancel and pause are first-class verbs.
* The queue is the FS-013 store — no second store.
* Off unless ``queue.enabled`` is set.
* A refusal is typed, never a silent success.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
)
from fastapi.testclient import TestClient

from sabiroute.config.models import QueueSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "test-admin-p7-jobs-secret"


def _app(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, *, enabled: bool) -> Any:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    config = make_config().model_copy(
        update={
            "queue": QueueSettings(enabled=enabled, path=str(tmp_path / "queue.db"), ttl_hours=24.0)
        }
    )
    client = StubLiteLLMClient()
    state = build_gateway_state(config=config, client=client, key_store=InMemoryApiKeyStore())
    app = create_app(state=state)
    app.state.stub_client = client
    app.state.test_key = provision_test_key(state)
    return app


def _submit_body(key: str = "job-1") -> dict[str, Any]:
    return {
        "idempotency_key": key,
        "body": {"model": "primary", "messages": [{"role": "user", "content": "hi"}]},
    }


def _admin(app: Any) -> dict[str, str]:
    """Admin key for the operator, client key for the job's scope."""
    return {
        "Authorization": f"Bearer {ADMIN_KEY}",
        "X-SabiRoute-Client-Key": app.state.test_key,
    }


def test_the_job_surface_is_off_unless_the_queue_is_enabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=False)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        response = client.post("/admin/jobs", json=_submit_body(), headers=_admin(app))

    assert response.status_code == 503
    assert response.json()["detail"]["error"]["type"] == "queue_disabled"


def test_submit_poll_pause_resume_cancel(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        submitted = client.post("/admin/jobs", json=_submit_body(), headers=_admin(app))
        assert submitted.status_code == 201
        job = submitted.json()["job"]
        job_id = job["job_id"]
        assert job["state"] == "queued"

        polled = client.get(f"/admin/jobs/{job_id}", headers=_admin(app))
        assert polled.status_code == 200
        assert polled.json()["job"]["job_id"] == job_id

        paused = client.post(f"/admin/jobs/{job_id}/pause", headers=_admin(app))
        assert paused.status_code == 200
        assert paused.json()["job"]["state"] == "paused"

        resumed = client.post(f"/admin/jobs/{job_id}/resume", headers=_admin(app))
        assert resumed.status_code == 200
        assert resumed.json()["job"]["state"] == "queued"

        cancelled = client.post(f"/admin/jobs/{job_id}/cancel", headers=_admin(app))
        assert cancelled.status_code == 200
        assert cancelled.json()["job"]["state"] == "cancelled"

        listed = client.get("/admin/jobs", headers=_admin(app))
        assert listed.status_code == 200
        assert [row["job_id"] for row in listed.json()["jobs"]] == [job_id]


def test_resubmitting_the_same_key_returns_the_same_job(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        first = client.post("/admin/jobs", json=_submit_body(), headers=_admin(app))
        second = client.post("/admin/jobs", json=_submit_body(), headers=_admin(app))

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["job"]["job_id"] == second.json()["job"]["job_id"]


def test_polling_an_unknown_job_is_a_typed_404(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        response = client.get("/admin/jobs/nope", headers=_admin(app))

    assert response.status_code == 404
    assert response.json()["detail"]["error"]["type"] == "job_not_found"


def test_a_cancelled_job_cannot_be_paused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        job_id = client.post("/admin/jobs", json=_submit_body(), headers=_admin(app)).json()["job"][
            "job_id"
        ]
        client.post(f"/admin/jobs/{job_id}/cancel", headers=_admin(app))
        refused = client.post(f"/admin/jobs/{job_id}/pause", headers=_admin(app))

    assert refused.status_code >= 400
    assert refused.json()["detail"]["error"]["type"].startswith("job_")


def test_the_job_routes_require_admin(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        assert client.get("/admin/jobs").status_code in (401, 403)


def test_the_stored_body_is_redacted_not_raw(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    app = _app(monkeypatch, tmp_path, enabled=True)
    secret = "sk-live-should-not-be-stored"
    body = {
        "idempotency_key": "job-secret",
        "body": {
            "model": "primary",
            "messages": [{"role": "user", "content": "hi"}],
            "api_key": secret,
        },
    }
    with TestClient(app, headers={"Authorization": f"Bearer {app.state.test_key}"}) as client:
        submitted = client.post("/admin/jobs", json=body, headers=_admin(app))
        listed = client.get("/admin/jobs", headers=_admin(app))

    assert submitted.status_code == 201
    assert secret not in repr(listed.json())
    assert secret not in (tmp_path / "queue.db").read_bytes().decode("latin-1")
