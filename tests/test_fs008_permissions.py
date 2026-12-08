"""FS-008 S1 §17: the permissions table — least privilege by default (D-11),
the full-access escalation gate (§6.2), and no wire filtering (D-04).

``test_guidance_managed_block`` is deliberately absent: guidance blocks are
§10 and land in phase 37 (slice S2), not in this slice.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fs008_support import MODEL, make_harness, opencode_manifest, up_default

from sabiroute.harness.model import FULL_ACCESS_MODES, PermissionMode
from sabiroute.harness.supervisor import SupervisorRefused, resolve_permission


def _manifest_with_full() -> object:
    """opencode plus a declared ``full`` mode (schema allows non-default full)."""

    manifest = opencode_manifest()
    return replace(
        manifest,
        permission_modes=(
            *manifest.permission_modes,
            PermissionMode("full", ("--dangerously-skip-permissions",)),
        ),
    )


# ---------------------------------------------------------------------------
# §17 row 1: default is the manifest's declared least-privilege mode
# ---------------------------------------------------------------------------

def test_default_least_privilege(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    row = up_default(h)
    manifest = opencode_manifest()
    # opencode's declared default is ``ask`` — never the widest mode.
    assert manifest.permissions_default == "ask"
    assert row.permission_profile == "ask"
    # argv is the launch argv plus nothing: ``ask`` appends no flags.
    assert h.spawner.spawned[0]["argv"] == list(manifest.launch_argv)
    # The row records no escalation reason.
    assert row.escalation_reason is None


def test_unknown_mode_is_refused(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    with pytest.raises(SupervisorRefused) as refused:
        up_default(h, requested_mode="root")
    assert refused.value.code == "unknown_mode"
    assert h.issuer.records == {}


# ---------------------------------------------------------------------------
# §17 row 2: full access needs BOTH the flag and a reason (§6.2)
# ---------------------------------------------------------------------------

def test_full_access_requires_flag_and_reason(tmp_path: Path) -> None:
    manifest = _manifest_with_full()

    # Flag without reason: refused.
    with pytest.raises(SupervisorRefused) as refused:
        resolve_permission(
            manifest, requested_mode="full", allow_full_access=True, reason=None
        )
    assert refused.value.code == "escalation_incomplete"

    # Reason without flag: refused.
    with pytest.raises(SupervisorRefused) as refused:
        resolve_permission(
            manifest,
            requested_mode="full",
            allow_full_access=False,
            reason="debugging a flaky harness",
        )
    assert refused.value.code == "escalation_incomplete"

    # Blank reason: still refused.
    with pytest.raises(SupervisorRefused) as refused:
        resolve_permission(
            manifest,
            requested_mode="full",
            allow_full_access=True,
            reason="   ",
        )
    assert refused.value.code == "escalation_incomplete"

    # Both present: granted, and the reason lands on the row and the event.
    h = make_harness(tmp_path)
    row = h.daemon.up(
        name="dev",
        manifest=manifest,
        virtual_model=MODEL,
        known_models=frozenset({MODEL}),
        requested_mode="full",
        allow_full_access=True,
        reason="debugging a flaky harness",
    )
    assert row.permission_profile == "full"
    assert row.escalation_reason == "debugging a flaky harness"
    started = [e for e in h.daemon.store.events("dev") if e["kind"] == "seat.started"]
    assert "reason=debugging a flaky harness" in started[-1]["detail"]
    # The full mode's argv_append reaches the spawn verbatim.
    assert "--dangerously-skip-permissions" in h.spawner.spawned[0]["argv"]


def test_every_full_access_mode_is_gated() -> None:
    manifest = opencode_manifest()
    for mode in sorted(FULL_ACCESS_MODES):
        widened = replace(
            manifest,
            permission_modes=(*manifest.permission_modes, PermissionMode(mode)),
        )
        with pytest.raises(SupervisorRefused) as refused:
            resolve_permission(
                widened, requested_mode=mode, allow_full_access=False, reason=None
            )
        assert refused.value.code == "escalation_incomplete", mode


# ---------------------------------------------------------------------------
# §17 row 3: no wire filtering — the supervisor never touches the request
# path (D-04 regression)
# ---------------------------------------------------------------------------

def test_no_wire_filtering(tmp_path: Path) -> None:
    import sabiroute.harness.supervisor as supervisor_module

    source = Path(supervisor_module.__file__).read_text(encoding="utf-8")
    # The supervisor spawns processes and manages keys; it must not import or
    # reference gateway request-path machinery. SabiRoute adds no filtering
    # middleware: proxy behavior is unchanged with the flag on.
    assert "sabiroute.gateway" not in source
    assert "middleware" not in source.lower()
    assert "completions" not in source

    # Spawn argv is verbatim launch argv + declared argv_append only — no
    # SabiRoute-injected wrapper or filter flags.
    h = make_harness(tmp_path)
    up_default(h)
    argv = h.spawner.spawned[0]["argv"]
    manifest = opencode_manifest()
    assert argv == list(manifest.launch_argv)
    injected = [item for item in argv if "sabiroute" in item.lower() and "opencode" not in item]
    assert injected == []