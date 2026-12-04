"""A1 — user-authored fallback chains.

What these tests pin, in order of how badly a regression would hurt:

1. A combo resolves to the same ``(candidates, RoutingPolicy)`` pair a route
   does, so routing behaves identically downstream.
2. A real deployment alias always wins over a combo of the same name.
3. A malformed chain fails loudly at load time — never silently disabled,
   and never accepted with a hop that does not exist.
"""

from __future__ import annotations

import pytest
from conftest import StubLiteLLMClient

from sabiroute.api.completions import UnknownModelError, _resolve_target
from sabiroute.config.loader import DEFAULT_CONFIG_PATH, load_config
from sabiroute.gateway import build_gateway_state
from sabiroute.providers.registry import registry_from_config
from sabiroute.routing.combos import Combo, ComboRegistry


def _registry():
    return registry_from_config(load_config(DEFAULT_CONFIG_PATH))


def test_shipped_combo_files_reference_configured_deployments():
    registry = _registry()
    combos = ComboRegistry.from_directory(
        DEFAULT_CONFIG_PATH.parent / "combos", registry
    )

    assert [combo.name for combo in combos.list()] == ["reliable"]
    reliable = combos.get("reliable")
    assert reliable.deployments == (
        "sabiroute-openai",
        "sabiroute-gemini",
        "sabiroute-groq",
    )
    assert reliable.max_attempts == 3


def test_max_attempts_defaults_to_hop_count(tmp_path):
    (tmp_path / "chain.yaml").write_text(
        "name: chain\ndeployments:\n  - sabiroute-openai\n  - sabiroute-gemini\n",
        encoding="utf-8",
    )

    combos = ComboRegistry.from_directory(tmp_path, _registry())

    assert combos.get("chain").max_attempts == 2


def test_unknown_hop_is_refused_at_load_time(tmp_path):
    (tmp_path / "broken.yaml").write_text(
        "name: broken\ndeployments:\n  - not-a-deployment\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Invalid deployment in combo"):
        ComboRegistry.from_directory(tmp_path, _registry())


def test_duplicate_hop_is_refused(tmp_path):
    (tmp_path / "dup.yaml").write_text(
        "name: dup\ndeployments:\n  - sabiroute-openai\n  - sabiroute-openai\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="duplicate deployments"):
        ComboRegistry.from_directory(tmp_path, _registry())


def test_max_attempts_above_hop_count_is_refused(tmp_path):
    (tmp_path / "over.yaml").write_text(
        "name: over\ndeployments:\n  - sabiroute-openai\nmax_attempts: 5\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="max_attempts"):
        ComboRegistry.from_directory(tmp_path, _registry())


def test_combo_resolves_like_a_policy(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    state = build_gateway_state(client=StubLiteLLMClient())

    candidates, policy = _resolve_target(state, "reliable")

    assert candidates == ["sabiroute-openai", "sabiroute-gemini", "sabiroute-groq"]
    assert policy.name == "combo:reliable"
    assert policy.max_attempts == 3
    assert policy.strategy == "priority"


def test_deployment_alias_beats_a_combo_of_the_same_name(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    state = build_gateway_state(client=StubLiteLLMClient())
    state.combos.register(
        Combo(name="sabiroute-openai", deployments=("sabiroute-gemini",))
    )

    candidates, policy = _resolve_target(state, "sabiroute-openai")

    assert candidates == ["sabiroute-openai"]
    assert policy.name == "alias"


def test_unknown_name_is_still_an_unknown_model(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "")
    state = build_gateway_state(client=StubLiteLLMClient())

    with pytest.raises(UnknownModelError):
        _resolve_target(state, "no-such-combo")


def test_empty_registry_is_a_supported_state():
    combos = ComboRegistry()

    assert combos.list() == []
    assert combos.has("reliable") is False
