"""FS-007 H2: seat records, seat keys, virtual-model binding and the gate.

This module is the pure policy core. It never launches a harness, writes a
file, contacts a provider or touches process environment. The caller owns the
durable store and the key issuer; both are expressed as small protocols so the
contract can be tested without Postgres or Redis.

Nothing here runs unless the caller has already checked
``SabiRouteConfig.harness_plane.enabled``. While that flag is false the gateway
behaves exactly as before H0: no seat, key, budget or route can be created
through this module. The flag check is enforced inside ``create_seat`` too, so
an unbound helper cannot silently activate a plane that is configured off.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Protocol
from uuid import uuid4

from .errors import HarnessManifestError
from .host import (
    CapabilityChecker,
    CapabilityResolution,
    HarnessPlaneView,
    SeatKeyBudget,
    SeatKeyRateLimit,
    SeatKeyRecord,
)
from .model import PROTOCOL_KINDS, HarnessManifest

#: Capability names used by format-1 manifests and their A-1 counterparts.
#: ``min_context_tokens`` maps to ``long_context`` rather than inventing a new
#: evidence vocabulary.
REQUIREMENT_CAPABILITIES = {
    "tools": "tool_use",
    "streaming": "streaming",
    "vision": "vision",
    "min_context_tokens": "long_context",
}

LAUNCH_BLOCKED = "launch_blocked"
UNKNOWN_CAPABILITY = "unknown_capability"
CONFLICTING_CAPABILITY = "conflicting_capability"
EXPIRED_CAPABILITY = "expired_capability"
UNSUPPORTED_CAPABILITY = "unsupported_capability"
PROTOCOL_DISABLED = "protocol_disabled"
PLANE_DISABLED = "harness_plane_disabled"
MAX_SEATS_EXCEEDED = "max_seats_exceeded"
SEAT_NOT_FOUND = "seat_not_found"
SEAT_CLOSED = "seat_closed"
KEY_EXPIRED = "seat_key_expired"
KEY_REVOKED = "seat_key_revoked"
WRONG_SEAT = "seat_key_wrong_seat"


class SeatStore(Protocol):
    """Minimal durable contract for seat rows and their key bindings."""

    def create_seat(self, seat: SeatRecord) -> None: ...

    def get_seat(self, seat_id: str) -> SeatRecord | None: ...

    def list_seats(self, project_id: str) -> list[SeatRecord]: ...

    def save_seat(self, seat: SeatRecord) -> None: ...

    def bind_key(self, binding: SeatKeyBinding) -> None: ...

    def get_key_binding(self, key_id: str) -> SeatKeyBinding | None: ...

    def append_event(self, event: SeatEvent) -> None: ...


@dataclass(frozen=True, slots=True)
class SeatRecord:
    """One harness seat. All identifiers are server-issued, never client input."""

    id: str
    project_id: str
    manifest_id: str
    manifest_sha256: str | None
    virtual_model: str
    protocol: str
    permission_profile: str
    home_path: str
    created_at: datetime
    created_by: str
    key_id: str | None = None
    key_expires_at: datetime | None = None
    closed_at: datetime | None = None
    escalation_reason: str | None = None
    metadata: dict[str, str] | None = None


@dataclass(frozen=True, slots=True)
class SeatKeyBinding:
    """Binds an already-issued, hashed gateway key to exactly one seat."""

    key_id: str
    seat_id: str
    issued_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class SeatEvent:
    """Append-only audit row. Never carries prompt text or key material."""

    seat_id: str
    at: datetime
    kind: str
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class SeatBudget:
    """Optional seat-local ceilings, translated to the existing key budgets."""

    daily_cost_usd: Decimal | None = None
    monthly_cost_usd: Decimal | None = None
    daily_tokens: int | None = None
    monthly_tokens: int | None = None

    def to_seat_key_budget(self) -> SeatKeyBudget:
        return SeatKeyBudget(
            daily_tokens=self.daily_tokens,
            monthly_tokens=self.monthly_tokens,
            daily_cost_usd=self.daily_cost_usd,
            monthly_cost_usd=self.monthly_cost_usd,
        )


@dataclass(frozen=True, slots=True)
class CapabilityBlock:
    """One reason a launch is refused, safe to show to the operator."""

    code: str
    capability: str
    reason: str

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "capability": self.capability, "reason": self.reason}


@dataclass(frozen=True, slots=True)
class CapabilityResolutionView:
    """Compact, log-safe projection of an A-1 resolution."""

    capability: str
    status: str
    reason_code: str
    evidence_id: str | None


@dataclass(frozen=True, slots=True)
class GateResult:
    allowed: bool
    blocks: tuple[CapabilityBlock, ...] = ()
    resolutions: tuple[CapabilityResolution, ...] = ()

    @property
    def reason(self) -> str:
        return "; ".join(
            f"{block.code}:{block.capability}: {block.reason}" for block in self.blocks
        )


class KeyIssuer(Protocol):
    """Produces a server-held key record; plaintext is returned once."""

    def issue_seat_key(
        self,
        *,
        project_id: str,
        name: str,
        allowed_models: tuple[str, ...],
        metadata: dict[str, str],
        now: datetime,
    ) -> tuple[SeatKeyRecord, str]: ...

    def set_budget(self, key_id: str, budget: SeatKeyBudget) -> bool: ...

    def set_rate_limit(self, key_id: str, limit: SeatKeyRateLimit) -> bool: ...

    def revoke(self, key_id: str, at: datetime) -> bool: ...


class _NoEvidence:
    """Default checker when no evidence is wired: every pair is unknown."""

    def resolve(
        self,
        deployment_id: str,
        capability: str,
        *,
        now: datetime | None = None,
    ) -> CapabilityResolution:
        return CapabilityResolution(
            deployment_id=deployment_id,
            capability=capability,
            status="unknown",
            reason_code="evidence_missing",
        )


class SeatService:
    """Create, inspect, resolve and close seats under an explicit gate."""

    def __init__(
        self,
        *,
        settings: HarnessPlaneView,
        store: SeatStore,
        key_issuer: KeyIssuer,
        evidence: CapabilityChecker | None = None,
        allowed_protocols: frozenset[str] | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        # Accept the gateway settings object at the host boundary; the
        # plugin only ever reads the contract view (host.py is the seam).
        self.settings = HarnessPlaneView.from_settings(settings)
        self.store = store
        self.key_issuer = key_issuer
        self.evidence = evidence if evidence is not None else _NoEvidence()
        self.allowed_protocols = (
            frozenset(PROTOCOL_KINDS) if allowed_protocols is None else allowed_protocols
        )
        self._now = now or (lambda: datetime.now(UTC))

    def check_gate(
        self,
        manifest: HarnessManifest,
        *,
        virtual_model: str,
        allow_unverified: bool = False,
    ) -> GateResult:
        """Compare manifest requirements with A-1 evidence for the model.

        Config-only evidence never grants eligibility. ``--allow-unverified``
        suppresses only ``unknown`` blocks, never explicit unsupported/conflict
        blocks and never a disabled protocol; the caller records the override.
        """
        blocks: list[CapabilityBlock] = []
        resolutions: list[CapabilityResolution] = []
        requires = manifest.requires
        now = self._now()

        if self.allowed_protocols is not None:
            for protocol in manifest.protocols:
                if protocol not in self.allowed_protocols:
                    blocks.append(
                        CapabilityBlock(
                            PROTOCOL_DISABLED,
                            protocol,
                            f"Harness requires disabled protocol {protocol!r}.",
                        )
                    )

        for field, capability in REQUIREMENT_CAPABILITIES.items():
            required = getattr(requires, field)
            if field == "min_context_tokens":
                required = required is not None
            if not required:
                continue
            resolution = CapabilityResolution.from_any(
                self.evidence.resolve(virtual_model, capability, now=now)
            )
            resolutions.append(resolution)
            if resolution.grants_eligibility:
                continue
            if resolution.status == "unknown" and allow_unverified:
                continue
            code = {
                "unknown": UNKNOWN_CAPABILITY,
                "conflict": CONFLICTING_CAPABILITY,
                "expired": EXPIRED_CAPABILITY,
                "unsupported": UNSUPPORTED_CAPABILITY,
            }.get(resolution.status, UNKNOWN_CAPABILITY)
            detail = {
                "unknown": "No usable runtime evidence for this capability.",
                "conflict": "Conflicting evidence rows must be resolved by an operator.",
                "expired": "The capability evidence has expired.",
                "unsupported": "Evidence explicitly marks this capability unsupported.",
            }.get(resolution.status, "Capability could not be verified.")
            if resolution.conflicting_evidence_ids:
                detail += " Conflicts: " + ", ".join(resolution.conflicting_evidence_ids) + "."
            if resolution.evidence_id:
                detail += f" Evidence: {resolution.evidence_id}."
            blocks.append(CapabilityBlock(code, capability, detail))

        return GateResult(
            allowed=not blocks, blocks=tuple(blocks), resolutions=tuple(resolutions)
        )

    def create_seat(
        self,
        manifest: HarnessManifest,
        *,
        project_id: str,
        virtual_model: str,
        home_path: str,
        created_by: str,
        permission_profile: str | None = None,
        budget: SeatBudget | None = None,
        rate_limit: SeatKeyRateLimit | None = None,
        allow_unverified: bool = False,
        escalation_reason: str | None = None,
    ) -> tuple[SeatRecord, str]:
        """Gate, cap, bind the virtual model, then issue a scoped seat key.

        Raises :class:`SeatRefused` on every refusal; no usable seat or key is
        left behind on a failure path. The plaintext key is returned exactly
        once to the CLI and never persisted in a seat row or event.
        """
        if not self.settings.enabled:
            raise SeatRefused(
                PLANE_DISABLED, "harness_plane", "The harness plane is disabled."
            )
        protocol = self._protocol_for(manifest)
        gate = self.check_gate(
            manifest, virtual_model=virtual_model, allow_unverified=allow_unverified
        )
        if not gate.allowed:
            first = gate.blocks[0]
            raise SeatRefused(
                first.code,
                first.capability,
                f"{first.capability}: {first.reason}"
                + (f" Also: {gate.reason}" if len(gate.blocks) > 1 else ""),
            )
        open_seats = [
            seat
            for seat in self.store.list_seats(project_id)
            if seat.closed_at is None
        ]
        if len(open_seats) >= self.settings.max_seats_per_project:
            raise SeatRefused(
                MAX_SEATS_EXCEEDED,
                "seat",
                f"Project already has {len(open_seats)} open seats; the cap is "
                f"{self.settings.max_seats_per_project}.",
            )

        now = self._now()
        # Validate the budget before a key exists: an empty budget is a
        # SeatRefused, never a ValueError with an active key left behind.
        if budget is not None:
            try:
                seat_key_budget = budget.to_seat_key_budget()
            except ValueError as exc:
                raise SeatRefused("invalid_budget", "budget", str(exc)) from exc
        else:
            seat_key_budget = None

        profile = permission_profile or self._least_privilege(manifest)
        seat = SeatRecord(
            id=f"seat_{uuid4().hex}",
            project_id=project_id,
            manifest_id=manifest.id,
            manifest_sha256=manifest.sha256,
            virtual_model=virtual_model,
            protocol=protocol,
            permission_profile=profile,
            home_path=home_path,
            created_at=now,
            created_by=created_by,
            escalation_reason=escalation_reason,
            metadata={"allow_unverified": "true"} if allow_unverified else {},
        )
        self.store.create_seat(seat)
        key_id: str | None = None
        try:
            key_record, plaintext = self.key_issuer.issue_seat_key(
                project_id=project_id,
                name=f"seat:{seat.id}",
                allowed_models=(virtual_model,),
                metadata={"seat_id": seat.id},
                now=now,
            )
            key_id = key_record.key_id
            if seat_key_budget is not None and not self.key_issuer.set_budget(
                key_id, seat_key_budget
            ):
                raise SeatRefused(
                    "budget_binding_failed", "budget", "Could not bind the seat budget."
                )
            if rate_limit is not None and not self.key_issuer.set_rate_limit(
                key_id, rate_limit
            ):
                raise SeatRefused(
                    "limit_binding_failed", "rate_limit", "Could not bind the seat limit."
                )

            expires_at = now + timedelta(seconds=self.settings.seat_key_ttl_seconds)
            self.store.bind_key(
                SeatKeyBinding(
                    key_id=key_id, seat_id=seat.id, issued_at=now, expires_at=expires_at
                )
            )
            bound = replace(seat, key_id=key_id, key_expires_at=expires_at)
            self.store.save_seat(bound)
            self.store.append_event(
                SeatEvent(
                    seat.id,
                    now,
                    "seat.created",
                    f"manifest={manifest.id} model={virtual_model} profile={profile}",
                )
            )
        except Exception as original:
            # A failed launch must leave no active seat key. If revocation
            # itself fails, record it and surface it on the original error
            # without replacing its type or code.
            revoked = True
            revoke_detail = ""
            if key_id is not None:
                try:
                    revoked = self.key_issuer.revoke(key_id, self._now())
                except Exception as revoke_error:
                    revoked = False
                    revoke_detail = str(revoke_error)
                if not revoked:
                    detail = revoke_detail or "revoke returned false"
                    self.store.append_event(
                        SeatEvent(
                            seat.id,
                            self._now(),
                            "seat.key_revoke_failed",
                            f"key={key_id} {detail}",
                        )
                    )
                    note = "seat key revocation FAILED; key may remain active"
                    if isinstance(original, SeatRefused):
                        original.reason = f"{original.reason}; {note}"
                        original.args = (original.reason,)
                    else:
                        original.add_note(note)
            metadata = dict(seat.metadata or {})
            if not revoked:
                metadata["key_revoke_failed"] = "true"
            self.store.save_seat(replace(seat, closed_at=self._now(), metadata=metadata))
            raise original
        return bound, plaintext

    def resolve_key(
        self, key_id: str, *, now: datetime | None = None
    ) -> tuple[SeatRecord, SeatKeyBinding]:
        """Resolve a trusted request key id to exactly one seat, or refuse."""
        binding = self.store.get_key_binding(key_id)
        if binding is None:
            raise SeatRefused(WRONG_SEAT, "key", "Key is not a seat key.")
        moment = now or self._now()
        if binding.revoked_at is not None:
            raise SeatRefused(KEY_REVOKED, "key", "Seat key was revoked.")
        if binding.expires_at <= moment:
            raise SeatRefused(KEY_EXPIRED, "key", "Seat key has expired.")
        seat = self.store.get_seat(binding.seat_id)
        if seat is None:
            raise SeatRefused(SEAT_NOT_FOUND, "seat", "Seat row is missing.")
        if seat.closed_at is not None:
            raise SeatRefused(SEAT_CLOSED, "seat", "Seat is closed.")
        return seat, binding

    def close_seat(
        self, seat_id: str, *, reason: str = "operator closed seat"
    ) -> SeatRecord:
        seat = self.store.get_seat(seat_id)
        if seat is None:
            raise SeatRefused(SEAT_NOT_FOUND, "seat", "Seat does not exist.")
        if seat.closed_at is not None:
            return seat
        now = self._now()
        if seat.key_id is not None:
            if not self.key_issuer.revoke(seat.key_id, now):
                raise SeatRefused(
                    "revoke_failed",
                    "key",
                    "Seat key was not revoked; the seat remains open.",
                )
            old = self.store.get_key_binding(seat.key_id)
            if old is not None:
                self.store.bind_key(replace(old, revoked_at=now))
        closed = replace(seat, closed_at=now)
        self.store.save_seat(closed)
        self.store.append_event(SeatEvent(seat_id, now, "seat.closed", reason))
        return closed

    @staticmethod
    def _protocol_for(manifest: HarnessManifest) -> str:
        if len(manifest.protocols) != 1:
            raise HarnessManifestError(["A seat requires exactly one connect protocol."])
        return manifest.protocols[0]

    @staticmethod
    def _least_privilege(manifest: HarnessManifest) -> str:
        # The manifest's declared default wins; picking the first mode could
        # select a wider profile when the default is not listed first.
        declared = manifest.permissions_default
        if declared:
            return declared
        names = [mode.name for mode in manifest.permission_modes]
        return names[0] if names else "none"


class SeatRefused(Exception):
    """A seat operation was refused with an explainable, log-safe reason."""

    def __init__(self, code: str, subject: str, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.subject = subject
        self.reason = reason

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "subject": self.subject, "reason": self.reason}
