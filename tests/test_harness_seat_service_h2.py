"""FS-007 H2 done-when: key lifecycle, scoping, budgets, limits and the gate.

All fixtures are synthetic and in memory. No harness is launched, no provider
is contacted, no file outside pytest's tmp_path is touched and no plaintext
seat key is persisted by the service under test.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.evidence import CapabilityEvidence, EvidenceRecord
from sabiroute.harness import (
    GateResult,
    SeatBudget,
    SeatKeyBinding,
    SeatRecord,
    SeatRefused,
    SeatService,
)
from sabiroute.harness.loader import SPEC_EXAMPLES_DIR, load_manifest
from sabiroute.security.keys import ApiKeyBudget, ApiKeyRateLimit

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
MODEL = "sabiroute-coding"
PROJECT = "project-1"


class MemorySeatStore:
    def __init__(self, *, fail_bind: bool = False) -> None:
        self.seats: dict[str, SeatRecord] = {}
        self.bindings: dict[str, SeatKeyBinding] = {}
        self.events: list[dict[str, object]] = []
        self.fail_bind = fail_bind

    def create_seat(self, seat: SeatRecord) -> None:
        self.seats[seat.id] = seat

    def get_seat(self, seat_id: str) -> SeatRecord | None:
        return self.seats.get(seat_id)

    def list_seats(self, project_id: str) -> list[SeatRecord]:
        return [s for s in self.seats.values() if s.project_id == project_id]

    def save_seat(self, seat: SeatRecord) -> None:
        self.seats[seat.id] = seat

    def bind_key(self, binding: SeatKeyBinding) -> None:
        if self.fail_bind:
            raise RuntimeError("synthetic bind failure")
        self.bindings[binding.key_id] = binding

    def get_key_binding(self, key_id: str) -> SeatKeyBinding | None:
        return self.bindings.get(key_id)

    def append_event(self, event: object) -> None:
        self.events.append(
            {
                "seat_id": event.seat_id,  # type: ignore[attr-defined]
                "at": event.at,  # type: ignore[attr-defined]
                "kind": event.kind,  # type: ignore[attr-defined]
                "detail": event.detail,  # type: ignore[attr-defined]
            }
        )


@dataclass(frozen=True, slots=True)
class IssuedKey:
    key_id: str
    key_hash: str
    allowed_models: tuple[str, ...]
    metadata: dict[str, str]


class MemoryKeyIssuer:
    def __init__(
        self,
        *,
        fail_budget: bool = False,
        fail_limit: bool = False,
        revoke_ok: bool = True,
        next_index: int = 1,
    ) -> None:
        self.records: dict[str, IssuedKey] = {}
        self.budgets: dict[str, ApiKeyBudget] = {}
        self.limits: dict[str, ApiKeyRateLimit] = {}
        self.revoked: list[tuple[str, datetime]] = []
        self._next = next_index
        self.fail_budget = fail_budget
        self.fail_limit = fail_limit
        self.revoke_ok = revoke_ok

    def issue_seat_key(
        self,
        *,
        project_id: str,
        name: str,
        allowed_models: tuple[str, ...],
        metadata: dict[str, str],
        now: datetime,
    ) -> tuple[IssuedKey, str]:
        key_id = f"key{self._next:04x}"
        self._next += 1
        record = IssuedKey(
            key_id=key_id,
            key_hash="sha256:synthetic",
            allowed_models=allowed_models,
            metadata=dict(metadata),
        )
        self.records[key_id] = record
        # Synthetic plaintext only; the service must never retain it.
        return record, f"sr_live_{key_id}_synthetic-secret"

    def set_budget(self, key_id: str, budget: ApiKeyBudget) -> bool:
        if self.fail_budget:
            return False
        self.budgets[key_id] = budget
        return True

    def set_rate_limit(self, key_id: str, limit: ApiKeyRateLimit) -> bool:
        if self.fail_limit:
            return False
        self.limits[key_id] = limit
        return True

    def revoke(self, key_id: str, at: datetime) -> bool:
        if not self.revoke_ok:
            return False
        self.revoked.append((key_id, at))
        return True


def service(
    *,
    enabled: bool = True,
    evidence: CapabilityEvidence | None = None,
    store: MemorySeatStore | None = None,
    issuer: MemoryKeyIssuer | None = None,
    max_seats: int = 8,
    ttl_seconds: int = 43200,
    protocols: frozenset[str] | None = None,
) -> SeatService:
    return SeatService(
        settings=HarnessPlaneSettings(
            enabled=enabled,
            max_seats_per_project=max_seats,
            seat_key_ttl_seconds=ttl_seconds,
        ),
        store=store or MemorySeatStore(),
        key_issuer=issuer or MemoryKeyIssuer(),
        evidence=verified_evidence() if evidence is None else evidence,
        allowed_protocols=protocols,
        now=lambda: NOW,
    )


def verified_evidence(*, source: str = "test", expires_at: datetime | None = None):
    moment = expires_at or NOW + timedelta(days=1)
    return CapabilityEvidence(
        [
            EvidenceRecord(
                deployment_id=MODEL,
                capability=capability,
                claim="verified",
                source=source,  # type: ignore[arg-type]
                evidence_sha256=f"sha-{capability}",
                verified_at=NOW,
                expires_at=moment,
            )
            for capability in ("tool_use", "streaming", "long_context")
        ]
    )


def manifest():
    return load_manifest(SPEC_EXAMPLES_DIR / "opencode.harness.yaml").manifest


def create(svc: SeatService, *, manifest_override=None, **overrides):
    arguments = dict(
        project_id=PROJECT,
        virtual_model=MODEL,
        home_path="/tmp/seat-home/synthetic",
        created_by="operator",
    )
    arguments.update(overrides)
    return svc.create_seat(manifest_override or manifest(), **arguments)


# ---------------------------------------------------------------------------
# Gate: unknown capability blocks with a reason; overrides are recorded
# ---------------------------------------------------------------------------

class TestCapabilityGate:
    def test_unknown_capability_blocks_with_explainable_reason(self) -> None:
        svc = service(evidence=CapabilityEvidence())
        with pytest.raises(SeatRefused) as refused:
            create(svc)
        assert refused.value.code == "unknown_capability"
        assert "tool_use" in refused.value.reason
        assert "No usable runtime evidence" in refused.value.reason

    def test_config_only_evidence_never_grants(self) -> None:
        svc = service(evidence=verified_evidence(source="config"))
        with pytest.raises(SeatRefused) as refused:
            create(svc)
        assert refused.value.code == "unknown_capability"

    def test_allow_unverified_overrides_unknown_and_is_recorded(self) -> None:
        store = MemorySeatStore()
        svc = service(evidence=CapabilityEvidence(), store=store)
        seat, plaintext = create(svc, allow_unverified=True)
        assert seat.metadata == {"allow_unverified": "true"}
        assert plaintext.startswith("sr_live_")
        assert "unknown_capability" not in str(store.events)

    def test_expired_and_conflicting_evidence_are_not_overridden(self) -> None:
        expired = service(evidence=verified_evidence(expires_at=NOW - timedelta(seconds=1)))
        with pytest.raises(SeatRefused) as refused:
            create(expired, allow_unverified=True)
        assert refused.value.code == "expired_capability"

        rows = [
            EvidenceRecord(
                deployment_id=MODEL,
                capability="tool_use",
                claim=claim,  # type: ignore[arg-type]
                source="test",
                evidence_sha256=f"sha-{claim}",
                expires_at=NOW + timedelta(days=1),
            )
            for claim in ("verified", "unsupported")
        ]
        conflicting = service(evidence=CapabilityEvidence(rows))
        with pytest.raises(SeatRefused) as refused:
            create(conflicting, allow_unverified=True)
        assert refused.value.code == "conflicting_capability"
        assert "sha-unsupported" in refused.value.reason

    def test_explicit_unsupported_evidence_blocks(self) -> None:
        rows = [
            EvidenceRecord(
                deployment_id=MODEL,
                capability="tool_use",
                claim="unsupported",
                source="test",
                evidence_sha256="sha-denied",
                expires_at=NOW + timedelta(days=1),
            )
        ]
        svc = service(evidence=CapabilityEvidence(rows))
        with pytest.raises(SeatRefused) as refused:
            create(svc, allow_unverified=True)
        assert refused.value.code == "unsupported_capability"

    def test_disabled_protocol_blocks(self) -> None:
        svc = service(protocols=frozenset({"anthropic_messages"}))
        with pytest.raises(SeatRefused) as refused:
            create(svc)
        assert refused.value.code == "protocol_disabled"

    def test_gate_result_is_reusable_without_side_effects(self) -> None:
        result: GateResult = service().check_gate(manifest(), virtual_model=MODEL)
        assert result.allowed
        assert result.reason == ""
        assert len(result.resolutions) == 3


# ---------------------------------------------------------------------------
# Key lifecycle, scoping and budget/limit binding
# ---------------------------------------------------------------------------

class TestSeatLifecycle:
    def test_disabled_plane_refuses_every_creation(self) -> None:
        store = MemorySeatStore()
        issuer = MemoryKeyIssuer()
        svc = service(enabled=False, store=store, issuer=issuer)
        with pytest.raises(SeatRefused) as refused:
            create(svc)
        assert refused.value.code == "harness_plane_disabled"
        assert store.seats == {} and issuer.records == {}

    def test_key_is_hashed_bound_and_scoped_to_the_virtual_model(self) -> None:
        store = MemorySeatStore()
        issuer = MemoryKeyIssuer()
        seat, plaintext = create(service(store=store, issuer=issuer))
        issued = issuer.records[seat.key_id]
        assert "synthetic-secret" not in str(seat)
        assert "secret" not in str(store.events)
        assert issued.allowed_models == (MODEL,)
        assert issued.metadata == {"seat_id": seat.id}
        binding = store.bindings[seat.key_id]
        assert binding.seat_id == seat.id
        assert binding.issued_at == NOW
        assert binding.expires_at == NOW + timedelta(hours=12)
        assert seat.key_expires_at == binding.expires_at
        assert resolve(seat, store, issuer) == (seat, binding)

    def test_budget_and_rate_limit_are_bound_to_the_seat_key(self) -> None:
        issuer = MemoryKeyIssuer()
        create(
            service(issuer=issuer),
            budget=SeatBudget(
                daily_cost_usd=Decimal("0.50"),
                daily_tokens=10000,
            ),
            rate_limit=ApiKeyRateLimit(requests_per_minute=5, burst_capacity=10),
        )
        budget = next(iter(issuer.budgets.values()))
        assert budget.daily_cost_usd == Decimal("0.50")
        assert budget.daily_tokens == 10000
        assert next(iter(issuer.limits.values())) == ApiKeyRateLimit(5, 10)

    def test_binding_failure_leaves_no_open_seat(self) -> None:
        store = MemorySeatStore()
        issuer = MemoryKeyIssuer(fail_budget=True)
        with pytest.raises(SeatRefused) as refused:
            create(
                service(store=store, issuer=issuer),
                budget=SeatBudget(daily_tokens=100),
            )
        assert refused.value.code == "budget_binding_failed"
        assert all(seat.closed_at is not None for seat in store.seats.values())
        assert store.bindings == {}
        assert issuer.revoked  # A failed launch revokes the issued key.

    def test_seat_cap_counts_only_open_seats(self) -> None:
        store = MemorySeatStore()
        svc = service(store=store, max_seats=1)
        seat, _ = create(svc)
        with pytest.raises(SeatRefused) as refused:
            create(svc)
        assert refused.value.code == "max_seats_exceeded"
        svc.close_seat(seat.id)
        second, _ = create(svc)
        assert second.id != seat.id

    def test_close_revokes_key_and_expired_or_foreign_keys_refuse(self) -> None:
        store = MemorySeatStore()
        issuer = MemoryKeyIssuer()
        svc = service(store=store, issuer=issuer)
        seat, _ = create(svc)
        closed = svc.close_seat(seat.id)
        assert closed.closed_at == NOW
        assert issuer.revoked == [(seat.key_id, NOW)]
        with pytest.raises(SeatRefused) as refused:
            svc.resolve_key(seat.key_id)
        assert refused.value.code == "seat_key_revoked"
        assert svc.close_seat(seat.id) == closed  # idempotent

        other = MemorySeatStore()
        fresh, _ = create(service(store=other, issuer=MemoryKeyIssuer(next_index=2)))
        with pytest.raises(SeatRefused) as refused:
            svc.resolve_key(fresh.key_id)
        assert refused.value.code == "seat_key_wrong_seat"

        short = MemorySeatStore()
        short_service = service(store=short, ttl_seconds=30)
        expiring, _ = create(short_service)
        with pytest.raises(SeatRefused) as refused:
            short_service.resolve_key(expiring.key_id, now=NOW + timedelta(seconds=31))
        assert refused.value.code == "seat_key_expired"

    def test_create_failure_surfaces_a_failed_revoke(self) -> None:
        store = MemorySeatStore()
        issuer = MemoryKeyIssuer(fail_budget=True, revoke_ok=False)
        with pytest.raises(SeatRefused) as refused:
            create(service(store=store, issuer=issuer), budget=SeatBudget(daily_tokens=10))
        assert refused.value.code == "budget_binding_failed"
        assert "revocation FAILED" in refused.value.reason
        assert any(event["kind"] == "seat.key_revoke_failed" for event in store.events)
        seat = next(iter(store.seats.values()))
        assert seat.closed_at is not None
        assert (seat.metadata or {}).get("key_revoke_failed") == "true"

    def test_bind_failure_revokes_key_and_closes_seat(self) -> None:
        store = MemorySeatStore(fail_bind=True)
        issuer = MemoryKeyIssuer()
        with pytest.raises(RuntimeError, match="synthetic bind failure"):
            create(service(store=store, issuer=issuer))
        assert all(seat.closed_at is not None for seat in store.seats.values())
        assert issuer.revoked

    def test_close_fails_closed_when_revoke_fails(self) -> None:
        store = MemorySeatStore()
        issuer = MemoryKeyIssuer(revoke_ok=False)
        svc = service(store=store, issuer=issuer)
        seat, _ = create(svc)
        with pytest.raises(SeatRefused) as refused:
            svc.close_seat(seat.id)
        assert refused.value.code == "revoke_failed"
        assert store.get_seat(seat.id).closed_at is None  # type: ignore[union-attr]
        assert store.bindings[seat.key_id].revoked_at is None  # type: ignore[union-attr]

    def test_empty_budget_refuses_before_a_key_is_issued(self) -> None:
        issuer = MemoryKeyIssuer()
        store = MemorySeatStore()
        with pytest.raises(SeatRefused) as refused:
            create(service(store=store, issuer=issuer), budget=SeatBudget())
        assert refused.value.code == "invalid_budget"
        assert issuer.records == {} and store.seats == {}

    def test_declared_permission_default_beats_mode_order(self) -> None:
        altered = dataclasses.replace(manifest(), permissions_default="auto_edit")
        seat, _ = create(service(), permission_profile=None, manifest_override=altered)
        assert seat.permission_profile == "auto_edit"

    def test_unknown_protocol_is_refused_by_default(self) -> None:
        altered = dataclasses.replace(manifest(), protocols=("bogus_protocol",))
        with pytest.raises(SeatRefused) as refused:
            create(service(), manifest_override=altered)
        assert refused.value.code == "protocol_disabled"

    def test_escalation_reason_is_recorded_without_widening_scope(self) -> None:
        issuer = MemoryKeyIssuer()
        seat, _ = create(
            service(issuer=issuer),
            escalation_reason="operator approved tools for this project",
            permission_profile="elevated",
        )
        assert seat.escalation_reason == "operator approved tools for this project"
        assert seat.permission_profile == "elevated"
        assert issuer.records[seat.key_id].allowed_models == (MODEL,)


def resolve(seat: SeatRecord, store: MemorySeatStore, issuer: MemoryKeyIssuer):
    assert seat.key_id is not None
    service(store=store, issuer=issuer).resolve_key(seat.key_id)
    return seat, store.bindings[seat.key_id]
