"""Phase 47 (ADR-005): isolation declaration, probe evidence, launch gate."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fs008_support import make_harness, opencode_manifest, up_default

from sabiroute.harness.isolation import check, isolation_label, probe
from sabiroute.harness.supervisor import SupervisorRefused
from sabiroute.harness.validator import validate_manifest


def _evidence(level: str):
    from datetime import UTC, datetime

    from sabiroute.harness.isolation import IsolationEvidence

    return IsolationEvidence(
        level=level, evidence=(f"fake {level}",), detected_at=datetime.now(UTC)
    )


def test_probe_bare_host_reports_process_only(tmp_path: Path) -> None:
    ev = probe(
        dockerenv=tmp_path / "nope", cgroup=tmp_path / "nope2", cpuinfo=tmp_path / "nope3",
        detect_virt="none",
    )
    assert ev.level == "process"
    assert ev.evidence  # lines, never a verdict-only answer


def test_probe_container_and_vm_evidence(tmp_path: Path) -> None:
    docker = tmp_path / ".dockerenv"
    docker.write_text("")
    ev = probe(
        dockerenv=docker, cgroup=tmp_path / "x", cpuinfo=tmp_path / "y",
        detect_virt="docker",
    )
    assert ev.level == "container"
    ev2 = probe(
        dockerenv=tmp_path / "x", cgroup=tmp_path / "y", cpuinfo=tmp_path / "z",
        detect_virt="kvm",
    )
    assert ev2.level == "vm"


@pytest.mark.parametrize(
    "declared,detected,allowed",
    [
        ("none", "process", True),
        ("process", "process", True),
        ("container", "process", False),
        ("container", "container", True),
        ("vm", "container", False),
        ("vm", "vm", True),
        ("none", "vm", True),
    ],
)
def test_check_refuses_only_when_exceeded(declared, detected, allowed) -> None:
    dec = check(declared, _evidence(detected))
    assert dec.allowed is allowed
    assert (dec.reason is None) is allowed


def test_process_label_is_honest() -> None:
    assert isolation_label("process") == "process (cooperative, not enforced)"
    assert isolation_label("container") == "container"


def test_validator_accepts_closed_set_and_rejects_unknown() -> None:
    doc = {"isolation": "container"}
    errors = validate_manifest(doc)
    assert not any("isolation" in e for e in errors)
    errors = validate_manifest({"isolation": "bubblewrap"})
    assert any("isolation" in e for e in errors)


def test_launch_gate_refuses_container_on_bare_host(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    h.daemon.options.isolation_probe = lambda: _evidence("process")
    manifest = replace(opencode_manifest(), isolation="container")
    with pytest.raises(SupervisorRefused) as exc:
        up_default(h, manifest=manifest)
    assert exc.value.code == "isolation_exceeded"


def test_launch_gate_allows_container_in_container(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    h.daemon.options.isolation_probe = lambda: _evidence("container")
    manifest = replace(opencode_manifest(), isolation="container")
    row = up_default(h, manifest=manifest)
    assert row.isolation_declared == "container"


def test_ps_renders_declared_and_detected(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    h.daemon.options.isolation_probe = lambda: _evidence("container")
    up_default(h)
    rows = h.daemon.ps()
    assert rows and rows[0]["isolation_detected"] == "container"
    assert "isolation_declared" in rows[0]
    assert rows[0]["isolation_evidence"]


def test_default_isolation_none_launches_anywhere(tmp_path: Path) -> None:
    h = make_harness(tmp_path)
    h.daemon.options.isolation_probe = lambda: _evidence("process")
    row = up_default(h)
    assert row.isolation_declared == "none"
