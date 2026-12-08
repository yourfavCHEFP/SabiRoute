"""Shared fakes for the FS-008 S1 supervisor tests.

Mirrors the H2/H5 in-memory fakes so supervisor tests stay local and
deterministic: no database, no network, no wall clock, no real processes
except the one real-PTY test that runs the stub fixture.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.harness.loader import SPEC_EXAMPLES_DIR, load_manifest
from sabiroute.harness.seats import SeatService
from sabiroute.harness.supervisor import (
    DaemonOptions,
    ScriptedSpawner,
    SupervisorDaemon,
)
from sabiroute.harness.telemetry import InMemoryTelemetryStore
from sabiroute.security.keys import ApiKeyBudget, ApiKeyRateLimit, ApiKeyRecord

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
MODEL = "sabiroute-coding"
PROJECT = "demo"


@dataclass
class FixedClock:
    """Injectable clock: tests move ``at`` instead of sleeping."""

    at: datetime = NOW

    def now(self) -> datetime:
        return self.at

    def advance(self, seconds: float) -> None:
        self.at = self.at + timedelta(seconds=seconds)


class MemorySeatStore:
    """H2 seat-store protocol double."""

    def __init__(self) -> None:
        self.seats: dict[str, Any] = {}
        self.bindings: dict[str, Any] = {}
        self.events: list[Any] = []

    def create_seat(self, seat: Any) -> None:
        self.seats[seat.id] = seat

    def get_seat(self, seat_id: str) -> Any | None:
        return self.seats.get(seat_id)

    def list_seats(self, project_id: str) -> list[Any]:
        return [s for s in self.seats.values() if s.project_id == project_id]

    def save_seat(self, seat: Any) -> None:
        self.seats[seat.id] = seat

    def bind_key(self, binding: Any) -> None:
        self.bindings[binding.key_id] = binding

    def get_key_binding(self, key_id: str) -> Any | None:
        return self.bindings.get(key_id)

    def append_event(self, event: Any) -> None:
        self.events.append(event)


class MemoryKeyIssuer:
    """H2 key-issuer protocol double; records every revocation."""

    def __init__(self) -> None:
        self.records: dict[str, ApiKeyRecord] = {}
        self.plaintexts: dict[str, str] = {}
        self.revoked: list[str] = []
        self.budgets: dict[str, ApiKeyBudget] = {}
        self.limits: dict[str, ApiKeyRateLimit] = {}
        self._next = 1

    def issue_seat_key(
        self,
        *,
        project_id: str,
        name: str,
        allowed_models: tuple[str, ...],
        metadata: dict[str, str],
        now: datetime,
    ) -> tuple[ApiKeyRecord, str]:
        key_id = f"key{self._next:04x}"
        self._next += 1
        record = ApiKeyRecord(
            key_id=key_id,
            key_hash="sha256:synthetic",
            project_id=project_id,
            name=name,
            created_at=now,
            metadata=dict(metadata),
            allowed_models=allowed_models,
        )
        plaintext = f"sr_live_{key_id}_synthetic-secret"
        self.records[key_id] = record
        self.plaintexts[key_id] = plaintext
        return record, plaintext

    def set_budget(self, key_id: str, budget: ApiKeyBudget) -> bool:
        self.budgets[key_id] = budget
        return True

    def set_rate_limit(self, key_id: str, limit: ApiKeyRateLimit) -> bool:
        self.limits[key_id] = limit
        return True

    def revoke(self, key_id: str, at: datetime) -> bool:
        self.revoked.append(key_id)
        return True


def verified_evidence():
    from sabiroute.evidence import CapabilityEvidence, EvidenceRecord

    return CapabilityEvidence(
        [
            EvidenceRecord(
                deployment_id=MODEL,
                capability=capability,
                claim="verified",
                source="test",
                evidence_sha256=f"sha-{capability}",
                verified_at=NOW,
                expires_at=NOW + timedelta(days=1),
            )
            for capability in ("tool_use", "streaming", "long_context")
        ]
    )


def opencode_manifest():
    """The pinned spec-example manifest (tested, least-privilege ``ask``)."""

    return load_manifest(SPEC_EXAMPLES_DIR / "opencode.harness.yaml").manifest


@dataclass
class Harness:
    """One wired supervisor plus every double a test may inspect."""

    daemon: SupervisorDaemon
    store: MemorySeatStore
    issuer: MemoryKeyIssuer
    telemetry: InMemoryTelemetryStore
    spawner: ScriptedSpawner
    clock: FixedClock
    service: SeatService


def make_harness(
    tmp_path: Path,
    *,
    enabled: bool = True,
    evidence: Any = None,
    settings: HarnessPlaneSettings | None = None,
    spawner: ScriptedSpawner | None = None,
    clock: FixedClock | None = None,
    scheduler: Any = None,
) -> Harness:
    """Build a fully injected daemon over tmp paths; no wall clock, no DB."""

    clock = clock or FixedClock()
    spawner = spawner or ScriptedSpawner()
    seat_store = MemorySeatStore()
    issuer = MemoryKeyIssuer()
    plane = settings or HarnessPlaneSettings(enabled=enabled, registry_paths=[])
    service = SeatService(
        settings=plane,
        store=seat_store,
        key_issuer=issuer,
        evidence=verified_evidence() if evidence is None else evidence,
        now=clock.now,
    )
    telemetry = InMemoryTelemetryStore()
    daemon = SupervisorDaemon(
        DaemonOptions(
            project=PROJECT,
            project_dir=tmp_path / PROJECT,
            state_dir=tmp_path / "state",
            settings=plane,
            service=service,
            telemetry_store=telemetry,
            spawner=spawner,
            clock=clock.now,
            scheduler=scheduler,
        )
    )
    return Harness(
        daemon=daemon,
        store=seat_store,
        issuer=issuer,
        telemetry=telemetry,
        spawner=spawner,
        clock=clock,
        service=service,
    )


def up_default(h: Harness, name: str = "dev", **overrides: Any):
    """``daemon.up`` with the standard injected arguments."""

    kwargs: dict[str, Any] = dict(
        name=name,
        manifest=opencode_manifest(),
        virtual_model=MODEL,
        known_models=frozenset({MODEL}),
    )
    kwargs.update(overrides)
    return h.daemon.up(**kwargs)


def journal_for(h: Harness, row: Any):
    from sabiroute.harness.render import Journal

    return Journal(h.daemon._journal_dir / f"{row.seat_id}.jsonl")