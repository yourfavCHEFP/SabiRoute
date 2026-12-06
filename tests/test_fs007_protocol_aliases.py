"""FS-007 runtime: per-protocol aliases, validated at startup.

Two properties matter more than the feature itself:

* a name that resolves today resolves identically when ``protocol_aliases`` is
  absent, and
* a per-protocol alias shadows the shared namespace **only on its own
  protocol**.

The tests therefore use a deployment literally named ``sonnet`` and a
``messages`` alias of the same name pointing elsewhere. If shadowing leaked
across protocols, the chat and responses cases would route to the wrong
deployment and say so through the stub client's recorded calls.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from conftest import (
    InMemoryApiKeyStore,
    StubLiteLLMClient,
    provision_test_key,
)
from fastapi.testclient import TestClient

from sabiroute.config.loader import ConfigLoadError, load_config
from sabiroute.config.models import SabiRouteConfig
from sabiroute.config.validation import validate_config
from sabiroute.gateway import (
    ProtocolAliasStartupError,
    build_gateway_state,
)
from sabiroute.main import create_app
from sabiroute.protocols.messages import FLAG_ENV as MESSAGES_FLAG
from sabiroute.protocols.responses import FLAG_ENV as RESPONSES_FLAG

ADMIN_KEY = "test-admin-key-for-fs007"


def _deployment(name: str) -> dict[str, object]:
    return {
        "model_name": name,
        "capabilities": {"chat": True, "streaming": True},
        "litellm_params": {
            "model": "openai/gpt-4o-mini",
            "api_key": "os.environ/OPENAI_API_KEY",
        },
    }


def _mapping(aliases: dict[str, object] | None) -> dict[str, object]:
    raw: dict[str, object] = {
        "model_list": [
            _deployment("primary"),
            _deployment("secondary"),
            # Deliberately shares the alias name used by the messages section.
            _deployment("sonnet"),
        ]
    }
    if aliases is not None:
        raw["protocol_aliases"] = aliases
    return raw


#: ``sonnet`` means ``secondary`` on the Anthropic surface and is left alone
#: everywhere else.
SHADOWING = {"messages": {"sonnet": "secondary"}}


def _state(aliases: dict[str, object] | None = SHADOWING):
    return build_gateway_state(
        config=validate_config(SabiRouteConfig.from_mapping(_mapping(aliases))),
        client=StubLiteLLMClient(),
        key_store=InMemoryApiKeyStore(),
    )


def _client(monkeypatch: pytest.MonkeyPatch, aliases=SHADOWING, flags: bool = True):
    if flags:
        monkeypatch.setenv(MESSAGES_FLAG, "1")
        monkeypatch.setenv(RESPONSES_FLAG, "1")
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    state = _state(aliases)
    key = provision_test_key(state)
    return TestClient(create_app(state=state)), state, key


def _auth(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def _messages(model: str = "sonnet") -> dict[str, object]:
    return {
        "model": model,
        "max_tokens": 16,
        "messages": [{"role": "user", "content": "hello"}],
    }


def _responses(model: str = "sonnet") -> dict[str, object]:
    return {"model": model, "input": [{"role": "user", "content": "hello"}]}


def _chat(model: str = "sonnet") -> dict[str, object]:
    return {"model": model, "messages": [{"role": "user", "content": "hello"}]}


# --- resolution -------------------------------------------------------------


def test_an_alias_resolves_on_its_own_protocol(monkeypatch) -> None:
    client, state, key = _client(monkeypatch)
    response = client.post("/v1/messages", json=_messages(), headers=_auth(key))

    assert response.status_code == 200
    assert state.client.calls == ["secondary"]


def test_the_same_name_still_resolves_through_the_shared_namespace(
    monkeypatch,
) -> None:
    """Chat completions carries no protocol, so ``sonnet`` stays the deployment."""
    client, state, key = _client(monkeypatch)
    response = client.post("/v1/chat/completions", json=_chat(), headers=_auth(key))

    assert response.status_code == 200
    assert state.client.calls == ["sonnet"]


def test_an_alias_does_not_shadow_a_protocol_it_does_not_belong_to(
    monkeypatch,
) -> None:
    """``messages.sonnet`` must not change what ``sonnet`` means on responses."""
    client, state, key = _client(monkeypatch)
    response = client.post("/v1/responses", json=_responses(), headers=_auth(key))

    assert response.status_code == 200
    assert state.client.calls == ["sonnet"]


def test_an_alias_target_may_be_a_shared_name_of_any_form(monkeypatch) -> None:
    """A per-protocol target resolves through the shared namespace, one hop."""
    aliases = {"messages": {"claude": "primary"}}
    client, state, key = _client(monkeypatch, aliases=aliases)
    response = client.post("/v1/messages", json=_messages("claude"), headers=_auth(key))

    assert response.status_code == 200
    assert state.client.calls == ["primary"]


def test_absent_aliases_leave_resolution_untouched(monkeypatch) -> None:
    """The regression the spec pins: no section, identical behaviour."""
    client, state, key = _client(monkeypatch, aliases=None)
    assert state.protocol_aliases == {}

    for call, body in (
        ("/v1/chat/completions", _chat()),
        ("/v1/messages", _messages()),
        ("/v1/responses", _responses()),
    ):
        response = client.post(call, json=body, headers=_auth(key))
        assert response.status_code == 200, call
    assert state.client.calls == ["sonnet", "sonnet", "sonnet"]


def test_an_alias_target_named_by_a_policy_file_resolves_through_the_file(
    monkeypatch, tmp_path
) -> None:
    """FS-007 and FS-005 compose: the alias picks a name, the file resolves it.

    The protocol hop recurses with ``protocol=None``, so the target re-enters
    the shared namespace. If the deployment short-circuit ran first, ``sonnet``
    would resolve to the ``secondary`` deployment and the policy file would
    never be consulted.
    """
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "model_list": [
                    _deployment("primary"),
                    _deployment("secondary"),
                    _deployment("sonnet"),
                ],
                "protocol_aliases": {"messages": {"sonnet": "secondary"}},
            }
        )
    )
    routes_dir = tmp_path / "routes"
    routes_dir.mkdir()
    (routes_dir / "fast.yaml").write_text(
        "name: fast\ndeployments:\n  - primary\nstrategy: priority\nmax_attempts: 1\n"
    )
    policy_path = tmp_path / "policies.yaml"
    policy_path.write_text(
        "schema_version: 1\npolicy_name: from-disk\n"
        "routes:\n  - alias: secondary\n    policy: fast\n"
    )
    combos_dir = tmp_path / "combos"
    combos_dir.mkdir()

    monkeypatch.setenv(MESSAGES_FLAG, "1")
    monkeypatch.setenv("SABIROUTE_ADMIN_KEY", ADMIN_KEY)
    monkeypatch.setenv("SABIROUTE_CONFIG_PATH", str(config_path))
    monkeypatch.setenv("SABIROUTE_ROUTES_PATH", str(routes_dir))
    monkeypatch.setenv("SABIROUTE_POLICY_FILE", str(policy_path))
    monkeypatch.setenv("SABIROUTE_COMBOS_PATH", str(combos_dir))

    state = build_gateway_state(
        client=StubLiteLLMClient(), key_store=InMemoryApiKeyStore()
    )
    key = provision_test_key(state)
    client = TestClient(create_app(state=state))

    response = client.post("/v1/messages", json=_messages(), headers=_auth(key))

    assert response.status_code == 200
    assert state.client.calls == ["primary"]


# --- startup validation -----------------------------------------------------


def _startup_error(aliases: dict[str, object]) -> ProtocolAliasStartupError:
    with pytest.raises(ProtocolAliasStartupError) as raised:
        build_gateway_state(
            config=validate_config(SabiRouteConfig.from_mapping(_mapping(aliases))),
            client=StubLiteLLMClient(),
            key_store=InMemoryApiKeyStore(),
        )
    return raised.value


def test_an_unknown_protocol_key_fails_startup_naming_the_entry() -> None:
    message = str(_startup_error({"grpc": {"sonnet": "primary"}}))
    assert "grpc" in message
    assert "config.yaml" in message


def test_an_empty_target_fails_startup_naming_the_entry() -> None:
    message = str(_startup_error({"messages": {"sonnet": "   "}}))
    assert "messages.sonnet" in message


def test_an_unresolvable_target_fails_startup_naming_the_target() -> None:
    message = str(_startup_error({"messages": {"sonnet": "typo"}}))
    assert "typo" in message
    assert "messages.sonnet" in message


def test_a_disabled_protocol_may_still_declare_aliases(monkeypatch) -> None:
    """A flag flip must not require a config edit, so this is not an error."""
    monkeypatch.delenv(MESSAGES_FLAG, raising=False)
    state = _state({"messages": {"sonnet": "secondary"}})
    assert state.protocol_aliases == {"messages": {"sonnet": "secondary"}}


def test_a_duplicate_alias_in_one_protocol_fails_at_load(tmp_path: Path) -> None:
    """YAML last-wins would erase the evidence, so the loader refuses it."""
    config_file = tmp_path / "dup.yaml"
    config_file.write_text(
        "\n".join(
            [
                "model_list:",
                "  - model_name: primary",
                "    litellm_params:",
                "      model: openai/gpt-4o-mini",
                "      api_key: os.environ/OPENAI_API_KEY",
                "protocol_aliases:",
                "  messages:",
                "    sonnet: primary",
                "    sonnet: primary",
                "",
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ConfigLoadError) as raised:
        load_config(config_file)

    message = str(raised.value)
    assert "sonnet" in message
    assert str(config_file) in message


def test_a_duplicate_protocol_key_fails_at_load(tmp_path: Path) -> None:
    config_file = tmp_path / "dup-protocol.yaml"
    config_file.write_text(
        "\n".join(
            [
                "model_list:",
                "  - model_name: primary",
                "    litellm_params:",
                "      model: openai/gpt-4o-mini",
                "      api_key: os.environ/OPENAI_API_KEY",
                "protocol_aliases:",
                "  messages:",
                "    sonnet: primary",
                "  messages:",
                "    opus: primary",
                "",
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ConfigLoadError) as raised:
        load_config(config_file)

    assert "messages" in str(raised.value)


# --- the read surface -------------------------------------------------------


def _admin() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_KEY}"}


def test_the_inventory_lists_config_and_shared_entries(monkeypatch) -> None:
    client, _state_, _key = _client(monkeypatch)
    response = client.get("/admin/api-endpoints", headers=_admin())

    assert response.status_code == 200
    assert response.headers["X-Snapshot-Max-Age"]
    body = response.json()
    assert body["count"] == len(body["items"])
    # The shared rows are the registry's own resolvable set, whatever it holds.
    assert {row["alias"] for row in body["items"] if row["source"] == "shared"} >= {
        "primary",
        "secondary",
        "sonnet",
    }

    rows = {(row["protocol"], row["alias"]): row for row in body["items"]}
    alias = rows[("messages", "sonnet")]
    assert alias["source"] == "config"
    assert alias["target"] == "secondary"
    assert alias["resolves_to"] == ["secondary"]
    assert alias["protocol_enabled"] is True
    assert alias["inert"] is False

    shared = rows[(None, "sonnet")]
    assert shared["source"] == "shared"
    assert shared["target"] is None
    assert shared["resolves_to"] == ["sonnet"]


def test_a_disabled_protocol_is_listed_as_inert_not_hidden(monkeypatch) -> None:
    client, _state_, _key = _client(monkeypatch, flags=False)
    body = client.get("/admin/api-endpoints", headers=_admin()).json()

    row = next(
        item
        for item in body["items"]
        if item["protocol"] == "messages" and item["alias"] == "sonnet"
    )
    assert row["protocol_enabled"] is False
    assert row["inert"] is True


def test_the_inventory_is_admin_only(monkeypatch) -> None:
    client, _state_, key = _client(monkeypatch)
    assert client.get("/admin/api-endpoints").status_code == 401
    assert client.get("/admin/api-endpoints", headers=_auth(key)).status_code == 401


def test_the_inventory_never_exposes_a_credential(monkeypatch) -> None:
    client, _state_, _key = _client(monkeypatch)
    text = client.get("/admin/api-endpoints", headers=_admin()).text
    assert "os.environ/" not in text
    assert "OPENAI_API_KEY" not in text
