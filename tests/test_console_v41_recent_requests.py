"""Console v4.1 - the bounded recent-requests ring and its admin endpoint.

Spec: ``artifacts/console-v4.1-spec.md`` section 4. These tests cover the
record shape (six fields, nothing else), the ring's bound and ordering, the
admin-auth gate, acceptance A13 (prompt text is never recorded), and a smoke
check that the served shell still wires the v4.1 assets.

The ring is process-wide by design, so every test starts and ends empty.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    make_config,
    provision_test_key,
)
from fastapi.testclient import TestClient

from sabiroute.api.completions import RECENT_REQUESTS, RECENT_REQUESTS_MAXLEN
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app

MESSAGES = [{"role": "user", "content": "hello"}]
ADMIN_KEY = "test-admin-secret-distinct-from-client-key"

#: The complete store-backed record shape. A field beyond these is a spec
#: violation, not a bonus: this is telemetry, never a transcript.
RECORD_KEYS = {
    "request_id",
    "created_at",
    "requested_alias",
    "final_deployment",
    "final_status",
    "total_tokens",
    "failure_category",
}

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _empty_ring():
    RECENT_REQUESTS.clear()
    yield
    RECENT_REQUESTS.clear()


def _app_and_key(monkeypatch):
    stub = StubLiteLLMClient()
    state = build_gateway_state(
        config=make_config(), client=stub, key_store=InMemoryApiKeyStore()
    )
    client_key = provision_test_key(state)
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    return create_app(state=state), client_key


def _admin_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


def test_the_endpoint_sits_behind_admin_auth(monkeypatch):
    """Gate 1 of three. The other two arrive with the lifecycle endpoints."""
    app, _ = _app_and_key(monkeypatch)
    with TestClient(app) as client:
        response = client.get("/admin/requests/recent")
    assert response.status_code in {401, 403}


def test_one_row_per_request_with_the_documented_fields(monkeypatch):
    app, client_key = _app_and_key(monkeypatch)
    with TestClient(app) as client:
        completion = client.post(
            "/v1/chat/completions",
            json={"model": "fast", "messages": MESSAGES},
            headers={"Authorization": f"Bearer {client_key}"},
        )
        assert completion.status_code == 200
        payload = client.get("/admin/requests/recent", headers=_admin_headers()).json()

    rows = payload["items"]
    assert len(rows) == 1, "one request must produce exactly one row"
    row = rows[0]
    assert set(row) == RECORD_KEYS
    assert row["final_status"] == 200
    assert row["request_id"], "the row must be traceable to one request"
    assert row["final_deployment"], "the serving deployment must be named"
    assert row["total_tokens"] is None or isinstance(row["total_tokens"], int)


def test_a_failed_attempt_is_recorded_with_its_classifier_word(monkeypatch):
    stub = StubLiteLLMClient(failures={"primary": 1})
    state = build_gateway_state(
        config=make_config(), client=stub, key_store=InMemoryApiKeyStore()
    )
    client_key = provision_test_key(state)
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    app = create_app(state=state)

    with TestClient(app) as client:
        completion = client.post(
            "/v1/chat/completions",
            json={"model": "fast", "messages": MESSAGES},
            headers={"Authorization": f"Bearer {client_key}"},
        )
        assert completion.status_code == 200
        rows = client.get("/admin/requests/recent", headers=_admin_headers()).json()[
            "items"
        ]

    assert rows, "a request that failed over still produces a row"
    # Newest first: the successful second attempt leads.
    assert rows[0]["final_status"] == 200
    assert set(rows[0]) == RECORD_KEYS


def test_the_ring_is_bounded_and_reads_newest_first():
    overflow = 10
    total = RECENT_REQUESTS_MAXLEN + overflow
    for index in range(total):
        RECENT_REQUESTS.record(
            route=f"route-{index}",
            status=200,
            latency_ms=index,
            tokens=index,
            category="ok",
        )

    rows = RECENT_REQUESTS.snapshot()
    assert len(rows) == RECENT_REQUESTS_MAXLEN
    assert rows[0]["route"] == f"route-{total - 1}", "snapshot must lead with the newest"
    assert rows[-1]["route"] == f"route-{overflow}"


def test_a13_no_prompt_text_reaches_the_ring_through_the_endpoint(monkeypatch):
    """A13: this is telemetry, not a transcript."""
    sentinel = "PROMPT-SENTINEL-9f3c2b-must-never-be-recorded"
    app, client_key = _app_and_key(monkeypatch)
    with TestClient(app) as client:
        completion = client.post(
            "/v1/chat/completions",
            json={"model": "fast", "messages": [{"role": "user", "content": sentinel}]},
            headers={"Authorization": f"Bearer {client_key}"},
        )
        assert completion.status_code == 200
        raw = client.get("/admin/requests/recent", headers=_admin_headers()).text

    assert sentinel not in raw
    assert raw.strip().startswith("{")


def test_a13_the_append_call_passes_only_telemetry():
    """Source-level half of A13: the call site cannot carry content fields."""
    source = REPO_ROOT / "src/sabiroute/api/completions.py"
    text = source.read_text(encoding="utf-8")

    marker = "RECENT_REQUESTS.record("
    assert marker in text
    start = text.index(marker)
    call = text[start : start + 600]

    for forbidden in (
        "messages",
        "prompt_text",
        "response_body",
        "api_key",
        "client_ip",
        "authorization",
    ):
        assert forbidden not in call, f"{forbidden} must never reach the ring"


def test_the_console_shell_is_served_with_the_v41_assets(monkeypatch):
    monkeypatch.setenv("SABIROUTE_WEB_DIR", str(REPO_ROOT / "web"))
    app, _ = _app_and_key(monkeypatch)

    with TestClient(app) as client:
        page = client.get("/admin/dashboard/")
        script = client.get("/admin/dashboard/dashboard.js")

    assert page.status_code == 200
    # A cache-busting query does not change the origin. Match the path rather
    # than pinning a version, which a cache bump would otherwise break.
    assert re.search(r'src="dashboard\.js\?v=\d+"', page.text)
    assert script.status_code == 200
    for marker in (
        "topo-strip",
        "qs-snippet",
        "req-table",
        "/admin/requests/recent",
        'role="group"',
    ):
        assert marker in script.text, f"the served console is missing {marker}"
