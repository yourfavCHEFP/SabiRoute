"""TBR-18 slice 1: usage windows on ``GET /admin/usage``.

The window is a filter over the same records the all-time read counts, so the
two can never disagree. These tests pin that, the 422 on an unknown window,
and the honesty rule that a model with no record inside the window is absent
rather than zero.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.monitoring.usage import UsageTracker

ADMIN_KEY = "test-admin-secret-for-usage-windows"

def headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}

@pytest.fixture
def build(monkeypatch):
    def _build() -> tuple[TestClient, object]:
        state = build_gateway_state(
            config=make_config(),
            client=StubLiteLLMClient(),
            key_store=InMemoryApiKeyStore(),
        )
        monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
        return TestClient(create_app(state=state)), state

    return _build

# --- the tracker is a filter, not a second aggregate ----------------------

def test_windowed_totals_are_a_subset_of_all_time() -> None:
    tracker = UsageTracker()
    tracker.record("old", prompt_tokens=1, completion_tokens=1)
    tracker.record("new", prompt_tokens=2, completion_tokens=3)
    tracker.records[0].recorded_at = datetime.now(UTC) - timedelta(hours=2)

    all_time = tracker.totals()
    last_hour = tracker.totals(since=datetime.now(UTC) - timedelta(hours=1))

    assert all_time == {"old": 2, "new": 5}
    assert last_hour == {"new": 5}
    # The excluded model is absent, never present as zero.
    assert "old" not in last_hour

def test_windowed_and_excluded_sum_to_all_time() -> None:
    tracker = UsageTracker()
    for i in range(5):
        tracker.record("m", prompt_tokens=i, completion_tokens=0)
    floor = datetime.now(UTC) - timedelta(hours=1)
    tracker.records[0].recorded_at = floor - timedelta(minutes=1)
    tracker.records[1].recorded_at = floor - timedelta(minutes=1)

    inside = tracker.totals(since=floor)["m"]
    outside = sum(
        r.total_tokens for r in tracker.records if r.recorded_at < floor
    )
    assert inside + outside == tracker.totals()["m"]

# --- HTTP contract --------------------------------------------------------

def test_usage_requires_admin_key(build) -> None:
    client, _ = build()
    with client:
        assert client.get("/admin/usage").status_code == 401

def test_default_window_is_all_and_states_itself(build) -> None:
    client, state = build()
    with client:
        state.usage.record("primary", prompt_tokens=2, completion_tokens=3)
        payload = client.get("/admin/usage", headers=headers()).json()

    assert payload["window"] == {"name": "all", "since": None}
    assert payload["totals"] == {"primary": 5}
    assert "window" in payload["definitions"]

def test_window_excludes_records_older_than_the_window(build) -> None:
    client, state = build()
    with client:
        state.usage.record("stale", prompt_tokens=1, completion_tokens=1)
        state.usage.record("fresh", prompt_tokens=2, completion_tokens=2)
        state.usage.records[0].recorded_at = datetime.now(UTC) - timedelta(hours=2)
        payload = client.get("/admin/usage?window=1h", headers=headers()).json()

    assert payload["window"]["name"] == "1h"
    assert payload["window"]["since"] is not None
    assert payload["totals"] == {"fresh": 4}

def test_all_window_matches_the_unwindowed_read(build) -> None:
    client, state = build()
    with client:
        state.usage.record("primary", prompt_tokens=2, completion_tokens=3)
        state.usage.records[0].recorded_at = datetime.now(UTC) - timedelta(days=90)
        default = client.get("/admin/usage", headers=headers()).json()
        explicit = client.get("/admin/usage?window=all", headers=headers()).json()

    assert default["totals"] == explicit["totals"] == {"primary": 5}

@pytest.mark.parametrize("window", ["1h", "24h", "7d", "30d", "all"])
def test_every_documented_window_is_accepted(build, window: str) -> None:
    client, _ = build()
    with client:
        response = client.get(f"/admin/usage?window={window}", headers=headers())
    assert response.status_code == 200, response.text
    assert response.json()["window"]["name"] == window

@pytest.mark.parametrize("window", ["2h", "1y", "", "ALL_TIME"])
def test_unknown_window_is_422_not_a_silent_all_time_read(build, window: str) -> None:
    client, _ = build()
    with client:
        response = client.get(f"/admin/usage?window={window}", headers=headers())
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["error"]["type"] == "invalid_window"

def test_windowed_read_starts_no_provider_call(build) -> None:
    client, state = build()
    with client:
        state.usage.record("primary", prompt_tokens=1, completion_tokens=1)
        before = len(state.client.calls) if hasattr(state.client, "calls") else None
        client.get("/admin/usage?window=1h", headers=headers())
        after = len(state.client.calls) if hasattr(state.client, "calls") else None
    assert before == after
