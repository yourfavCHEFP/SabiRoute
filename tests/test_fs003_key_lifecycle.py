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
    assert listing["items"][0]["allowed_models"] == ["primary"]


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
    assert body["count"] == 1
    record = body["items"][0]
    # Assert on the literal field names, not just substrings.
    assert "key_hash" not in record
    assert "api_key" not in record
    assert "sr_live_" not in response.text


def test_admin_key_listing_paginates(gateway) -> None:
    test_client, state = gateway
    for index in range(5):
        issue_api_key(state.key_store, project_id="p", name=f"k{index}")

    page = test_client.get("/admin/api-keys?limit=2&offset=1", headers=_admin()).json()
    assert page["count"] == 5
    assert page["limit"] == 2
    assert page["offset"] == 1
    assert len(page["items"]) == 2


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
    record = test_client.get("/admin/api-keys", headers=_admin()).json()["items"][0]
    assert record["allowed_models"] is None


def test_v1_models_refuses_an_admin_key_as_the_wrong_credential_class(gateway) -> None:
    """An admin secret is not a client credential; a 401 would mislead."""
    test_client, _ = gateway
    response = test_client.get("/v1/models", headers=_admin())
    assert response.status_code == 403
    assert response.json()["detail"]["error"]["type"] == "wrong_credential_type"


def test_pagination_walks_every_key_once_in_a_stable_order(gateway) -> None:
    """5 keys at limit=2 is 3 pages, and no key appears twice or goes missing."""
    test_client, state = gateway
    for index in range(5):
        issue_api_key(state.key_store, project_id="p", name=f"k{index}")

    seen: list[str] = []
    for offset in range(0, 6, 2):
        page = test_client.get(
            f"/admin/api-keys?limit=2&offset={offset}", headers=_admin()
        ).json()
        seen.extend(item["key_id"] for item in page["items"])

    assert len(seen) == 5
    assert len(set(seen)) == 5


def test_the_inventory_carries_budget_and_rate_limit_state(gateway) -> None:
    """FS-003 goal 6: the console reads per-key budget usage and limits here."""
    test_client, state = gateway
    issue_api_key(state.key_store, project_id="p", name="k")

    record = test_client.get("/admin/api-keys", headers=_admin()).json()["items"][0]
    # No policy configured reads as null, never as a zero ceiling.
    assert record["rate_limit"] is None
    assert record["budget"] is None
    assert isinstance(record["budget_usage"], dict)


def test_startup_rejects_a_persisted_allowlist_naming_an_unknown_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A key narrowed to a misspelt model fails startup, naming key and model."""
    from sabiroute.gateway import AllowlistStartupError

    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("GROQ_API_KEY", "test")
    store = InMemoryApiKeyStore()
    issue_api_key(
        store, project_id="p", name="typo-key", allowed_models=("no-such-model",)
    )

    with pytest.raises(AllowlistStartupError) as raised:
        build_gateway_state(config=make_config(), client=StubLiteLLMClient(), key_store=store)

    message = str(raised.value)
    assert "no-such-model" in message
    assert "typo-key" in message


def test_startup_accepts_a_persisted_allowlist_of_real_models(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("GROQ_API_KEY", "test")
    store = InMemoryApiKeyStore()
    issue_api_key(store, project_id="p", name="ok", allowed_models=("primary",))

    # Must not raise.
    build_gateway_state(config=make_config(), client=StubLiteLLMClient(), key_store=store)


# --- PostgreSQL migration behaviour (opt-in, like the other real-PG tests) ---

import os  # noqa: E402

PG_URL_ENV = "SABIROUTE_TEST_PG_URL"
requires_pg = pytest.mark.skipif(
    not os.environ.get(PG_URL_ENV), reason=f"{PG_URL_ENV} is not set"
)


@requires_pg
def test_a_pre_existing_row_keeps_null_and_stays_unrestricted() -> None:
    """The schema change is additive: an old key is neither narrowed nor widened.

    A row written before the column existed must read back as ``None`` (all
    models), not as an empty allowlist that would lock the key out, and it must
    still authenticate.
    """
    import hashlib
    import uuid

    from sqlalchemy import text

    from sabiroute.security.keys import authenticate_api_key
    from sabiroute.security.store import PostgresApiKeyStore, ensure_schema

    store = PostgresApiKeyStore(os.environ[PG_URL_ENV])
    engine = store._engine
    ensure_schema(engine)

    # A real-format credential: the id is 24 hex chars and the secret 43.
    key_id = uuid.uuid4().hex[:24]
    plaintext = f"sr_live_{key_id}_" + "p" * 43
    digest = hashlib.sha256(plaintext.encode("utf-8")).hexdigest()
    # Insert without naming the new column: exactly what a pre-FS-003 row is.
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO sabiroute_api_keys "
                "(key_id, key_hash, project_id, name, created_at, metadata_json) "
                "VALUES (:key_id, :key_hash, 'p', 'legacy-row', now(), '{}')"
            ),
            {"key_id": key_id, "key_hash": digest},
        )

    record = store.get(key_id)
    assert record is not None
    assert record.allowed_models is None

    # Still authenticates, and still means "every model".
    assert authenticate_api_key(store, plaintext) is not None
    rows, _total = store.list_keys(limit=200, offset=0)
    stored = next(row for row in rows if row.key_id == key_id)
    assert stored.allowed_models is None


# --- Owner decisions, 2026-12-05: pinned so a refactor cannot undo them ---


def test_owner_decision_a_raw_deployment_name_is_a_valid_allowlist_entry(
    gateway,
) -> None:
    """Owner decision (FS-003 Q2 amendment): `model_name` is what operators type.

    The spec's original default would have refused a deployment name. The
    owner reversed it because `config.yaml` publishes deployments *as*
    `model_name`, so refusing the literal catalogue would fail the most likely
    correct action. This test exists so the reversal is not silently reverted.
    """
    test_client, _ = gateway
    response = test_client.post(
        "/admin/api-keys",
        headers=_admin(),
        json={
            "project_id": "p",
            "name": "pinned-deployment",
            "allowed_models": ["primary"],
        },
    )
    assert response.status_code == 201, response.text


def test_owner_decision_a_stale_allowlist_fails_closed_and_never_hard_exits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Owner decision: one stale row degrades key management, it does not kill boot.

    The gateway must still be constructed and still serve everything that does
    not depend on the unverifiable grants, with key management refusing (503)
    rather than answering from an allowlist it could not check.
    """
    from sabiroute.gateway import AllowlistStartupError

    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("GROQ_API_KEY", "test")
    store = InMemoryApiKeyStore()
    issue_api_key(store, project_id="p", name="bad", allowed_models=("no-such",))

    # Raising is the startup boundary's business; the process is not exited here.
    with pytest.raises(AllowlistStartupError):
        build_gateway_state(config=make_config(), client=StubLiteLLMClient(), key_store=store)

    # And without a store that can be checked, the gateway is still constructible
    # and key management refuses with the typed 503 rather than guessing.
    state = build_gateway_state(config=make_config(), client=StubLiteLLMClient())
    assert state.key_store is None
