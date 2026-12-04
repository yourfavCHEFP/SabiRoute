"""Runtime evidence for the Tier A operator surfaces (A1-A7).

Every test here drives the real FastAPI app over HTTP (TestClient) and asserts
on the JSON the operator would actually see. The point is CLAUDE.md §3's
"runtime evidence" bar: not that the module imports, but that the surface
answers. Synthetic only - stub LiteLLM client, in-memory key store, no live
provider calls and no database.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.benchmarks.chaos import run_branches
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.monitoring.request_log import REQUEST_LOG, RequestLog
from sabiroute.routing.combos import ComboRegistry
from sabiroute.security.keys import RequestUsageEvent

ADMIN_KEY = "test-admin-secret-for-tier-a-runtime"


@pytest.fixture
def build(monkeypatch, tmp_path):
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


def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


# --- A1: combos -----------------------------------------------------------


def test_a1_combo_registry_loads_from_directory() -> None:
    from sabiroute.providers.registry import registry_from_config

    registry = registry_from_config(make_config())
    directory = Path(__file__).parent / "_combo_fixture"
    directory.mkdir(exist_ok=True)
    (directory / "chain.yaml").write_text(
        "name: chain\n"
        "description: two hop chain\n"
        "deployments:\n"
        "  - primary\n"
        "  - secondary\n",
        encoding="utf-8",
    )
    try:
        combos = ComboRegistry.from_directory(directory, registry)
    finally:
        (directory / "chain.yaml").unlink()
        directory.rmdir()
    combo = combos.get("chain")
    assert combo.deployments == ("primary", "secondary")


def test_a1_combo_rejects_unknown_hop(tmp_path: Path) -> None:
    from sabiroute.providers.registry import registry_from_config

    registry = registry_from_config(make_config())
    (tmp_path / "bad.yaml").write_text(
        "name: bad\ndeployments:\n  - nope-alias\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Invalid deployment"):
        ComboRegistry.from_directory(tmp_path, registry)


def test_a1_admin_combos_endpoint_returns_cascade(build) -> None:
    with build() as client:
        response = client.get("/admin/combos", headers=auth())
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["count"] == len(payload["items"])
    for combo in payload["items"]:
        assert "name" in combo
        assert "hops" in combo


# --- A2: request log ------------------------------------------------------


def _record(log: RequestLog, request_id: str, status: int) -> None:
    log.record(
        request_id=request_id,
        protocol="chat_completions",
        requested_model="primary",
        deployment="primary",
        status=status,
        failure_category="server" if status >= 500 else None,
        tokens=(4, 6, 10),
        actual_cost_usd=None,
        latency_ms=12.0,
        attempts=[{"candidate_deployments": ["primary"]}],
    )


def test_a2_request_log_ring_drops_oldest() -> None:
    log = RequestLog(maxlen=2)
    _record(log, "r1", 200)
    _record(log, "r2", 500)
    _record(log, "r3", 200)
    assert [entry["request_id"] for entry in log.snapshot()] == ["r3", "r2"]


def test_a2_request_log_level_filter_is_minimum() -> None:
    log = RequestLog(maxlen=5)
    _record(log, "ok", 200)
    _record(log, "bad", 503)
    assert [e["request_id"] for e in log.query(level="all")] == ["bad", "ok"]
    assert [e["request_id"] for e in log.query(level="error")] == ["bad"]
    assert log.query(level="all")[0]["level"] == "error"


def test_a2_admin_requests_endpoint_filters_by_level(build) -> None:
    # The ring is process-wide, so tie the query to this test's own ids rather
    # than asserting on whatever else the suite recorded.
    tag = "tier-a-runtime"
    _record(REQUEST_LOG, f"{tag}-ok", 200)
    _record(REQUEST_LOG, f"{tag}-bad", 503)
    with build() as client:
        response = client.get(
            f"/admin/requests?level=error&q={tag}&limit=10", headers=auth()
        )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert [row["request_id"] for row in payload["items"]] == [f"{tag}-bad"]
    assert payload["items"][0]["level"] == "error"
    assert payload["capacity"] == REQUEST_LOG.capacity
    assert payload["paused"] is False


def test_a2_pause_freezes_the_view_at_a_watermark(build) -> None:
    tag = "tier-a-pause"
    with build() as client:
        # `pause=now` pins what the ring holds right now...
        first = client.get(
            f"/admin/requests?q={tag}&pause=now", headers=auth()
        ).json()
        _record(REQUEST_LOG, f"{tag}-later", 503)
        # ...so the same watermark still returns the earlier set. The watermark
        # is an ISO instant, so it must be sent as a parameter and encoded: a
        # raw "+00:00" in a query string arrives as a space.
        again = client.get(
            "/admin/requests",
            params={"q": tag, "pause": first["pause"]},
            headers=auth(),
        ).json()
        live = client.get(f"/admin/requests?q={tag}", headers=auth()).json()
    assert first["paused"] is True
    assert first["pause"]
    assert again["count"] == first["count"]
    assert again["items"] == first["items"]
    assert live["count"] == first["count"] + 1


def test_a2_pause_rejects_a_bad_watermark(build) -> None:
    with build() as client:
        response = client.get("/admin/requests?pause=not-a-time", headers=auth())
    assert response.status_code == 422
    assert response.json()["detail"]["error"]["type"] == "invalid_since"


# --- A3: cost tracking ----------------------------------------------------


def _event(request_id: str, when: datetime, **kwargs: Any) -> RequestUsageEvent:
    base: dict[str, Any] = {
        "request_id": request_id,
        "key_id": "key-1",
        "project_id": "project-1",
        "created_at": when,
        "requested_alias": "primary",
        "final_deployment": "primary",
        "final_status": 200,
        "prompt_tokens": 4,
        "completion_tokens": 6,
        "total_tokens": 10,
        "failure_category": None,
    }
    base.update(kwargs)
    return RequestUsageEvent(**base)


def test_a3_admin_pricing_lists_every_deployment(build) -> None:
    with build() as client:
        response = client.get("/admin/pricing", headers=auth())
    assert response.status_code == 200, response.text
    payload = response.json()
    rows = payload["items"]
    assert rows
    assert payload["count"] == len(rows)
    assert all("priced" in row and "input_per_million_tokens" in row for row in rows)


def test_a3_unpriced_deployment_is_null_not_zero(build) -> None:
    with build() as client:
        response = client.get("/admin/pricing", headers=auth())
    unpriced = [row for row in response.json()["items"] if not row["priced"]]
    assert unpriced, "make_config should include at least one unpriced deployment"
    for row in unpriced:
        assert row["input_per_million_tokens"] is None
        assert row["output_per_million_tokens"] is None


def test_a3_admin_costs_totals_settled_rows(build) -> None:
    now = datetime.now(UTC)
    with build([_event("r1", now), _event("r2", now - timedelta(minutes=1))]) as client:
        response = client.get("/admin/costs", headers=auth())
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["totals"]["requests"] == 2
    assert payload["window"]["rows_read"] == 2
    # Neither fixture row carries a settled cost: it must be counted, not zeroed.
    assert payload["totals"]["unknown_cost_requests"] == 2
    assert payload["by_deployment"]


# --- A4: health console ---------------------------------------------------


def test_a4_admin_routing_health_reports_status_counts(build) -> None:
    with build() as client:
        response = client.get("/admin/routing/health", headers=auth())
    assert response.status_code == 200, response.text
    payload = response.json()
    assert set(payload["counts"]) == {
        "unobserved",
        "healthy",
        "half_open",
        "cooling_down",
    }
    assert sum(payload["counts"].values()) == payload["count"]
    assert isinstance(payload["items"], list)


def test_a4_mark_failure_records_failure_class() -> None:
    from sabiroute.routing.health import HealthRegistry

    registry = HealthRegistry(failure_threshold=1, cooldown_seconds=30)
    registry.mark_failure("primary", failure_class="server")
    row = registry.snapshot()["primary"]
    assert row["last_failure_class"] == "server"
    assert row["available"] is False
    assert row["cooldown_remaining_seconds"] is not None


# --- A5: translator -------------------------------------------------------


def test_a5_translate_anthropic_messages(build) -> None:
    body = {
        "model": "claude-sonnet-5-5",
        "max_tokens": 64,
        "messages": [{"role": "user", "content": "hello"}],
    }
    with build() as client:
        response = client.post(
            "/admin/translate",
            headers=auth(),
            json={"protocol": "anthropic_messages", "body": body},
        )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["protocol"] == "anthropic_messages"
    assert payload["upstream"]["messages"][0]["content"] == "hello"
    assert payload["upstream"]["model"] == "claude-sonnet-5-5"
    assert "required_capabilities" in payload
    assert "anthropic_messages" in payload["supported_protocols"]


def test_a5_unknown_protocol_is_422(build) -> None:
    with build() as client:
        response = client.post(
            "/admin/translate",
            headers=auth(),
            json={"protocol": "not_a_protocol", "body": {"model": "x", "messages": []}},
        )
    assert response.status_code == 422
    assert response.json()["detail"]["error"]["type"] == "unknown_protocol"


def test_a5_translate_scenarios_all_pass(build) -> None:
    with build() as client:
        response = client.get("/admin/translate/scenarios", headers=auth())
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["total"] == 8
    assert payload["failed"] == 0
    assert payload["compatibility_percent"] == 100.0
    assert all(item["passed"] for item in payload["items"])


# --- A6: transform preview ------------------------------------------------


def test_a6_transform_preview_reports_before_after(build) -> None:
    messages = [{"role": "user", "content": "short prompt"}]
    with build() as client:
        response = client.post(
            "/admin/transform/preview", headers=auth(), json={"messages": messages}
        )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["policy"]["enabled"] is False
    assert payload["bypassed"] is True
    assert payload["bypass_reason"]
    assert payload["messages"]["before"] == 1
    assert payload["messages"]["after"] == 1
    assert payload["messages"]["dropped"] == 0


def test_a6_transform_preview_measures_when_enabled(build) -> None:
    messages = [{"role": "user", "content": "word " * 200}]
    with build() as client:
        response = client.post(
            "/admin/transform/preview",
            headers=auth(),
            json={"messages": messages, "enabled": True},
        )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["policy"]["enabled"] is True
    assert payload["tokens"]["before"] >= payload["tokens"]["after"]


def test_a6_transform_policy_dump(build) -> None:
    with build() as client:
        response = client.get("/admin/transform/policy", headers=auth())
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["policy"]["enabled"] is False
    assert "strategy" in payload["policy"]


# --- A7: chaos ------------------------------------------------------------


def test_a7_run_branches_fans_out_concurrently(build) -> None:
    state = build().app.state.gateway
    results = asyncio.run(
        run_branches(
            state.client,
            state.registry,
            ["primary", "secondary"],
            [{"role": "user", "content": "hi"}],
            max_tokens=16,
        )
    )
    assert [result.deployment for result in results] == [
        "primary",
        "secondary",
    ]
    assert all(result.ok for result in results)
    assert all(result.latency_ms >= 0 for result in results)


def test_a7_admin_chaos_endpoint(build) -> None:
    with build() as client:
        response = client.post(
            "/admin/chaos",
            headers=auth(),
            json={
                "deployments": ["primary", "secondary"],
                "prompt": "compare",
                "max_tokens": 16,
            },
        )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["requested"] == 2
    assert payload["succeeded"] + payload["failed"] == 2
    assert len(payload["branches"]) == 2
    assert {branch["deployment"] for branch in payload["branches"]} == {
        "primary",
        "secondary",
    }
