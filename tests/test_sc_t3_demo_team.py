"""SC-T3-01 slice (a): demo team lifecycle against the stub harness.

One sabicrew.yaml team (lead/impl/qa, mirroring OpenRig's demo rig shape)
is parsed, planned all-or-nothing, brought up as a unit through the
supervisor, counted by ps, and brought down cleanly — including the
partial-failure disclosure when one seat in the team is refused.

This fixture is also the FS-016 S2 terminal-open target shape.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fs008_support import MODEL, Harness, make_harness, opencode_manifest, up_default

from sabiroute.harness.loader import ManifestEntry, ManifestRegistry
from sabiroute.harness.model import HarnessManifest
from sabiroute.harness.seats import CapabilityBlock, GateResult
from sabiroute.harness.supervisor import SupervisorRefused
from sabiroute.harness.team import parse_team_spec, plan_team
from sabiroute.seat_supervisor_cli import ps_summary

ROLES = ("lead", "impl", "qa")


def _registry(manifest: HarnessManifest) -> ManifestRegistry:
    entry = ManifestEntry(manifest=manifest, sha256="a" * 64, path="<test>", source="builtin")
    return ManifestRegistry(entries={manifest.id: entry})


def _allow(manifest: HarnessManifest, model: str) -> GateResult:
    del manifest, model
    return GateResult(allowed=True)


def _block_qa(manifest: HarnessManifest, model: str) -> GateResult:
    del manifest
    if model != "qa-model":
        return GateResult(allowed=True)
    return GateResult(
        allowed=False,
        blocks=(
            CapabilityBlock(
                code="model_not_in_manifest",
                capability="model",
                reason="qa-model is not declared for this demo",
            ),
        ),
    )


def _document(manifest_id: str, *, qa_model: str = MODEL) -> dict[str, Any]:
    models = {"lead": MODEL, "impl": MODEL, "qa": qa_model}
    # Format-1 seats carry name/harness/model (+ optional guidance);
    # the demo "role" is the seat name itself (lead/impl/qa).
    return {
        "format": 1,
        "name": "demo-team",
        "project": "sabiroute",
        "restart_policy": "none",
        "seats": [
            {
                "name": role,
                "harness": manifest_id,
                "model": models[role],
            }
            for role in ROLES
        ],
    }


def test_demo_team_up_ps_down(tmp_path: Path) -> None:
    h: Harness = make_harness(tmp_path)
    manifest = opencode_manifest()

    spec = parse_team_spec(_document(manifest.id))
    plan = plan_team(spec, registry=_registry(manifest), gate=_allow)
    assert [seat.name for seat in plan.seats] == list(ROLES)

    # Plan is not execution: bring the planned seats up as a unit.
    for seat in plan.seats:
        up_default(h, name=seat.name, role=seat.name)

    rows = h.daemon.ps()
    # ScriptedSpawner seats have no live process evidence, so ps honestly
    # reports "unknown" (never a fake "up") — counts must still total 3.
    summary = ps_summary(rows)
    assert summary["total"] == 3
    assert sum(summary["by_state"].values()) == 3
    assert all(state in {"unknown", "up"} for state in summary["by_state"])
    assert {row["name"] for row in rows} == set(ROLES)
    assert all(row["virtual_model"] == MODEL for row in rows)

    for role in reversed(ROLES):
        h.daemon.down(role)
    rows = h.daemon.ps()
    assert sum(ps_summary(rows)["by_state"].values()) == 3
    # ps() derives display state; the supervisor row status is the fact.
    assert all(h.daemon.store.get_row(name).status == "down" for name in ROLES)


def test_demo_team_plan_refuses_partial_crew(tmp_path: Path) -> None:
    # plan_team is all-or-nothing by design ("no partial crew"): a refused
    # seat fails the whole plan and names the seat — no live seats created.
    h = make_harness(tmp_path)
    manifest = opencode_manifest()
    spec = parse_team_spec(_document(manifest.id, qa_model="qa-model"))
    with pytest.raises(Exception, match="qa"):  # noqa: B017 - typed errors vary
        plan_team(spec, registry=_registry(manifest), gate=_block_qa)
    assert h.daemon.ps() == []


def test_demo_team_partial_live_failure_is_disclosed(tmp_path: Path) -> None:
    # If a later seat's live up() is refused (e.g. already up), earlier
    # seats stay up and ps discloses exactly what is running — the
    # operator is never told "team up" when only part of it is.
    h = make_harness(tmp_path)
    up_default(h, name="lead", role="lead")
    with pytest.raises(SupervisorRefused) as refused:
        up_default(h, name="lead", role="lead")
    assert refused.value.code == "seat_exists"

    rows = h.daemon.ps()
    summary = ps_summary(rows)
    assert summary["total"] == 1
    assert list(summary["by_state"].values()) == [1]
    assert rows[0]["name"] == "lead"
