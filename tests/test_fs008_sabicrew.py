"""FS-008 S2 (§9, §10): team spec, guidance block and seat memory proposals.

Every test here is local and deterministic: no database, no network, no real
process. The team module is pure policy, so the tests drive it directly; the
CLI rollback test uses the same scripted spawner the S1 lifecycle tests use.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from fs008_support import make_harness, opencode_manifest

from sabiroute.harness.guidance import (
    BEGIN_MARKER,
    END_MARKER,
    GuidanceRefused,
    apply_guidance,
    assert_outside_unchanged,
    locate_block,
    render_block,
)
from sabiroute.harness.loader import ManifestEntry, ManifestRegistry
from sabiroute.harness.seats import CapabilityBlock, GateResult
from sabiroute.harness.team import (
    TeamSpecError,
    parse_team_spec,
    plan_team,
    render_plan,
)


def _registry() -> ManifestRegistry:
    manifest = opencode_manifest()
    entry = ManifestEntry(
        manifest=manifest,
        sha256="a" * 64,
        path="<test>",
        source="builtin",
    )
    return ManifestRegistry(entries={manifest.id: entry})


def _allow(manifest, model):  # noqa: ANN001, ARG001
    return GateResult(allowed=True)


def _block(manifest, model):  # noqa: ANN001, ARG001
    if model != "blocked-model":
        return GateResult(allowed=True)
    return GateResult(
        allowed=False,
        blocks=(
            CapabilityBlock(
                code="model_not_in_manifest",
                capability="model",
                reason=f"model {model!r} is not declared by this harness",
            ),
        ),
    )


def _document(**overrides):
    base = {
        "format": 1,
        "name": "refactor-crew",
        "project": "sabiroute",
        "restart_policy": "none",
        "seats": [
            {
                "name": "planner",
                "harness": opencode_manifest().id,
                "model": "gpt-6.2-astra",
            }
        ],
    }
    base.update(overrides)
    return base


def _plan(document, *, gate=_allow, live=(), cap=None):
    spec = parse_team_spec(document)
    return plan_team(
        spec,
        registry=_registry(),
        gate=gate,
        live_seat_names=live,
        budget_cap_usd=cap,
    )


# --- §9 rule 7: dry run is deterministic and starts nothing -----------------


def test_team_dry_run_prints_plan() -> None:
    first = render_plan(_plan(_document()))
    second = render_plan(_plan(_document()))
    assert first == second
    assert "team: refactor-crew" in first
    assert "seat: planner" in first
    assert "gate: allowed" in first


# --- §9 rule 1: unknown fields are refused by name --------------------------


def test_team_unknown_field_refused() -> None:
    document = _document()
    document["seats"][0]["sandbox"] = "docker"
    with pytest.raises(TeamSpecError) as caught:
        parse_team_spec(document)
    assert caught.value.code == "unknown_field"
    assert "sandbox" in caught.value.detail


def test_team_unknown_file_field_refused() -> None:
    with pytest.raises(TeamSpecError) as caught:
        parse_team_spec(_document(version=2))
    assert caught.value.code == "unknown_field"
    assert "version" in caught.value.detail


# --- §9 rule 3: unique names, no collision with live seats ------------------


def test_team_duplicate_seat_name_refused() -> None:
    document = _document()
    document["seats"].append(dict(document["seats"][0]))
    with pytest.raises(TeamSpecError) as caught:
        parse_team_spec(document)
    assert caught.value.code == "duplicate_seat_name"


def test_team_seat_name_collision_refused() -> None:
    with pytest.raises(TeamSpecError) as caught:
        _plan(_document(), live=("planner",))
    assert caught.value.code == "seat_name_collision"


# --- §9 rule 4: harness and model resolve before any start ------------------


def test_team_unknown_harness_refused() -> None:
    document = _document()
    document["seats"][0]["harness"] = "no-such-harness"
    with pytest.raises(TeamSpecError) as caught:
        _plan(document)
    assert caught.value.code == "unknown_harness"


def test_team_capability_blocked_refuses_whole_file() -> None:
    document = _document()
    document["seats"].append(
        {
            "name": "builder",
            "harness": opencode_manifest().id,
            "model": "blocked-model",
        }
    )
    with pytest.raises(TeamSpecError) as caught:
        _plan(document, gate=_block)
    assert caught.value.code == "capability_blocked"
    assert "builder" in caught.value.detail


# --- §9 rule 5: budget is printed and capped --------------------------------


def test_team_budget_cap_refused() -> None:
    document = _document()
    document["seats"][0]["budget"] = {"usd": 12.5}
    with pytest.raises(TeamSpecError) as caught:
        _plan(document, cap=Decimal("10"))
    assert caught.value.code == "team_budget_cap"


def test_team_budget_total_printed() -> None:
    document = _document()
    document["seats"][0]["budget"] = {"usd": 4}
    plan = _plan(document, cap=Decimal("10"))
    assert plan.total_budget_usd == Decimal("4")
    assert "total_budget_usd: 4" in render_plan(plan)


# --- §9 rule 6: no key material in the file ---------------------------------


def test_team_secret_in_file_refused() -> None:
    document = _document()
    document["seats"][0]["guidance"] = "use sk-abcdefghijklmnop for the API"
    with pytest.raises(TeamSpecError) as caught:
        parse_team_spec(document)
    assert caught.value.code == "secret_in_team_file"


def test_team_key_field_refused() -> None:
    document = _document()
    document["seats"][0]["api_key"] = "anything"
    with pytest.raises(TeamSpecError) as caught:
        parse_team_spec(document)
    assert caught.value.code == "secret_in_team_file"


# --- §9 rule 8: sequential start rolls back on failure ----------------------


def test_team_start_rolls_back_on_failure(tmp_path: Path) -> None:
    from sabiroute.harness.supervisor import ScriptedSpawner
    from sabiroute.seat_supervisor_cli import (
        SupervisorCliDependencies,
        run_supervisor_verb,
    )

    class FailOnSecondSpawner(ScriptedSpawner):
        """Succeeds once, then fails: the crew must roll back the first seat."""

        def spawn(self, argv, *, cwd, environment, log_path):  # noqa: ANN001
            if self.spawned:
                raise RuntimeError("second spawn failed")
            return super().spawn(
                argv, cwd=cwd, environment=environment, log_path=log_path
            )

    harness = make_harness(tmp_path, spawner=FailOnSecondSpawner())
    team_file = tmp_path / "sabicrew.yaml"
    team_file.write_text(
        "format: 1\n"
        "name: crew\n"
        "project: sabiroute\n"
        "seats:\n"
        "  - name: first\n"
        f"    harness: {opencode_manifest().id}\n"
        "    model: gpt-6.2-astra\n"
        "  - name: second\n"
        f"    harness: {opencode_manifest().id}\n"
        "    model: gpt-6.2-astra\n",
        encoding="utf-8",
    )

    # The second spawn fails, so the first must be rolled back.
    from sabiroute.seat_cli import SeatCliDependencies

    seat_deps = SeatCliDependencies(
        settings=harness.daemon.options.settings,
        registry=_registry(),
        seat_service=harness.service,
        telemetry_store=harness.telemetry,
        state_dir=tmp_path / "state",
        project_dir=tmp_path,
        gateway_url="http://127.0.0.1:4000",
        known_models=frozenset({"gpt-6.2-astra"}),
    )
    deps = SupervisorCliDependencies(deps=seat_deps)
    code = run_supervisor_verb(["exec-team", "--team", str(team_file)], deps)
    assert code != 0
    assert harness.daemon.store.list_rows() == []


# --- §10: guidance is written only inside the managed block -----------------


def test_guidance_managed_block() -> None:
    original = "# Project rules\n\nKeep this line.\n"
    write = apply_guidance(original, "You are the planner.")
    assert write.text.startswith(original)
    assert BEGIN_MARKER in write.text
    assert END_MARKER in write.text
    assert "You are the planner." in write.text

    # A second write replaces only the body.
    second = apply_guidance(write.text, "You are the builder.")
    assert "You are the builder." in second.text
    assert "You are the planner." not in second.text
    assert second.text.startswith(original)


def test_guidance_outside_block_refused() -> None:
    original = "# Rules\n" + render_block("old body")
    tampered = "# Rules changed\n" + render_block("old body")
    with pytest.raises(GuidanceRefused) as caught:
        assert_outside_unchanged(original, tampered)
    assert caught.value.code == "guidance_outside_block"


def test_guidance_markers_moved_refused() -> None:
    text = "# Rules\n" + render_block("body")
    with pytest.raises(GuidanceRefused) as caught:
        apply_guidance(text, "new body", recorded_marker_sha256="0" * 64)
    assert caught.value.code == "markers_moved"


def test_guidance_single_marker_refused() -> None:
    with pytest.raises(GuidanceRefused) as caught:
        locate_block(f"# Rules\n{BEGIN_MARKER}\nbody\n")
    assert caught.value.code == "markers_moved"


# --- §11: seats propose project memory, never accept it ---------------------


def _seat_app(tmp_path: Path):
    """A real app plus a seat store holding one seat and its key binding."""

    from datetime import UTC, datetime

    from conftest import StubLiteLLMClient, make_config
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool

    from sabiroute.gateway import build_gateway_state
    from sabiroute.harness.seats import SeatKeyBinding, SeatRecord
    from sabiroute.main import create_app
    from sabiroute.security.keys import issue_api_key
    from sabiroute.security.store import PostgresApiKeyStore, ensure_schema

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ensure_schema(engine)
    key_store = PostgresApiKeyStore(str(engine.url), engine=engine)
    # The seat surface exists only while the harness plane is on (FS-007 H0's
    # "flag off means absent" guard), so this fixture switches it on.
    config = make_config()
    config = config.model_copy(
        update={
            "harness_plane": config.harness_plane.model_copy(update={"enabled": True})
        }
    )
    app = create_app(
        state=build_gateway_state(
            config=config, client=StubLiteLLMClient(), key_store=key_store
        )
    )
    app.state.seat_state_dir = tmp_path / "state"

    from sabiroute.seat_cli import JsonSeatStore

    store = JsonSeatStore(tmp_path / "state" / "seats.json")
    now = datetime(2026, 12, 8, tzinfo=UTC)
    record, plaintext = issue_api_key(key_store, project_id="p1", name="seat-key")
    store.create_seat(
        SeatRecord(
            id="seat-1",
            project_id="p1",
            manifest_id="claude",
            manifest_sha256="a" * 64,
            virtual_model="sabiroute/seat",
            protocol="openai",
            permission_profile="ask",
            home_path=str(tmp_path / "home"),
            created_at=now,
            created_by="test",
            key_id=record.key_id,
        )
    )
    store.bind_key(
        SeatKeyBinding(
            key_id=record.key_id,
            seat_id="seat-1",
            issued_at=now,
            expires_at=now,
        )
    )
    return TestClient(app), plaintext, record


def test_seat_proposal_is_stored_proposed(tmp_path: Path) -> None:
    client, plaintext, _record = _seat_app(tmp_path)
    with client:
        response = client.post(
            "/api/seats/seat-1/memory/propose",
            json={"content": "the build uses uv"},
            headers={"Authorization": f"Bearer {plaintext}"},
        )
    assert response.status_code == 201
    assert response.json()["status"] == "proposed"


def test_seat_proposal_refuses_other_seat(tmp_path: Path) -> None:
    client, plaintext, _record = _seat_app(tmp_path)
    with client:
        response = client.post(
            "/api/seats/seat-2/memory/propose",
            json={"content": "the build uses uv"},
            headers={"Authorization": f"Bearer {plaintext}"},
        )
    assert response.status_code == 403
    assert response.json()["detail"]["error"]["type"] == "seat_key_mismatch"


def test_seat_proposal_refuses_unbound_key(tmp_path: Path) -> None:
    client, _plaintext, _record = _seat_app(tmp_path)

    from sabiroute.security.keys import issue_api_key

    _other, other_plaintext = issue_api_key(
        client.app.state.gateway.key_store, project_id="p1", name="plain-client"
    )
    with client:
        response = client.post(
            "/api/seats/seat-1/memory/propose",
            json={"content": "the build uses uv"},
            headers={"Authorization": f"Bearer {other_plaintext}"},
        )
    assert response.status_code == 403
    assert response.json()["detail"]["error"]["type"] == "not_a_seat_key"
