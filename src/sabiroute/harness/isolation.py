"""ADR-005 (phase 47): declare-and-refuse isolation for seats.

SabiRoute does not build a sandbox. A manifest declares the isolation it
requires (``none``, ``process``, ``container``, ``vm``); :func:`probe`
reports the evidence it found on this host; :func:`check` refuses a launch
whose declaration exceeds that evidence. The probe never summarises its
evidence into a verdict — callers render the evidence lines themselves, so
an operator can see *why* a level was or was not met.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

IsolationLevel = Literal["none", "process", "container", "vm"]

ISOLATION_LEVELS: tuple[IsolationLevel, ...] = ("none", "process", "container", "vm")

#: Ordered strength. ``process`` is always available: a seat is a separate
#: process with a permission profile — cooperative, never enforced.
_STRENGTH: dict[str, int] = {name: rank for rank, name in enumerate(ISOLATION_LEVELS)}

#: Rendered wherever ``process`` appears (ADR-005 D-47-E).
PROCESS_LABEL = "process (cooperative, not enforced)"


def isolation_label(level: str) -> str:
    """Human label for a declared/detected level, honest about ``process``."""

    if level == "process":
        return PROCESS_LABEL
    if level == "none":
        return "none (unsandboxed)"
    return level


@dataclass(frozen=True)
class IsolationEvidence:
    """What the probe found. ``level`` is the strongest evidenced level."""

    level: IsolationLevel
    evidence: tuple[str, ...]
    detected_at: datetime

    def as_dict(self) -> dict[str, object]:
        return {
            "level": self.level,
            "label": isolation_label(self.level),
            "evidence": list(self.evidence),
            "detected_at": self.detected_at.isoformat(),
        }


@dataclass(frozen=True)
class LaunchDecision:
    """Outcome of :func:`check`. ``allowed`` is False only when exceeded."""

    allowed: bool
    declared: IsolationLevel
    detected: IsolationLevel
    evidence: tuple[str, ...]
    reason: str | None

    def as_dict(self) -> dict[str, object]:
        return {
            "allowed": self.allowed,
            "declared": self.declared,
            "declared_label": isolation_label(self.declared),
            "detected": self.detected,
            "evidence": list(self.evidence),
            "reason": self.reason,
        }


def _read_lines(path: Path) -> tuple[str, ...]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ()
    return tuple(line.strip() for line in text.splitlines() if line.strip())


def probe(
    *,
    dockerenv: Path = Path("/.dockerenv"),
    cgroup: Path = Path("/proc/1/cgroup"),
    cpuinfo: Path = Path("/proc/cpuinfo"),
    detect_virt: str | None = None,
    now: datetime | None = None,
) -> IsolationEvidence:
    """Detect container/VM evidence on this host. Reports lines, no verdict.

    ``container`` is evidenced by a docker marker, cgroup paths naming a
    container runtime, or ``systemd-detect-virt`` reporting a container
    type. ``vm`` is evidenced by the ``hypervisor`` CPU flag or a VM type
    from ``systemd-detect-virt``. Anything else evidences at most
    ``process`` — a seat always runs as its own process.
    """

    found: list[str] = []
    in_container = False
    in_vm = False

    if dockerenv.exists():
        found.append(f"present: {dockerenv}")
        in_container = True

    for line in _read_lines(cgroup):
        found.append(f"{cgroup}: {line}")
        lowered = line.lower()
        if any(
            marker in lowered
            for marker in ("docker", "kubepods", "containerd", "libpod", "/lxc/")
        ):
            in_container = True

    for line in _read_lines(cpuinfo):
        if "hypervisor" in line.split():
            found.append(f"{cpuinfo}: hypervisor flag set")
            in_vm = True
            break

    virt = detect_virt
    if virt is None:
        binary = shutil.which("systemd-detect-virt")
        if binary is not None:
            try:
                completed = subprocess.run(
                    [binary],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                virt = (completed.stdout or "").strip() or None
            except (OSError, subprocess.TimeoutExpired):
                virt = None
    if virt:
        found.append(f"systemd-detect-virt: {virt}")
        if virt in ("none", "bare"):
            pass
        elif virt in ("docker", "podman", "lxc", "systemd-nspawn", "wsl"):
            in_container = True
        else:
            in_vm = True

    if in_vm:
        level: IsolationLevel = "vm"
    elif in_container:
        level = "container"
    else:
        level = "process"
    return IsolationEvidence(
        level=level,
        evidence=tuple(found) or ("no container or hypervisor evidence found",),
        detected_at=now or datetime.now(UTC),
    )


def check(
    declared: IsolationLevel, evidence: IsolationEvidence
) -> LaunchDecision:
    """Refuse only when the declaration exceeds the evidenced level."""

    if declared not in _STRENGTH:
        raise ValueError(
            f"unknown isolation level {declared!r}; expected one of {ISOLATION_LEVELS}"
        )
    allowed = _STRENGTH[declared] <= _STRENGTH[evidence.level]
    reason = None
    if not allowed:
        reason = (
            f"declared isolation {declared!r} exceeds detected "
            f"{evidence.level!r}; evidence: {'; '.join(evidence.evidence)}"
        )
    return LaunchDecision(
        allowed=allowed,
        declared=declared,
        detected=evidence.level,
        evidence=evidence.evidence,
        reason=reason,
    )
