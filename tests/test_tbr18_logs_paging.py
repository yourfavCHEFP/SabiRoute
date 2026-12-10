"""TBR-18 slice 4: the paging cursor behind the logs view's Load More.

The console half is a button; what the backend owes it is a cursor that
returns entries *strictly* older than the one given, so a page never repeats
its own boundary row. These tests pin that, and that paging through the whole
ring yields every entry exactly once.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import quote

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.monitoring.request_log import REQUEST_LOG, RequestLog

ADMIN_KEY = "tbr18-logs-admin-secret-not-a-real-credential"
HEADERS = {"Authorization": f"Bearer {ADMIN_KEY}"}

def _record(log: RequestLog, request_id: str, *, at: datetime | None = None) -> None:
    log.record(
        request_id=request_id,
        protocol="chat_completions",
        requested_model="primary",
        deployment="primary",
        status=200,
        failure_category=None,
        tokens=(4, 6, 10),
        actual_cost_usd=None,
        latency_ms=12.0,
        attempts=[{"candidate_deployments": ["primary"]}],
    )
    if at is not None:
        log._items[-1]["ts"] = at

@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state = build_gateway_state(
        config=make_config(),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    return TestClient(create_app(state=state))

# --- the cursor is exclusive ---------------------------------------------

def test_before_excludes_the_boundary_row() -> None:
    log = RequestLog(maxlen=10)
    base = datetime.now(UTC)
    for i in range(3):
        _record(log, f"r{i}", at=base - timedelta(minutes=i))

    page = log.query(before=base - timedelta(minutes=1))
    assert [e["request_id"] for e in page] == ["r2"]

def test_paging_yields_every_entry_exactly_once() -> None:
    log = RequestLog(maxlen=10)
    base = datetime.now(UTC)
    # r0 is the oldest and r5 the newest, so insertion order and time order
    # agree -- which is what the ring guarantees in production.
    for i in range(6):
        _record(log, f"r{i}", at=base - timedelta(minutes=5 - i))

    seen: list[str] = []
    cursor: datetime | None = None
    for _ in range(10):
        page = log.query(before=cursor, limit=2)
        if not page:
            break
        seen.extend(e["request_id"] for e in page)
        cursor = page[-1]["ts"]

    assert seen == ["r5", "r4", "r3", "r2", "r1", "r0"]
    assert len(seen) == len(set(seen))

def test_before_and_until_compose() -> None:
    log = RequestLog(maxlen=10)
    base = datetime.now(UTC)
    for i in range(5):
        _record(log, f"r{i}", at=base - timedelta(minutes=i))

    # r0 is newest. until drops r0; before drops everything at or newer than
    # base-3, which leaves only r4.
    page = log.query(
        until=base - timedelta(minutes=1),
        before=base - timedelta(minutes=3),
    )
    assert [e["request_id"] for e in page] == ["r4"]

# --- HTTP contract --------------------------------------------------------

def test_before_is_echoed_and_applied(client: TestClient) -> None:
    tag = "tbr18-logs-paging"
    base = datetime.now(UTC)
    for i in range(3):
        _record(REQUEST_LOG, f"{tag}-{i}", at=base - timedelta(minutes=i))

    cursor = quote((base - timedelta(minutes=1)).isoformat(), safe="")
    with client:
        payload = client.get(
            f"/admin/requests?q={tag}&before={cursor}",
            headers=HEADERS,
        ).json()

    assert payload["before"] == (base - timedelta(minutes=1)).isoformat()
    assert [e["request_id"] for e in payload["items"]] == [f"{tag}-2"]

def test_invalid_before_is_422(client: TestClient) -> None:
    with client:
        response = client.get("/admin/requests?before=not-a-time", headers=HEADERS)
    assert response.status_code == 422
    assert response.json()["detail"]["error"]["type"] == "invalid_since"

def test_before_definition_is_stated(client: TestClient) -> None:
    with client:
        payload = client.get("/admin/requests", headers=HEADERS).json()
    assert "strictly older" in payload["definitions"]["before"]
