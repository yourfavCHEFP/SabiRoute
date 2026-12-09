"""TBR-17 slice 3 — the admin playground.

Covers the spec's acceptance list: off by default with no route at all, a
client key required, the call running through the normal gateway path and
settling like any other, the ``surface: playground`` tag on the trace, and the
hourly cap refusing before any provider attempt.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.api.playground import SURFACE, HourlyCap
from sabiroute.config.models import PlaygroundSettings
from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.monitoring.request_log import REQUEST_LOG
from sabiroute.security.keys import issue_api_key


def _config(*, enabled: bool = False, cap: int = 60, max_tokens: int = 4096) -> Any:
    config = make_config()
    return config.model_copy(
        update={
            "playground": PlaygroundSettings(
                enabled=enabled, max_calls_per_hour=cap, max_tokens=max_tokens
            )
        }
    )


def _state(*, enabled: bool = False, cap: int = 60, max_tokens: int = 4096) -> Any:
    return build_gateway_state(
        config=_config(enabled=enabled, cap=cap, max_tokens=max_tokens),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )


def _key(state: Any) -> str:
    _record, key = issue_api_key(
        state.key_store, project_id="project-play", name="playground-key"
    )
    return key


def _body(model: str = "primary") -> dict[str, Any]:
    return {
        "model": model,
        "messages": [{"role": "user", "content": "hello"}],
    }


def test_playground_is_off_by_default() -> None:
    """D-17-C: enabling it is an explicit config change."""
    assert PlaygroundSettings().enabled is False


def test_playground_registers_no_route_when_disabled() -> None:
    """Off means absent, not refused: the path does not exist."""
    state = _state(enabled=False)
    key = _key(state)
    app = create_app(state=state)
    with TestClient(app) as client:
        response = client.post(
            "/admin/playground",
            json=_body(),
            headers={"Authorization": f"Bearer {key}"},
        )
    assert response.status_code == 404


def test_playground_requires_a_client_key() -> None:
    """D-17-B: the playground is a normal gateway client, not a bypass."""
    state = _state(enabled=True)
    app = create_app(state=state)
    with TestClient(app) as client:
        response = client.post("/admin/playground", json=_body())
    assert response.status_code == 401


def test_playground_runs_through_the_gateway() -> None:
    """The call reaches the normal path and comes back settled."""
    state = _state(enabled=True)
    key = _key(state)
    app = create_app(state=state)
    with TestClient(app) as client:
        response = client.post(
            "/admin/playground",
            json=_body(),
            headers={"Authorization": f"Bearer {key}"},
        )
    assert response.status_code == 200
    payload = response.json()
    assert payload["surface"] == SURFACE
    assert payload["status"] == 200
    assert payload["body"]["choices"][0]["message"]["content"] == "ok"
    assert payload["remaining_this_hour"] == 59


def test_playground_tags_the_request_trace() -> None:
    """The trace says which surface originated the call."""
    state = _state(enabled=True)
    key = _key(state)
    app = create_app(state=state)
    REQUEST_LOG.clear()
    with TestClient(app) as client:
        client.post(
            "/admin/playground",
            json=_body(),
            headers={"Authorization": f"Bearer {key}"},
        )
    entries = REQUEST_LOG.snapshot()
    assert entries, "the playground call left no trace"
    assert entries[-1]["surface"] == SURFACE


def test_an_ordinary_call_is_not_tagged_as_playground() -> None:
    """The label is opt-in and allowlisted, never inferred."""
    state = _state(enabled=True)
    key = _key(state)
    app = create_app(state=state)
    REQUEST_LOG.clear()
    with TestClient(app) as client:
        client.post(
            "/v1/chat/completions",
            json=_body(),
            headers={"Authorization": f"Bearer {key}"},
        )
    entries = REQUEST_LOG.snapshot()
    assert entries[-1]["surface"] == "chat_completions"


def test_an_unknown_surface_header_is_dropped() -> None:
    """A caller cannot write an arbitrary label into the trace."""
    state = _state(enabled=True)
    key = _key(state)
    app = create_app(state=state)
    REQUEST_LOG.clear()
    with TestClient(app) as client:
        client.post(
            "/v1/chat/completions",
            json=_body(),
            headers={
                "Authorization": f"Bearer {key}",
                "X-SabiRoute-Surface": "not-a-surface",
            },
        )
    assert REQUEST_LOG.snapshot()[-1]["surface"] == "chat_completions"


def test_playground_hourly_cap_refuses_before_the_provider() -> None:
    """Beyond the cap: 429, and the provider is never called again."""
    state = _state(enabled=True, cap=1)
    key = _key(state)
    app = create_app(state=state)
    with TestClient(app) as client:
        first = client.post(
            "/admin/playground",
            json=_body(),
            headers={"Authorization": f"Bearer {key}"},
        )
        second = client.post(
            "/admin/playground",
            json=_body(),
            headers={"Authorization": f"Bearer {key}"},
        )
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["detail"]["error"]["type"] == "playground_rate_limited"
    assert second.headers["Retry-After"]
    assert len(state.client.calls) == 1


def test_playground_caps_max_tokens() -> None:
    """A per-request cap, applied before the provider sees the body."""
    state = _state(enabled=True, max_tokens=16)
    key = _key(state)
    app = create_app(state=state)
    with TestClient(app) as client:
        response = client.post(
            "/admin/playground",
            json={**_body(), "max_tokens": 100_000},
            headers={"Authorization": f"Bearer {key}"},
        )
    assert response.status_code == 200
    assert state.client.last_max_tokens == 16


def test_playground_does_not_forward_the_console_header() -> None:
    """A playground call is a client call, not a console write.

    The console header is what the server records as the actor for a key
    write. The playground must not carry it, or a client call would be
    attributed to the console.
    """
    state = _state(enabled=True)
    key = _key(state)
    app = create_app(state=state)
    with TestClient(app) as client:
        response = client.post(
            "/admin/playground",
            json=_body(),
            headers={
                "Authorization": f"Bearer {key}",
                "X-Sabiroute-Console": "1",
            },
        )
    assert response.status_code == 200
    assert response.json()["surface"] == SURFACE


def test_playground_refuses_a_malformed_credential() -> None:
    """A non-bearer credential is refused before the cap is charged."""
    state = _state(enabled=True, cap=1)
    app = create_app(state=state)
    with TestClient(app) as client:
        refused = client.post(
            "/admin/playground",
            json=_body(),
            headers={"Authorization": "Basic not-a-bearer"},
        )
    assert refused.status_code == 401
    assert state.client.calls == []
    assert state.playground_cap.remaining("project-play") == 1


def test_hourly_cap_window_slides() -> None:
    """The cap is a sliding hour, not a fixed bucket."""
    cap = HourlyCap(limit=2, window_seconds=60.0)
    assert cap.take("p", now=0.0) == (True, 0)
    assert cap.take("p", now=10.0) == (True, 0)
    allowed, retry = cap.take("p", now=20.0)
    assert allowed is False
    assert retry == 41
    # The first hit leaves the window at t=60, so t=61 has room again.
    assert cap.take("p", now=61.0) == (True, 0)


def test_hourly_cap_is_per_tenant() -> None:
    """One project's burst does not spend another's allowance."""
    cap = HourlyCap(limit=1, window_seconds=60.0)
    assert cap.take("a", now=0.0) == (True, 0)
    assert cap.take("a", now=1.0)[0] is False
    assert cap.take("b", now=1.0) == (True, 0)


@pytest.mark.parametrize("field", ["max_calls_per_hour", "max_tokens"])
def test_playground_settings_reject_nonsense(field: str) -> None:
    """A zero or negative cap is a configuration error, not a silent default."""
    with pytest.raises(ValueError):
        PlaygroundSettings(**{field: 0})
