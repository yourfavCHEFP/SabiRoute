"""The freshness contract, asserted at the HTTP boundary.

Every admin read endpoint that feeds the console states when its snapshot was
produced and how long it stays current. These tests pin that contract, because
its whole purpose is that the client stops deciding staleness for itself: if
the headers disappear, the console silently reverts to a hardcoded threshold
and a poll-interval change quietly redefines "stale".

Fully synthetic: no live provider calls and no database.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.api.freshness import (
    HEALTH_MAX_AGE_SECONDS,
    RECENT_MAX_AGE_SECONDS,
    SNAPSHOT_AT_HEADER,
    SNAPSHOT_MAX_AGE_HEADER,
    USAGE_MAX_AGE_SECONDS,
)
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

ADMIN_KEY = "test-admin-secret-for-freshness"

TODAY = datetime.now(UTC).date()
YESTERDAY = TODAY - timedelta(days=1)


@pytest.fixture
def client(monkeypatch):
    store = InMemoryApiKeyStore()
    state = build_gateway_state(
        config=make_config(),
        client=StubLiteLLMClient(),
        key_store=store,
    )
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    with TestClient(create_app(state=state)) as c:
        yield c


def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


def assert_declares_freshness(response, expected_max_age: int) -> None:
    assert SNAPSHOT_AT_HEADER in response.headers
    assert SNAPSHOT_MAX_AGE_HEADER in response.headers
    assert response.headers[SNAPSHOT_MAX_AGE_HEADER] == str(expected_max_age)

    # The instant must be timezone-aware: a naive timestamp would be read in
    # the browser's zone and silently shift every "as of" on the page.
    produced = datetime.fromisoformat(response.headers[SNAPSHOT_AT_HEADER])
    assert produced.tzinfo is not None
    assert produced.utcoffset() is not None

    # A max age of zero would make every panel stale the instant it arrives.
    assert int(response.headers[SNAPSHOT_MAX_AGE_HEADER]) > 0


def test_health_states_when_its_snapshot_was_produced(client):
    response = client.get("/admin/health", headers=headers())
    assert response.status_code == 200
    assert_declares_freshness(response, HEALTH_MAX_AGE_SECONDS)


def test_daily_declares_its_own_max_age(client):
    response = client.get(
        "/admin/usage/daily",
        params={"from": YESTERDAY.isoformat(), "to": TODAY.isoformat()},
        headers=headers(),
    )
    assert response.status_code == 200
    assert_declares_freshness(response, USAGE_MAX_AGE_SECONDS)


def test_recent_requests_declare_a_shorter_max_age_than_the_ledger(client):
    response = client.get("/admin/requests/recent", headers=headers())
    assert response.status_code == 200
    assert_declares_freshness(response, RECENT_MAX_AGE_SECONDS)
    # The request ring ages faster than a daily aggregate; one shared max age
    # would have to be wrong for one of them, which is the defect this fixes.
    assert RECENT_MAX_AGE_SECONDS < USAGE_MAX_AGE_SECONDS


def test_freshness_metadata_is_not_in_the_payload(client):
    """``/admin/health`` is keyed by deployment name.

    A ``since`` field in the body would collide with a deployment that happens
    to be called ``since``, so freshness stays in headers.
    """
    response = client.get("/admin/health", headers=headers())
    body = response.json()
    assert isinstance(body, dict)
    assert SNAPSHOT_AT_HEADER not in body
    assert SNAPSHOT_MAX_AGE_HEADER not in body
