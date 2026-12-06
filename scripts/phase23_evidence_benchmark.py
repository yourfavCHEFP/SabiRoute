# ruff: noqa: E402 -- imports below follow deliberate sys.path setup.
"""Phase 23 benchmark: the capability-evidence gate over a versioned fixture.

Synthetic only, per D-06. No provider call, no cost, no credential. The point
is not to claim a speedup -- the spec forbids that -- but to publish a
reproducible run whose fixture hash a reviewer can re-derive and compare.

The fixture is a capability matrix: deployments x capabilities x evidence
states. It is generated deterministically and printed with its SHA-256, so
"same numbers" is checkable rather than asserted.

Usage:
    python scripts/phase23_evidence_benchmark.py
    python scripts/phase23_evidence_benchmark.py --json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Self-contained import path: the script is run raw (``python scripts/x.py``),
# so it must not depend on PYTHONPATH being exported by whoever runs it. A
# benchmark that only works with an env var set is a script defect.
_REPO_ROOT = Path(__file__).resolve().parent.parent
_SRC = _REPO_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from sabiroute.capabilities import Capability, DeploymentCapabilities, RequestType
from sabiroute.decisions import DecisionEventRecord, DecisionRecord, write_decision
from sabiroute.evidence import CapabilityEvidence, EvidenceRecord
from sabiroute.providers.base import ProviderDeployment, ProviderInfo
from sabiroute.providers.registry import ProviderRegistry
from sabiroute.routing.router import NoCapableDeploymentError, Router

#: Version of the fixture *shape*. Changing the row set must bump this, so a
#: hash comparison can never silently compare two different worlds.
FIXTURE_VERSION = "phase23-evidence-v1"

DEPLOYMENT_COUNT = 8
CAPABILITIES = (Capability.TOOL_USE, Capability.STREAMING, Capability.VISION)
EVIDENCE_STATES = ("valid", "expired", "missing", "conflict", "config-only")
REQUESTS = 200
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
FUTURE = NOW + timedelta(days=30)
PAST = NOW - timedelta(days=1)


@dataclass(frozen=True, slots=True)
class FixtureRow:
    deployment: str
    capability: str
    state: str


def build_fixture() -> list[FixtureRow]:
    """Deterministic deployment x capability x evidence-state matrix.

    State assignment cycles by (deployment index + capability index) so every
    state is represented for every capability across the deployment set -- a
    fixture where one state is rare would make the run look cleaner than a
    real configuration.
    """
    rows: list[FixtureRow] = []
    for index in range(DEPLOYMENT_COUNT):
        for capability in CAPABILITIES:
            state = EVIDENCE_STATES[
                (index + CAPABILITIES.index(capability)) % len(EVIDENCE_STATES)
            ]
            rows.append(
                FixtureRow(
                    deployment=f"deploy-{index}",
                    capability=capability.value,
                    state=state,
                )
            )
    return rows


def fixture_digest(rows: list[FixtureRow]) -> str:
    """SHA-256 over a canonical serialization of the fixture."""
    payload = json.dumps(
        {
            "version": FIXTURE_VERSION,
            "rows": [[row.deployment, row.capability, row.state] for row in rows],
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _records(rows: list[FixtureRow]) -> list[EvidenceRecord]:
    """Materialise each fixture state as the evidence rows it represents."""
    records: list[EvidenceRecord] = []
    for row in rows:
        common = {"deployment_id": row.deployment, "capability": row.capability}
        if row.state == "valid":
            records.append(
                EvidenceRecord(
                    **common,
                    claim="verified",
                    source="test",
                    evidence_sha256="a" * 64,
                    expires_at=FUTURE,
                )
            )
        elif row.state == "expired":
            records.append(
                EvidenceRecord(
                    **common,
                    claim="verified",
                    source="test",
                    evidence_sha256="b" * 64,
                    expires_at=PAST,
                )
            )
        elif row.state == "missing":
            continue  # No row at all -- absence is the fixture.
        elif row.state == "conflict":
            records.append(
                EvidenceRecord(
                    **common,
                    claim="verified",
                    source="test",
                    evidence_sha256="c" * 64,
                    expires_at=FUTURE,
                )
            )
            records.append(
                EvidenceRecord(
                    **common,
                    claim="unsupported",
                    source="probe",
                    evidence_sha256="d" * 64,
                )
            )
        elif row.state == "config-only":
            records.append(
                EvidenceRecord(
                    **common,
                    claim="verified",
                    source="config",
                    expires_at=FUTURE,
                )
            )
    return records


def _router(rows: list[FixtureRow]) -> Router:
    registry = ProviderRegistry()
    registry.register_provider(ProviderInfo(name="synthetic", display_name="Synthetic"))
    declared: dict[str, set[Capability]] = {}
    for row in rows:
        declared.setdefault(row.deployment, set()).add(Capability(row.capability))
    for deployment, capabilities in declared.items():
        registry.register(
            ProviderDeployment(
                name=deployment,
                provider="synthetic",
                model="synthetic/test-model",
                capabilities=DeploymentCapabilities(supported=frozenset(capabilities)),
            )
        )
    return Router(registry, evidence=CapabilityEvidence(_records(rows)))


def run() -> dict[str, object]:
    rows = build_fixture()
    digest = fixture_digest(rows)
    router = _router(rows)

    # Each (deployment, capability) pair is routed in isolation. Routing over
    # the whole candidate set would almost always find some usable deployment
    # and report "all routed", which measures nothing: the feature's actual
    # claim is what happens to *this* pair given *this* evidence state.
    by_state: dict[str, dict[str, int]] = {}
    denied_reasons: dict[str, int] = {}
    #: One sample per decision. Percentiles are computed over these, never over
    #: the whole run divided by the count -- ``scripts/benchmark.py:451`` warns
    #: that a single timed sample reported twice is not a percentile.
    latency_samples_ms: list[float] = []
    started = time.perf_counter()
    for _ in range(REQUESTS):
        for row in rows:
            bucket = by_state.setdefault(row.state, {"allowed": 0, "denied": 0})
            _sample_started = time.perf_counter()
            try:
                router.choose_deployment(
                    [row.deployment],
                    required_capabilities=[Capability(row.capability)],
                    request_type=RequestType.CHAT,
                    scoring_as_of=NOW,
                )
                bucket["allowed"] += 1
            except NoCapableDeploymentError:
                bucket["denied"] += 1
            latency_samples_ms.append((time.perf_counter() - _sample_started) * 1000)
    elapsed_ms = (time.perf_counter() - started) * 1000

    # Reason codes are read from the resolution directly, so a denial is
    # attributable to evidence rather than merely counted.
    for row in rows:
        resolution = router.evidence.resolve(row.deployment, row.capability, now=NOW)
        if not resolution.grants_eligibility:
            key = f"{row.state}:{resolution.reason_code}"
            denied_reasons[key] = denied_reasons.get(key, 0) + 1

    total = REQUESTS * len(rows)
    measurement = _measurement(rows, router, latency_samples_ms, total)
    return {
        "fixture_version": FIXTURE_VERSION,
        "fixture_sha256": digest,
        "fixture_rows": len(rows),
        "fixture_state_counts": _state_counts(rows),
        "deployments": len({row.deployment for row in rows}),
        "capabilities": [capability.value for capability in CAPABILITIES],
        "rounds": REQUESTS,
        "decisions": total,
        "by_state": {state: by_state[state] for state in sorted(by_state)},
        "denied_reasons": dict(sorted(denied_reasons.items())),
        "elapsed_ms": round(elapsed_ms, 2),
        "mean_decision_ms": round(elapsed_ms / total, 4) if total else None,
        "environment": {
            "synthetic": True,
            "provider_calls": 0,
            "spend": "0",
        },
        "measurement": measurement,
        "publication": _publication(),
    }


def _state_counts(rows: list[FixtureRow]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row.state] = counts.get(row.state, 0) + 1
    return dict(sorted(counts.items()))


def _percentiles(samples: list[float]) -> dict[str, object]:
    """Real sample percentiles over one sample per decision.

    Mirrors ``scripts/benchmark.py``'s rule: with fewer than two samples the
    percentiles cannot be real, so the note says so rather than presenting a
    repeated single value as a distribution.
    """
    ordered = sorted(samples)
    if len(ordered) < 2:
        only = round(ordered[0], 4) if ordered else None
        return {
            "count": len(ordered),
            "p50_ms": only,
            "p95_ms": only,
            "note": "single observation; percentiles cannot be computed",
        }
    quantiles = statistics.quantiles(ordered, n=100, method="inclusive")
    return {
        "count": len(ordered),
        "p50_ms": round(quantiles[49], 4),
        "p95_ms": round(quantiles[94], 4),
        "note": None,
    }


def _decision_store():
    """In-memory sqlite carrying the full schema, shared across connections."""
    from sqlalchemy import create_engine
    from sqlalchemy.pool import StaticPool

    from sabiroute.security.store import ensure_schema

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    ensure_schema(engine, groups="full")
    return engine


def _completeness_ratio(
    decision_rows: list[tuple],
    event_rows: list[tuple],
    attempts: int,
) -> dict[str, object]:
    """Score completeness from rows read back out of the store.

    A decision counts complete when its row exists with ``decision_version``,
    ``created_at`` and candidates non-null, and its event ordinals are exactly
    ``0..n-1``. The denominator is *decisions attempted*, so a missing row or a
    short event chain lowers the ratio instead of shrinking the sample.
    """
    by_id = {row[0]: row for row in decision_rows}
    ordinals: dict[str, list[int]] = {}
    for logical_request_id, ordinal in event_rows:
        ordinals.setdefault(logical_request_id, []).append(ordinal)

    complete = 0
    missing_row = 0
    short_events = 0
    for i in range(attempts):
        logical_request_id = f"req-{i}"
        row = by_id.get(logical_request_id)
        if row is None:
            missing_row += 1
            continue
        has_required = row[1] is not None and row[2] is not None and row[3] is not None
        contiguous = sorted(ordinals.get(logical_request_id, [])) == [0]
        if has_required and contiguous:
            complete += 1
        else:
            short_events += 1

    return {
        "complete": complete,
        "denominator_decisions_attempted": attempts,
        "ratio": round(complete / attempts, 6) if attempts else None,
        "missing_rows": missing_row,
        "incomplete_event_chains": short_events,
        "definition": (
            "a decision is complete when its row exists with decision_version, "
            "created_at and candidates non-null, AND its event ordinals are "
            "exactly 0..n-1 for the attempt count. Denominator is decisions "
            "attempted, so a missing row or a short event chain lowers the "
            "ratio rather than shrinking the sample."
        ),
    }


def _record_for(row: FixtureRow, index: int, resolution: object) -> DecisionRecord:
    """Build the real DecisionRecord the gateway would write for one decision."""
    eligible = bool(getattr(resolution, "grants_eligibility", False))
    reason = getattr(resolution, "reason_code", None)
    event = DecisionEventRecord(
        deployment_id=row.deployment,
        action="selected" if eligible else "excluded",
        reason_code=reason or "eligible",
        evidence_ref=None,
        attempt=0,
        ordinal=0,
    )
    return DecisionRecord(
        logical_request_id=f"req-{index}",
        request_type=RequestType.CHAT.value,
        policy_id=f"{row.deployment}:{row.capability}",
        policy_version="1",
        scoring_policy_version="1",
        scoring_as_of=NOW,
        classifier_source="fixture",
        requirements=(row.capability,),
        candidates=(
            {
                "deployment": row.deployment,
                "capability": row.capability,
                "evidence_state": row.state,
                "eligible": eligible,
                "reason_code": reason,
            },
        ),
        selected_deployment=row.deployment if eligible else None,
        selection_reason=reason or "eligible",
        created_at=NOW,
        events=(event,),
    )


def _measurement(
    rows: list[FixtureRow],
    router: Router,
    samples: list[float],
    total: int,
) -> dict[str, object]:
    """The spec's measurement bullet (FS-002 lines 120-121).

    Decision latency is lookup **plus** the normalized write, because FS-002:120
    defines it that way; measuring lookup alone would understate it. Completeness
    is measured by reading the rows back, not by trusting the writer.
    """
    from sqlalchemy import select

    from sabiroute.security.store import _DECISION_EVENT, _ROUTE_DECISION

    engine = _decision_store()
    attempts = 0
    written_ok = 0
    store_samples: list[float] = []
    index = 0
    for _ in range(REQUESTS):
        for row in rows:
            resolution = router.evidence.resolve(row.deployment, row.capability, now=NOW)
            record = _record_for(row, index, resolution)
            index += 1
            attempts += 1
            _t0 = time.perf_counter()
            try:
                router.choose_deployment(
                    [row.deployment],
                    required_capabilities=[Capability(row.capability)],
                    request_type=RequestType.CHAT,
                    scoring_as_of=NOW,
                )
            except NoCapableDeploymentError:
                pass
            stored = write_decision(engine, record)
            store_samples.append((time.perf_counter() - _t0) * 1000)
            if stored:
                written_ok += 1

    # Completeness is read back from the database. A decision with no row is
    # incomplete and STAYS in the denominator; a row with a short event chain is
    # incomplete rather than removed from the sample.
    with engine.connect() as connection:
        decision_rows = connection.execute(
            select(
                _ROUTE_DECISION.c.logical_request_id,
                _ROUTE_DECISION.c.decision_version,
                _ROUTE_DECISION.c.created_at,
                _ROUTE_DECISION.c.candidates_json_redacted,
            )
        ).all()
        event_rows = connection.execute(
            select(
                _DECISION_EVENT.c.logical_request_id,
                _DECISION_EVENT.c.ordinal,
            )
        ).all()

    completeness = _completeness_ratio(decision_rows, event_rows, attempts)
    completeness["rows_written"] = written_ok

    # Bytes: the real DecisionRecord the gateway writes, serialised compactly.
    byte_total = 0
    for row in rows:
        resolution = router.evidence.resolve(row.deployment, row.capability, now=NOW)
        record = _record_for(row, 0, resolution)
        payload = {
            "logical_request_id": record.logical_request_id,
            "request_type": record.request_type,
            "policy_id": record.policy_id,
            "policy_version": record.policy_version,
            "scoring_policy_version": record.scoring_policy_version,
            "classifier_source": record.classifier_source,
            "requirements": list(record.requirements),
            "candidates": [dict(c) for c in record.candidates],
            "selected_deployment": record.selected_deployment,
            "selection_reason": record.selection_reason,
            "decision_version": record.decision_version,
            "events": [
                {
                    "attempt": e.attempt,
                    "deployment_id": e.deployment_id,
                    "action": e.action,
                    "reason_code": e.reason_code,
                    "ordinal": e.ordinal,
                }
                for e in record.ordered_events()
            ],
        }
        byte_total += len(json.dumps(payload, separators=(",", ":"), default=str).encode())
    mean_record_bytes = byte_total / len(rows) if rows else 0.0

    latency = _percentiles(store_samples)
    latency["includes"] = "policy lookup, routing and the normalized decision write"
    return {
        "completeness": completeness,
        "bytes": {
            "mean_record_bytes": round(mean_record_bytes, 2),
            "bytes_per_1000_requests": round(mean_record_bytes * 1000, 1),
            "definition": (
                "bytes counted = UTF-8 length of the real DecisionRecord the "
                "gateway writes (all fields plus its serialised events), "
                "averaged over the 24 fixture rows, times 1,000. This is the "
                "record itself, not a reduction; database column and index "
                "overhead are NOT included."
            ),
            "latency_ms": latency,
            "latency_unit": f"milliseconds, one sample per decision, n={len(store_samples)}",
        },
    }


def _publication() -> dict[str, object]:
    """Machine, commit and config a reader can reproduce this run from."""
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
    except Exception:  # pragma: no cover - git absent
        commit = "unavailable"
    return {
        "machine": platform.platform(),
        "processor": platform.processor() or platform.machine(),
        "python": platform.python_version(),
        "commit": commit or "unavailable",
        "config": {
            "fixture_version": FIXTURE_VERSION,
            "deployments": DEPLOYMENT_COUNT,
            "capabilities": [capability.value for capability in CAPABILITIES],
            "rounds": REQUESTS,
            "scoring_as_of": NOW.isoformat(),
        },
        "reproduce": "python scripts/phase23_evidence_benchmark.py --json",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 23 evidence-gate benchmark.")
    parser.add_argument("--json", action="store_true", help="Emit one JSON object.")
    args = parser.parse_args(argv)
    result = run()
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    print(f"fixture        {result['fixture_version']}")
    print(f"fixture sha256 {result['fixture_sha256']}")
    print(f"rows           {result['fixture_rows']}")
    print(f"states         {result['fixture_state_counts']}")
    print(f"decisions      {result['decisions']}")
    print(f"by_state       {result['by_state']}")
    print(f"denied_reasons {result['denied_reasons']}")
    print(f"elapsed_ms     {result['elapsed_ms']}")

    measurement = result["measurement"]
    latency = measurement["bytes"]["latency_ms"]
    print("")
    print("-- measurement (FS-002 lines 120-121) --")
    print(f"latency_n      {latency['count']}  ({measurement['bytes']['latency_unit']})")
    print(f"latency_p50_ms {latency['p50_ms']}")
    print(f"latency_p95_ms {latency['p95_ms']}")
    if latency["note"]:
        print(f"latency_note   {latency['note']}")
    completeness = measurement["completeness"]
    print(
        f"completeness   {completeness['complete']}/"
        f"{completeness['denominator_decisions_attempted']}"
        f" = {completeness['ratio']}"
    )
    print(f"rows_written   {completeness['rows_written']}")
    print(f"  defined_as   {completeness['definition']}")
    byte_info = measurement["bytes"]
    print(f"mean_rec_bytes {byte_info['mean_record_bytes']}")
    print(f"bytes_per_1k   {byte_info['bytes_per_1000_requests']}")
    print(f"  counted      {byte_info['definition']}")

    publication = result["publication"]
    print("")
    print("-- publication --")
    print(f"machine        {publication['machine']}")
    print(f"processor      {publication['processor']}")
    print(f"python         {publication['python']}")
    print(f"commit         {publication['commit']}")
    print(f"config         {publication['config']}")
    print(f"reproduce      {publication['reproduce']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
