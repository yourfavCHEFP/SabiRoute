"""Capability evidence with provenance, expiry and conflict resolution.

FS-002 Part 1. A capability *declaration* in configuration is the operator's
intent. This module carries the separate question -- *who said so, when, from
where, and until when* -- and answers it at request time.

Three rules govern resolution, and all three exist so that a capability can
never become eligible by accident:

1. **Absence is not proof.** No row, or a row with no declared expiry, resolves
   to ``unknown``. The spec's safe default (Q2) is explicit: an undeclared
   expiry is not a licence to treat a claim as verified.
2. **Intent is not evidence.** A ``config``-sourced row records that an
   operator declared support; it never grants request-time eligibility for an
   explicitly required capability (Q4). Only ``test``, ``provider-doc`` and
   ``probe`` sources can.
3. **Disagreement is not resolved by recency.** Two rows asserting different
   things about the same (deployment, capability) resolve to ``unknown`` with
   both evidence ids named. There is no last-write-wins.

Unknown is a first-class outcome throughout, matching ``capabilities.py``,
where ``CapabilityDeclaration = bool | Literal["unknown"]``.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

#: What a single evidence row asserts about a (deployment, capability) pair.
EvidenceClaim = Literal["verified", "unsupported"]

#: Who supplied the row. ``config`` is intent only -- see rule 2.
EvidenceSource = Literal["config", "test", "provider-doc", "probe"]

#: Sources that may grant request-time eligibility for a required capability.
#: ``config`` is deliberately absent: configuration declares intent, and the
#: decision record names which kind of evidence it actually used.
ELIGIBLE_SOURCES: frozenset[str] = frozenset({"test", "provider-doc", "probe"})

#: Resolved request-time status of one (deployment, capability) pair.
#: ``unknown`` covers both "no row" and "row with no expiry"; they share a
#: reason code because the operator-visible fact is the same -- there is no
#: usable runtime evidence -- while ``evidence_id`` distinguishes them.
ResolutionStatus = Literal["verified", "unsupported", "unknown", "expired", "conflict"]

#: Reason codes this module can emit. These extend, and never replace, the
#: existing ``unsupported:<capability>`` / ``unknown:<capability>`` vocabulary
#: in ``routing/router.py``.
REASON_EVIDENCE_EXPIRED = "evidence_expired"
REASON_EVIDENCE_MISSING = "evidence_missing"
REASON_EVIDENCE_CONFLICT = "evidence_conflict"


@dataclass(frozen=True, slots=True)
class EvidenceRecord:
    """One provenance row for a single (deployment, capability) claim.

    Every provenance field except ``claim`` and ``source`` is nullable, because
    the spec requires additive, nullable storage: an operator may record a
    claim before they have a hash or a test id for it.
    """

    deployment_id: str
    capability: str
    claim: EvidenceClaim
    source: EvidenceSource
    evidence_uri: str | None = None
    evidence_sha256: str | None = None
    verified_at: datetime | None = None
    expires_at: datetime | None = None
    runtime_version: str | None = None
    test_id: str | None = None

    def __post_init__(self) -> None:
        if not self.deployment_id or not self.deployment_id.strip():
            raise ValueError("EvidenceRecord requires a non-blank deployment_id.")
        if not self.capability or not self.capability.strip():
            raise ValueError("EvidenceRecord requires a non-blank capability.")
        if self.claim not in ("verified", "unsupported"):
            raise ValueError(f"Unknown evidence claim {self.claim!r}.")
        if self.source not in ("config", "test", "provider-doc", "probe"):
            raise ValueError(f"Unknown evidence source {self.source!r}.")

    @property
    def identity(self) -> str:
        """Stable id for this row, used when naming conflicts.

        Falls back to source+claim when no hash is recorded, so a conflict
        report always names something an operator can find.
        """
        return self.evidence_sha256 or f"{self.source}:{self.claim}"


@dataclass(frozen=True, slots=True)
class CapabilityResolution:
    """Request-time answer for one (deployment, capability) pair."""

    deployment_id: str
    capability: str
    status: ResolutionStatus
    reason_code: str
    evidence_id: str | None = None
    #: Every row id involved in a conflict, so an operator can remove one.
    conflicting_evidence_ids: tuple[str, ...] = ()

    @property
    def grants_eligibility(self) -> bool:
        """True only for a non-expired row from an eligible source."""
        return self.status == "verified"


class CapabilityEvidence:
    """Evidence rows for many deployments, resolved per request.

    Immutable by construction: the router holds one instance and asks it
    questions; it never mutates between requests.
    """

    __slots__ = ("_by_pair",)

    def __init__(self, records: Iterable[EvidenceRecord] = ()) -> None:
        by_pair: dict[tuple[str, str], list[EvidenceRecord]] = {}
        for record in records:
            key = (record.deployment_id.strip(), record.capability.strip())
            by_pair.setdefault(key, []).append(record)
        self._by_pair = {key: tuple(rows) for key, rows in by_pair.items()}

    def __bool__(self) -> bool:
        """True when any evidence is loaded at all.

        An empty instance means "evidence layer not configured", which the
        router uses to preserve today's config-only behaviour exactly.
        """
        return bool(self._by_pair)

    def __len__(self) -> int:
        return sum(len(rows) for rows in self._by_pair.values())

    def records_for(self, deployment_id: str, capability: str) -> tuple[EvidenceRecord, ...]:
        return self._by_pair.get((deployment_id.strip(), capability.strip()), ())

    def resolve(
        self,
        deployment_id: str,
        capability: str,
        *,
        now: datetime | None = None,
    ) -> CapabilityResolution:
        """Resolve one pair. Never raises on absent data -- absence is a status."""
        moment = now or datetime.now(UTC)
        return resolve_capability(
            deployment_id,
            capability,
            self.records_for(deployment_id, capability),
            now=moment,
        )


def resolve_capability(
    deployment_id: str,
    capability: str,
    records: Iterable[EvidenceRecord],
    *,
    now: datetime | None = None,
) -> CapabilityResolution:
    """Resolve a single (deployment, capability) pair from its evidence rows.

    Order is deliberate and matches the spec: absence and disagreement are
    both checked before any individual row is trusted.
    """
    moment = now or datetime.now(UTC)
    rows = tuple(records)

    if not rows:
        return CapabilityResolution(
            deployment_id=deployment_id,
            capability=capability,
            status="unknown",
            reason_code=REASON_EVIDENCE_MISSING,
        )

    claims = {row.claim for row in rows}
    if len(claims) > 1:
        # Both ids named; never silent last-write-wins.
        ids = tuple(sorted(row.identity for row in rows))
        return CapabilityResolution(
            deployment_id=deployment_id,
            capability=capability,
            status="conflict",
            reason_code=REASON_EVIDENCE_CONFLICT,
            evidence_id=ids[0],
            conflicting_evidence_ids=ids,
        )

    claim = next(iter(claims))
    if claim == "unsupported":
        # An explicit denial is evidence, and it denies.
        return CapabilityResolution(
            deployment_id=deployment_id,
            capability=capability,
            status="unsupported",
            reason_code=f"unsupported:{capability}",
            evidence_id=rows[0].identity,
        )

    return _resolve_verified_rows(deployment_id, capability, rows, moment)


def _resolve_verified_rows(
    deployment_id: str,
    capability: str,
    rows: tuple[EvidenceRecord, ...],
    moment: datetime,
) -> CapabilityResolution:
    """Resolve rows that all agree the capability is supported.

    Multiple agreeing rows still have to pass every gate: a single expired or
    non-eligible-source row does not get rescued by a sibling, because the
    operator-visible question is whether *usable* evidence exists.
    """
    usable = [row for row in rows if row.source in ELIGIBLE_SOURCES and row.expires_at is not None]
    if not usable:
        # Only config-sourced rows, or rows with no declared expiry. Q4 and Q2:
        # neither grants eligibility for an explicitly required capability.
        return CapabilityResolution(
            deployment_id=deployment_id,
            capability=capability,
            status="unknown",
            reason_code=REASON_EVIDENCE_MISSING,
            evidence_id=rows[0].identity,
        )

    live = [row for row in usable if _is_live(row.expires_at, moment)]
    if not live:
        return CapabilityResolution(
            deployment_id=deployment_id,
            capability=capability,
            status="expired",
            reason_code=REASON_EVIDENCE_EXPIRED,
            evidence_id=usable[0].identity,
        )

    # The earliest expiry governs: evidence is only as good as the first
    # attestation that runs out, and that is the one an operator must renew.
    first_to_expire = min(live, key=lambda row: _as_utc(row.expires_at))
    return CapabilityResolution(
        deployment_id=deployment_id,
        capability=capability,
        status="verified",
        reason_code="verified",
        evidence_id=first_to_expire.identity,
    )


def _as_utc(value: datetime | None) -> datetime:
    """Normalise to an aware UTC datetime; naive input is read as UTC."""
    assert value is not None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _is_live(expires_at: datetime | None, moment: datetime) -> bool:
    if expires_at is None:
        return False
    return _as_utc(expires_at) > _as_utc(moment)


def evidence_from_config(
    deployment_id: str,
    capability: str,
    entry: dict[str, Any] | None,
    *,
    now: datetime | None = None,
) -> EvidenceRecord:
    """Build one row from a config ``evidence`` block.

    The config surface is optional and additive: an absent block means the
    deployment keeps today's config-only behaviour. Only the fields the spec
    names are read; anything else is ignored rather than stored, so a typo in
    an evidence block cannot silently become a stored fact.
    """
    block = entry or {}
    raw_claim = str(block.get("claim") or "verified").strip().lower()
    claim: EvidenceClaim = "unsupported" if raw_claim == "unsupported" else "verified"
    raw_source = str(block.get("source") or "config").strip().lower()
    # Narrow by explicit branches: `in` over a tuple of literals does not
    # convince the type checker that a plain str is one of those literals.
    if raw_source == "test":
        source: EvidenceSource = "test"
    elif raw_source == "provider-doc":
        source = "provider-doc"
    elif raw_source == "probe":
        source = "probe"
    else:
        source = "config"
    return EvidenceRecord(
        deployment_id=deployment_id,
        capability=capability,
        claim=claim,
        source=source,
        evidence_uri=_optional_str(block.get("evidence_uri")),
        evidence_sha256=_optional_str(block.get("evidence_sha256")),
        verified_at=_optional_datetime(block.get("verified_at")),
        expires_at=_optional_datetime(block.get("expires_at")),
        runtime_version=_optional_str(block.get("runtime_version")),
        test_id=_optional_str(block.get("test_id")),
    )


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _optional_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return _as_utc(value)
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        # An unparseable timestamp is not a licence to guess: drop the field
        # rather than invent an expiry.
        return None
    return _as_utc(parsed)


def build_evidence_from_config(
    deployments: Iterable[tuple[str, dict[str, Any] | None]],
    *,
    now: datetime | None = None,
) -> CapabilityEvidence:
    """Assemble an evidence set from per-deployment ``capability_evidence`` maps.

    Each entry maps a capability name to an evidence block. Deployments with
    no block contribute nothing, which keeps ``CapabilityEvidence`` falsy when
    the feature is entirely unconfigured.
    """
    records: list[EvidenceRecord] = []
    for deployment_id, blocks in deployments:
        for capability, block in (blocks or {}).items():
            records.append(
                evidence_from_config(
                    deployment_id,
                    str(capability),
                    block if isinstance(block, dict) else None,
                    now=now,
                )
            )
    return CapabilityEvidence(records)


__all__ = [
    "CapabilityEvidence",
    "CapabilityResolution",
    "ELIGIBLE_SOURCES",
    "EvidenceClaim",
    "EvidenceRecord",
    "EvidenceSource",
    "REASON_EVIDENCE_CONFLICT",
    "REASON_EVIDENCE_EXPIRED",
    "REASON_EVIDENCE_MISSING",
    "ResolutionStatus",
    "build_evidence_from_config",
    "evidence_from_config",
    "resolve_capability",
]
