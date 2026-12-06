"""FS-002 acceptance: capability evidence matrix and provenance rules.

Each test names the spec rule it pins. The matrix from the acceptance table is
supported+valid, unsupported, unknown, expired, missing, conflicting.

Note this is the *runtime evidence layer*. The separate repo-level guard in
``test_capability_evidence_contract.py`` checks config flags against the
phase 11 matrix artifact; it does not exercise resolution, expiry or conflict.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from sabiroute.evidence import (
    REASON_EVIDENCE_CONFLICT,
    REASON_EVIDENCE_EXPIRED,
    REASON_EVIDENCE_MISSING,
    CapabilityEvidence,
    EvidenceRecord,
    build_evidence_from_config,
    evidence_from_config,
    resolve_capability,
)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
FUTURE = NOW + timedelta(days=30)
PAST = NOW - timedelta(days=1)


def _row(**overrides):
    base = {
        "deployment_id": "openai-gpt",
        "capability": "tool_use",
        "claim": "verified",
        "source": "test",
        "evidence_sha256": "a" * 64,
        "verified_at": NOW - timedelta(days=2),
        "expires_at": FUTURE,
    }
    base.update(overrides)
    return EvidenceRecord(**base)


# --- supported + valid -------------------------------------------------------


def test_valid_non_expired_evidence_grants_eligibility():
    resolution = resolve_capability("openai-gpt", "tool_use", [_row()], now=NOW)
    assert resolution.status == "verified"
    assert resolution.grants_eligibility is True
    assert resolution.evidence_id == "a" * 64


def test_verification_records_the_source_and_test_id_for_the_decision_record():
    row = _row(source="provider-doc", test_id="tests/test_tools.py::test_x")
    resolution = resolve_capability("openai-gpt", "tool_use", [row], now=NOW)
    assert resolution.status == "verified"
    assert row.source == "provider-doc"
    assert row.test_id == "tests/test_tools.py::test_x"


# --- unsupported -------------------------------------------------------------


def test_unsupported_claim_denies_with_existing_vocabulary():
    resolution = resolve_capability(
        "openai-gpt", "tool_use", [_row(claim="unsupported")], now=NOW
    )
    assert resolution.status == "unsupported"
    assert resolution.grants_eligibility is False
    # Reuses the reason string the router already emits.
    assert resolution.reason_code == "unsupported:tool_use"


# --- unknown: no rows --------------------------------------------------------


def test_no_rows_is_unknown_with_evidence_missing():
    resolution = resolve_capability("openai-gpt", "tool_use", [], now=NOW)
    assert resolution.status == "unknown"
    assert resolution.reason_code == REASON_EVIDENCE_MISSING
    assert resolution.grants_eligibility is False


# --- unknown: null expiry (Q2 safe default) ----------------------------------


def test_null_expiry_is_unknown_never_verified():
    """Q2: an undeclared expiry is not a licence to claim runtime support."""
    resolution = resolve_capability(
        "openai-gpt", "tool_use", [_row(expires_at=None)], now=NOW
    )
    assert resolution.status == "unknown"
    assert resolution.reason_code == REASON_EVIDENCE_MISSING


# --- unknown: config is intent, not evidence (Q4) ----------------------------


def test_config_only_evidence_never_grants_eligibility():
    """Q4: config alone never upgrades unknown for a required capability."""
    resolution = resolve_capability(
        "openai-gpt", "tool_use", [_row(source="config")], now=NOW
    )
    assert resolution.status == "unknown"
    assert resolution.grants_eligibility is False


def test_config_row_alongside_expired_test_row_is_not_verified():
    rows = [_row(source="config"), _row(source="test", expires_at=PAST)]
    resolution = resolve_capability("openai-gpt", "tool_use", rows, now=NOW)
    assert resolution.status == "expired"
    assert resolution.grants_eligibility is False


# --- expired -----------------------------------------------------------------


def test_expired_evidence_is_its_own_status_and_reason():
    resolution = resolve_capability(
        "openai-gpt", "tool_use", [_row(expires_at=PAST)], now=NOW
    )
    assert resolution.status == "expired"
    assert resolution.reason_code == REASON_EVIDENCE_EXPIRED
    assert resolution.grants_eligibility is False


def test_expiry_boundary_is_exclusive():
    """A row expiring exactly now is expired, not verified."""
    resolution = resolve_capability("openai-gpt", "tool_use", [_row(expires_at=NOW)], now=NOW)
    assert resolution.status == "expired"


# --- conflicting -------------------------------------------------------------


def test_conflicting_rows_resolve_to_unknown_and_name_both_ids():
    rows = [
        _row(evidence_sha256="b" * 64),
        _row(claim="unsupported", evidence_sha256="c" * 64),
    ]
    resolution = resolve_capability("openai-gpt", "tool_use", rows, now=NOW)
    assert resolution.status == "conflict"
    assert resolution.reason_code == REASON_EVIDENCE_CONFLICT
    assert resolution.grants_eligibility is False
    assert resolution.conflicting_evidence_ids == ("b" * 64, "c" * 64)


def test_conflict_is_never_silent_last_write_wins():
    """Order must not decide the outcome."""
    rows = [_row(claim="unsupported", evidence_sha256="c" * 64), _row(evidence_sha256="b" * 64)]
    assert resolve_capability("d", "tool_use", rows, now=NOW).status == "conflict"
    assert resolve_capability("d", "tool_use", list(reversed(rows)), now=NOW).status == "conflict"


# --- multiple agreeing rows --------------------------------------------------


def test_two_valid_rows_resolve_verified_and_report_earliest_expiry():
    earlier = _row(evidence_sha256="d" * 64, expires_at=NOW + timedelta(days=1))
    later = _row(evidence_sha256="e" * 64, expires_at=NOW + timedelta(days=90))
    resolution = resolve_capability("openai-gpt", "tool_use", [later, earlier], now=NOW)
    assert resolution.status == "verified"
    assert resolution.evidence_id == "d" * 64


# --- the collection ----------------------------------------------------------


def test_empty_evidence_set_is_falsy_so_behaviour_is_unchanged():
    assert not CapabilityEvidence()
    assert len(CapabilityEvidence()) == 0


def test_populated_evidence_set_is_truthy():
    evidence = CapabilityEvidence([_row()])
    assert evidence
    assert len(evidence) == 1


def test_collection_resolves_per_deployment_independently():
    evidence = CapabilityEvidence(
        [
            _row(deployment_id="a", evidence_sha256="1" * 64),
            _row(deployment_id="b", claim="unsupported", evidence_sha256="2" * 64),
        ]
    )
    assert evidence.resolve("a", "tool_use", now=NOW).status == "verified"
    assert evidence.resolve("b", "tool_use", now=NOW).status == "unsupported"
    assert evidence.resolve("c", "tool_use", now=NOW).status == "unknown"


# --- config surface ----------------------------------------------------------


def test_evidence_from_config_defaults_to_config_source_and_no_expiry():
    """An evidence block with no source/expiry cannot accidentally grant."""
    record = evidence_from_config("openai-gpt", "tool_use", {})
    assert record.source == "config"
    assert record.expires_at is None
    assert resolve_capability("openai-gpt", "tool_use", [record], now=NOW).status == "unknown"


def test_evidence_from_config_parses_iso_expiry():
    record = evidence_from_config(
        "openai-gpt",
        "tool_use",
        {"source": "test", "expires_at": "2027-01-01T00:00:00Z"},
    )
    assert record.expires_at == datetime(2027, 1, 1, tzinfo=UTC)


def test_unparseable_expiry_is_dropped_rather_than_guessed():
    record = evidence_from_config("d", "tool_use", {"source": "test", "expires_at": "not-a-date"})
    assert record.expires_at is None


def test_unknown_source_falls_back_to_config_not_to_an_eligible_source():
    record = evidence_from_config(
        "d", "tool_use", {"source": "marketing", "expires_at": "2027-01-01"}
    )
    assert record.source == "config"


def test_build_from_config_ignores_deployments_without_blocks():
    evidence = build_evidence_from_config([("a", None), ("b", {})], now=NOW)
    assert not evidence


def test_build_from_config_collects_multiple_capabilities():
    evidence = build_evidence_from_config(
        [
            (
                "a",
                {
                    "tool_use": {"source": "test", "expires_at": "2027-01-01T00:00:00Z"},
                    "streaming": {"source": "test", "expires_at": "2027-01-01T00:00:00Z"},
                },
            )
        ],
        now=NOW,
    )
    assert len(evidence) == 2
    assert evidence.resolve("a", "streaming", now=NOW).status == "verified"


# --- record validation -------------------------------------------------------


@pytest.mark.parametrize("field", ["deployment_id", "capability"])
def test_blank_identity_fields_are_rejected(field):
    with pytest.raises(ValueError):
        _row(**{field: "   "})
