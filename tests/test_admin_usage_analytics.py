"""HTTP contract for the read-only usage analytics endpoints.

Covers auth, the empty-ledger honesty path, response shape, window validation,
and the six-field Recent Requests payload. Fully synthetic: no live provider
calls and no database.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.keys import RequestUsageEvent

ADMIN_KEY = "test-admin-secret-for-usage-analytics"


def make_event(
    *,
    request_id: str,
    created_at: datetime,
    final_status: int | None = 200,
    total_tokens: int | None = 10,
    requested_alias: str = "sabiroute-openai",
    final_deployment: str | None = "sabiroute-openai",
    failure_category: str | None = None,
    key_id: str = "key-1",
) -> RequestUsageEvent:
    return RequestUsageEvent(
        request_id=request_id,
        key_id=key_id,
        project_id="project-1",
        created_at=created_at,
        requested_alias=requested_alias,
        final_deployment=final_deployment,
        final_status=final_status,
        prompt_tokens=4 if total_tokens is not None else None,
        completion_tokens=6 if total_tokens is not None else None,
        total_tokens=total_tokens,
        failure_category=failure_category,
    )


@pytest.fixture
def build(monkeypatch):
    def _build(events: list[RequestUsageEvent] | None = None) -> TestClient:
        store = InMemoryApiKeyStore()
        for event in events or []:
            store.usage_events[event.request_id] = event
        state = build_gateway_state(
            config=make_config(),
            client=StubLiteLLMClient(),
            key_store=store,
        )
        monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
        return TestClient(create_app(state=state))

    return _build


def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


# --- auth -----------------------------------------------------------------


def test_daily_requires_admin_key(build):
    with build() as client:
        response = client.get("/admin/usage/daily?from=2026-11-01&to=2026-12-01")
    assert response.status_code == 401


def test_recent_requires_admin_key(build):
    with build() as client:
        response = client.get("/admin/requests/recent")
    assert response.status_code == 401


# --- empty ledger ---------------------------------------------------------


def test_empty_ledger_reports_empty_and_no_left_edge(build):
    with build() as client:
        payload = client.get(
            "/admin/usage/daily?from=2026-11-01&to=2026-12-01", headers=headers()
        ).json()
    assert payload["empty"] is True
    assert payload["days"] == []
    assert payload["first_recorded_at"] is None
    assert payload["window"] == {
        "from": "2026-11-01",
        "to": "2026-12-01",
        "timezone": "UTC",
    }


def test_empty_ledger_recent_requests_is_an_empty_list(build):
    with build() as client:
        payload = client.get("/admin/requests/recent", headers=headers()).json()
    assert payload["items"] == []
    assert payload["limit"] == 20


# --- daily aggregate ------------------------------------------------------


def test_daily_buckets_carry_outcome_and_coverage(build):
    events = [
        make_event(
            request_id="a", created_at=datetime(2026, 11, 24, 10, tzinfo=UTC)
        ),
        make_event(
            request_id="b",
            created_at=datetime(2026, 11, 24, 11, tzinfo=UTC),
            final_status=500,
            total_tokens=None,
            failure_category="server",
        ),
        make_event(
            request_id="c",
            created_at=datetime(2026, 11, 25, 9, tzinfo=UTC),
            final_status=None,
        ),
    ]
    with build(events) as client:
        payload = client.get(
            "/admin/usage/daily?from=2026-11-01&to=2026-12-01", headers=headers()
        ).json()

    assert payload["empty"] is False
    assert payload["first_recorded_at"].startswith("2026-11-24")
    first, second = payload["days"]
    assert first["day"] == "2026-11-24"
    assert first["requests"] == 2
    assert first["succeeded"] == 1
    assert first["failed"] == 1
    assert first["unfinished"] == 0
    assert first["prompt_tokens"] == 4
    assert first["completion_tokens"] == 6
    assert first["requests_with_token_usage"] == 1
    assert first["total_tokens"] == 10
    assert second["day"] == "2026-11-25"
    assert (second["succeeded"], second["failed"], second["unfinished"]) == (0, 0, 1)


def test_daily_excludes_days_outside_the_window(build):
    events = [
        make_event(
            request_id="inside", created_at=datetime(2026, 11, 15, tzinfo=UTC)
        ),
        make_event(
            request_id="outside", created_at=datetime(2026, 10, 1, tzinfo=UTC)
        ),
    ]
    with build(events) as client:
        payload = client.get(
            "/admin/usage/daily?from=2026-11-01&to=2026-12-01", headers=headers()
        ).json()
    assert [day["day"] for day in payload["days"]] == ["2026-11-15"]


def test_daily_response_states_its_definitions(build):
    """The definitions travel with the data so the UI cannot guess them."""
    with build() as client:
        payload = client.get(
            "/admin/usage/daily?from=2026-11-01&to=2026-12-01", headers=headers()
        ).json()
    definitions: dict[str, str] = payload["definitions"]
    for key in ("requests", "succeeded", "failed", "unfinished", "tokens", "day"):
        assert key in definitions


# --- validation -----------------------------------------------------------


def test_inverted_range_is_rejected(build):
    with build() as client:
        response = client.get(
            "/admin/usage/daily?from=2026-12-01&to=2026-11-01", headers=headers()
        )
    assert response.status_code == 422
    assert response.json()["detail"]["error"]["type"] == "invalid_date_range"


def test_equal_range_is_rejected(build):
    with build() as client:
        response = client.get(
            "/admin/usage/daily?from=2026-11-01&to=2026-11-01", headers=headers()
        )
    assert response.status_code == 422


def test_over_wide_window_is_rejected(build):
    with build() as client:
        response = client.get(
            "/admin/usage/daily?from=2024-01-01&to=2026-12-01", headers=headers()
        )
    assert response.status_code == 422
    assert response.json()["detail"]["error"]["type"] == "date_range_too_wide"


def test_unknown_timezone_is_rejected(build):
    with build() as client:
        response = client.get(
            "/admin/usage/daily?from=2026-11-01&to=2026-12-01&tz=Not/AZone",
            headers=headers(),
        )
    assert response.status_code == 422
    assert response.json()["detail"]["error"]["type"] == "unknown_timezone"


def test_missing_dates_are_rejected(build):
    with build() as client:
        assert client.get("/admin/usage/daily", headers=headers()).status_code == 422


# --- recent requests ------------------------------------------------------


def test_recent_is_newest_first_and_bounded(build):
    events = [
        make_event(
            request_id=f"r{day}",
            created_at=datetime(2026, 11, day, tzinfo=UTC),
        )
        for day in range(1, 6)
    ]
    with build(events) as client:
        payload = client.get(
            "/admin/requests/recent?limit=2", headers=headers()
        ).json()
    assert payload["limit"] == 2
    assert len(payload["items"]) == 2
    assert payload["items"][0]["created_at"].startswith("2026-11-05")
    assert payload["items"][1]["created_at"].startswith("2026-11-04")


def test_recent_items_expose_identity_and_no_content(build):
    events = [
        make_event(request_id="a", created_at=datetime(2026, 11, 2, tzinfo=UTC))
    ]
    with build(events) as client:
        payload = client.get("/admin/requests/recent", headers=headers()).json()
    item: dict[str, Any] = payload["items"][0]
    assert set(item) == {
        "request_id",
        "created_at",
        "requested_alias",
        "final_deployment",
        "final_status",
        "total_tokens",
        "failure_category",
    }
    assert item["request_id"] == "a"


def test_recent_rows_sharing_a_timestamp_are_returned_distinguishably(build):
    """Two requests admitted in the same instant must not collapse into one row."""
    same_instant = datetime(2026, 11, 2, 12, 0, 0, 500_000, tzinfo=UTC)
    events = [
        make_event(request_id="aaa", created_at=same_instant),
        make_event(request_id="bbb", created_at=same_instant),
    ]
    with build(events) as client:
        payload = client.get("/admin/requests/recent", headers=headers()).json()
    items = payload["items"]
    assert len(items) == 2
    assert [item["request_id"] for item in items] == ["bbb", "aaa"]
    assert items[0] != items[1]


def test_recent_limit_is_bounded(build):
    with build() as client:
        assert (
            client.get("/admin/requests/recent?limit=0", headers=headers()).status_code
            == 422
        )
        assert (
            client.get("/admin/requests/recent?limit=101", headers=headers()).status_code
            == 422
        )
