"""FS-003 runtime: per-key model allowlists.

The point of these tests is that a restricted key cannot reach an upstream it
was not granted: the 403 happens before resolution, so the stub client records
zero calls. The unrestricted case is covered by the fact that the entire
pre-existing suite keeps passing with ``allowed_models`` at its default of
``None``.
"""

from __future__ import annotations

import pytest
from conftest import InMemoryApiKeyStore, StubLiteLLMClient, make_config
from fastapi.testclient import TestClient

from sabiroute.gateway import build_gateway_state
from sabiroute.main import create_app
from sabiroute.security.keys import issue_api_key

ADMIN_KEY = "test-admin-key-for-fs003"


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("GROQ_API_KEY", "test")
    state = build_gateway_state(
        config=make_config(),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )
    app = create_app(state=state)
    with TestClient(app) as test_client:
        yield test_client, state


def _admin() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


def _key(state, *, allowed_models: tuple[str, ...] | None) -> dict[str, str]:
    _, plaintext = issue_api_key(
        state.key_store,
        project_id="p",
        name="k",
        allowed_models=allowed_models,
    )
    return {"Authorization": f"Bearer {plaintext}"}


def _chat(name: str = "primary") -> dict[str, object]:
    return {"model": name, "messages": [{"role": "user", "content": "hi"}]}


def test_an_unrestricted_key_behaves_exactly_as_before(gateway) -> None:
    test_client, state = gateway
    response = test_client.post(
        "/v1/chat/completions",
        json=_chat(),
        headers=_key(state, allowed_models=None),
    )
    assert response.status_code == 200


def test_an_allowed_model_passes(gateway) -> None:
    test_client, state = gateway
    headers = _key(state, allowed_models=("primary",))
    response = test_client.post(
        "/v1/chat/completions", json=_chat("primary"), headers=headers
    )
    assert response.status_code == 200


def test_a_disallowed_model_is_refused_without_calling_upstream(gateway) -> None:
    test_client, state = gateway
    headers = _key(state, allowed_models=("primary",))
    response = test_client.post(
        "/v1/chat/completions", json=_chat("secondary"), headers=headers
    )

    assert response.status_code == 403
    error = response.json()["error"]
    assert error["type"] == "model_not_allowed"
    # The response names only what this caller may use; it is not a catalogue.
    assert error["allowed_models"] == ["primary"]
    # Refused before resolution and routing: nothing reached an upstream.
    assert state.client.calls == []


def test_a_disallowed_model_is_refused_before_an_unknown_model_is_reported(
    gateway,
) -> None:
    """Eligibility outranks resolution, so a key cannot probe the model set."""
    test_client, state = gateway
    headers = _key(state, allowed_models=("primary",))
    response = test_client.post(
        "/v1/chat/completions", json=_chat("no-such-model"), headers=headers
    )
    assert response.status_code == 403
    assert "no-such-model" in response.json()["error"]["message"]


def test_v1_models_reports_the_callers_allowlist(gateway) -> None:
    test_client, state = gateway
    restricted = _key(state, allowed_models=("primary", "secondary"))
    response = test_client.get("/v1/models", headers=restricted)

    assert response.status_code == 200
    assert [entry["id"] for entry in response.json()["data"]] == [
        "primary",
        "secondary",
    ]


def test_v1_models_for_an_unrestricted_key_lists_resolvable_names(gateway) -> None:
    test_client, state = gateway
    response = test_client.get("/v1/models", headers=_key(state, allowed_models=None))

    assert response.status_code == 200
    ids = {entry["id"] for entry in response.json()["data"]}
    assert {"primary", "secondary"} <= ids


def test_v1_models_requires_a_client_key(gateway) -> None:
    test_client, _ = gateway
    assert test_client.get("/v1/models").status_code == 401


def test_admin_can_issue_a_restricted_key(gateway) -> None:
    test_client, _ = gateway
    response = test_client.post(
        "/admin/api-keys",
        headers=_admin(),
        json={"project_id": "p", "name": "restricted", "allowed_models": ["primary"]},
    )
    assert response.status_code == 201
    assert response.json()["api_key"]

    listing = test_client.get("/admin/api-keys", headers=_admin()).json()
    assert listing["data"][0]["allowed_models"] == ["primary"]


def test_issuance_rejects_an_unknown_allowlist_name(gateway) -> None:
    test_client, _ = gateway
    response = test_client.post(
        "/admin/api-keys",
        headers=_admin(),
        json={"project_id": "p", "name": "typo", "allowed_models": ["primry"]},
    )
    assert response.status_code == 422
    assert "primry" in response.json()["detail"]["error"]["message"]


def test_issuance_rejects_an_empty_allowlist(gateway) -> None:
    """An explicit empty list would issue a key that can call nothing."""
    test_client, _ = gateway
    response = test_client.post(
        "/admin/api-keys",
        headers=_admin(),
        json={"project_id": "p", "name": "useless", "allowed_models": []},
    )
    assert response.status_code == 422


def test_admin_key_listing_never_leaks_a_secret_or_hash(gateway) -> None:
    test_client, state = gateway
    issue_api_key(state.key_store, project_id="p", name="k")
    response = test_client.get("/admin/api-keys", headers=_admin())

    assert response.status_code == 200
    assert response.headers["X-Snapshot-Max-Age"]
    body = response.json()
    assert body["total"] == 1
    record = body["data"][0]
    assert "key_hash" not in record
    assert "api_key" not in record
    assert "sr_live_" not in response.text


def test_admin_key_listing_paginates(gateway) -> None:
    test_client, state = gateway
    for index in range(5):
        issue_api_key(state.key_store, project_id="p", name=f"k{index}")

    page = test_client.get("/admin/api-keys?limit=2&offset=1", headers=_admin()).json()
    assert page["total"] == 5
    assert page["limit"] == 2
    assert page["offset"] == 1
    assert len(page["data"]) == 2


def test_admin_key_listing_rejects_a_bad_page(gateway) -> None:
    test_client, _ = gateway
    assert (
        test_client.get("/admin/api-keys?limit=0", headers=_admin()).status_code == 422
    )
    assert (
        test_client.get("/admin/api-keys?offset=-1", headers=_admin()).status_code == 422
    )


def test_rotation_preserves_the_allowlist(gateway) -> None:
    test_client, _ = gateway
    issued = test_client.post(
        "/admin/api-keys",
        headers=_admin(),
        json={"project_id": "p", "name": "rotates", "allowed_models": ["primary"]},
    ).json()

    rotated = test_client.post(f"/admin/api-keys/{issued['id']}/rotate", headers=_admin())
    assert rotated.status_code == 201

    new_headers = {"Authorization": f"Bearer {rotated.json()['api_key']}"}
    assert (
        test_client.post(
            "/v1/chat/completions", json=_chat("secondary"), headers=new_headers
        ).status_code
        == 403
    )


def test_an_unrestricted_key_reads_as_null_not_as_empty(gateway) -> None:
    """NULL must read as unrestricted, not as an empty allowlist."""
    test_client, state = gateway
    issue_api_key(state.key_store, project_id="p", name="legacy")
    record = test_client.get("/admin/api-keys", headers=_admin()).json()["data"][0]
    assert record["allowed_models"] is None
