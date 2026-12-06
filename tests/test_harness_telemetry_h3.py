"""FS-007 H3 done-when: state inference on scripted scenarios, ledger
reconciliation on synthetic runs, and flag-off/no-prompt invariants.

No harness, provider, database, Redis or cloud service is used. Every sample
is synthetic and carries a server-derived seat id.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sabiroute.config.models import HarnessPlaneSettings
from sabiroute.harness import (
    InMemoryTelemetryStore,
    SeatEventRecord,
    SeatRefused,
    SeatTelemetry,
    TelemetryDisabled,
    UsageSample,
    build_ledger,
    export_csv,
    infer_state,
    reconcile,
)

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
SEAT = "seat_synthetic"


def events(*pairs: tuple[int, str]) -> list[SeatEventRecord]:
    return [
        SeatEventRecord(
            SEAT,
            NOW + timedelta(seconds=offset),
            kind,
            "synthetic",
            request_id=f"req-{offset}",
        )
        for offset, kind in pairs
    ]


def sample(
    *,
    cost_source: str = "provider_reported",
    cost: Decimal | None = Decimal("0.10"),
    tokens: int | None = 100,
    latency: int = 250,
    status: int = 200,
    request_id: str = "req-1",
) -> UsageSample:
    return UsageSample(
        seat_id=SEAT,
        request_id=request_id,
        at=NOW,
        prompt_tokens=tokens,
        completion_tokens=None if tokens is None else tokens // 2,
        latency_ms=latency,
        cost_source=cost_source,  # type: ignore[arg-type]
        cost_usd=cost,
        final_status=status,
    )


# ---------------------------------------------------------------------------
# State inference: every rule, scored against scripted scenarios
# ---------------------------------------------------------------------------

class TestStateInference:
    def test_unknown_before_first_request(self) -> None:
        # A created seat with no request is still unknown, not working/idle.
        result = infer_state(SEAT, events((0, "seat.created")), now=NOW)
        assert result.state == "unknown"
        assert "no request yet" in result.reason
        assert infer_state(SEAT, [], now=NOW).state == "unknown"

    def test_recent_activity_is_working(self) -> None:
        rows = events((-10, "seat.created"), (-5, "request.started"))
        result = infer_state(SEAT, rows, now=NOW)
        assert result.state == "working"
        assert result.last_seen_at == NOW - timedelta(seconds=5)
        assert set(result.evidence_kinds) == {"seat.created", "request.started"}

    def test_idle_after_thirty_seconds(self) -> None:
        rows = events((-31, "usage.recorded"))
        result = infer_state(SEAT, rows, now=NOW)
        assert result.state == "idle"
        assert "idle window" in result.reason

    def test_blocked_only_on_last_three_refusals(self) -> None:
        rows = events(
            (-30, "request.refused"),
            (-20, "budget.exhausted"),
            (-10, "limit.exceeded"),
        )
        result = infer_state(SEAT, rows, now=NOW)
        assert result.state == "blocked"
        assert result.refusal_count == 3
        assert "Last 3 requests ended in refusals" in result.reason

        # A success after three refusals clears blocked, and an upstream
        # error is not a budget/rate-limit/authentication refusal.
        recovered = infer_state(SEAT, [*rows, events((-1, "usage.recorded"))[0]], now=NOW)
        assert recovered.state == "working"
        mixed = infer_state(
            SEAT,
            events((-30, "request.refused"), (-20, "upstream.error"), (-10, "limit.exceeded")),
            now=NOW,
        )
        assert mixed.state != "blocked"

    def test_start_events_do_not_pollute_blocked_or_degraded_rates(self) -> None:
        starts_and_refusals = []
        for offset in (-30, -20, -10):
            starts_and_refusals.append(
                SeatEventRecord(
                    SEAT,
                    NOW + timedelta(seconds=offset),
                    "request.started",
                    "synthetic",
                    request_id=f"req-{offset}",
                )
            )
            starts_and_refusals.append(
                SeatEventRecord(
                    SEAT,
                    NOW + timedelta(seconds=offset),
                    "request.refused",
                    "synthetic",
                    request_id=f"req-{offset}",
                )
            )
        assert infer_state(SEAT, starts_and_refusals, now=NOW).state == "blocked"

        pair = [
            SeatEventRecord(
                SEAT,
                NOW - timedelta(seconds=2),
                "request.started",
                "synthetic",
                request_id="req-1",
            ),
            SeatEventRecord(
                SEAT,
                NOW - timedelta(seconds=1),
                "upstream.error",
                "synthetic",
                request_id="req-1",
            ),
        ]
        assert infer_state(SEAT, pair, now=NOW).state == "degraded"

    def test_in_flight_request_is_working_even_after_the_idle_window(self) -> None:
        old_start = events((-60, "request.started"))
        assert infer_state(SEAT, old_start, now=NOW).state == "working"
        mixed = [
            SeatEventRecord(
                SEAT,
                NOW - timedelta(hours=2),
                "usage.recorded",
                "synthetic",
                request_id="old",
            ),
            *old_start,
        ]
        assert infer_state(SEAT, mixed, now=NOW).state == "working"

    def test_in_flight_start_does_not_dilute_the_degraded_error_rate(self) -> None:
        rows = [
            SeatEventRecord(
                SEAT,
                NOW - timedelta(seconds=2),
                "upstream.error",
                "synthetic",
                request_id="req-1",
            ),
            SeatEventRecord(
                SEAT,
                NOW - timedelta(seconds=1),
                "request.started",
                "synthetic",
                request_id="req-2",
            ),
        ]
        assert infer_state(SEAT, rows, now=NOW).state == "degraded"

    def test_degraded_requires_an_error_rate_in_the_five_minute_window(self) -> None:
        rows = events(
            (-120, "upstream.error"),
            (-60, "upstream.error"),
            (-30, "usage.recorded"),
        )
        result = infer_state(SEAT, rows, now=NOW)
        assert result.state == "degraded"
        assert "2/3 recent outcomes" in result.reason

        stale = infer_state(SEAT, events((-3600, "upstream.error")), now=NOW)
        assert stale.state == "idle"
        assert "degraded" not in stale.reason

    def test_closed_beats_all_other_rules(self) -> None:
        rows = events((-1, "upstream.error"), (-2, "request.refused"), (-3, "seat.closed"))
        assert infer_state(SEAT, rows, now=NOW).state == "closed"
        assert infer_state(SEAT, rows, now=NOW, closed_at=NOW).state == "closed"

    def test_never_claims_unobservable_states(self) -> None:
        rows = events((-1, "usage.recorded"))
        result = infer_state(SEAT, rows, now=NOW)
        assert result.state in {"unknown", "working", "idle", "blocked", "degraded", "closed"}
        for forbidden in ("thinking", "waiting for the user"):
            assert forbidden not in result.reason


# ---------------------------------------------------------------------------
# Ledger: provenance, unknown costs, reconciliation and CSV
# ---------------------------------------------------------------------------

class TestLedger:
    def test_unknown_cost_is_never_counted_as_zero(self) -> None:
        ledger = build_ledger(
            SEAT,
            [
                sample(cost_source="estimate", cost=Decimal("0.10")),
                sample(cost_source="unknown", cost=None, request_id="req-2"),
            ],
        )
        assert ledger.estimated_cost_usd == Decimal("0.10")
        assert ledger.provider_reported_cost_usd == Decimal(0)
        assert ledger.unknown_cost_count == 1
        assert ledger.request_count == 2
        assert ledger.prompt_tokens == 200
        assert ledger.completion_tokens == 100

    def test_reconciles_against_upstream_reported_usage(self) -> None:
        rows = [
            sample(cost=Decimal("0.10"), request_id="req-1"),
            sample(cost=Decimal("0.25"), request_id="req-2", tokens=250, latency=100),
        ]
        result = reconcile(SEAT, rows, Decimal("0.35"))
        assert result.status == "reconciled"
        assert result.delta_usd == Decimal("0")
        assert result.as_dict()["status"] == "reconciled"

    def test_mismatch_is_reported_not_silently_absorbed(self) -> None:
        result = reconcile(SEAT, [sample()], Decimal("0.11"))
        assert result.status == "mismatch"
        assert result.delta_usd == Decimal("0.01")

    def test_missing_or_estimated_cost_cannot_claim_reconciliation(self) -> None:
        unknown = reconcile(SEAT, [sample(cost_source="unknown", cost=None)], Decimal("0.10"))
        assert unknown.status == "unknown" and unknown.delta_usd is None
        estimated = reconcile(SEAT, [sample(cost_source="estimate")], Decimal("0.10"))
        assert estimated.status == "unknown"
        no_upstream = reconcile(SEAT, [sample()], None)
        assert no_upstream.status == "unknown"

    def test_zero_cost_estimate_rows_still_block_reconciliation(self) -> None:
        result = reconcile(
            SEAT,
            [sample(cost_source="estimate", cost=Decimal("0"), request_id="req-z")],
            Decimal("0"),
        )
        assert result.status == "unknown"
        assert result.delta_usd is None

    def test_missing_token_counts_are_counted_as_unknown(self) -> None:
        ledger = build_ledger(SEAT, [sample(tokens=None)])
        assert ledger.unknown_token_count == 1
        assert "unknown_token_count" in export_csv([ledger])

    def test_csv_is_stable_prompt_free_and_provenance_tagged(self) -> None:
        ledger = build_ledger(SEAT, [sample(latency=200)])
        text = export_csv([ledger])
        assert text.startswith("seat_id,request_count,prompt_tokens,completion_tokens,")
        assert SEAT in text
        assert "provider_reported_cost_usd" in text
        assert "unknown_cost_count" in text
        assert text == export_csv([ledger])  # deterministic
        assert "prompt" not in text.splitlines()[1].lower() or "prompt_tokens" in text

    def test_average_latency_requires_a_sample(self) -> None:
        assert build_ledger(SEAT, [sample(latency=None)]).average_latency_ms is None
        assert build_ledger(SEAT, [sample(latency=200)]).average_latency_ms == Decimal(200)


# ---------------------------------------------------------------------------
# Ingestion: flag gate, key-derived identity, refusal paths
# ---------------------------------------------------------------------------

class StubSeats:
    def __init__(self, *, seat_id: str = SEAT, refuse: bool = False) -> None:
        self.seat_id = seat_id
        self.refuse = refuse
        self.resolved_at: datetime | None = None

    def resolve_key(self, key_id: str, *, now: datetime | None = None):
        self.resolved_at = now
        if self.refuse:
            raise SeatRefused("seat_key_wrong_seat", "key", "Key is not a seat key.")
        from sabiroute.harness import SeatKeyBinding, SeatRecord

        binding = SeatKeyBinding(key_id, self.seat_id, NOW, NOW + timedelta(hours=12))
        seat = SeatRecord(
            id=self.seat_id,
            project_id="project-1",
            manifest_id="opencode",
            manifest_sha256=None,
            virtual_model="sabiroute-coding",
            protocol="openai_chat",
            permission_profile="default",
            home_path="/tmp/seat-home/synthetic",
            created_at=NOW,
            created_by="operator",
            key_id=key_id,
        )
        return seat, binding


def telemetry(
    *,
    enabled: bool = True,
    store: InMemoryTelemetryStore | None = None,
    seats: StubSeats | None = None,
):
    return SeatTelemetry(
        settings=HarnessPlaneSettings(enabled=enabled),
        store=store or InMemoryTelemetryStore(),
        seats=seats or StubSeats(),
        now=lambda: NOW,
    )


class TestIngestion:
    def test_disabled_plane_writes_nothing(self) -> None:
        store = InMemoryTelemetryStore()
        svc = telemetry(enabled=False, store=store)
        with pytest.raises(TelemetryDisabled):
            svc.ingest(key_id="key0001", request_id="req-1", at=NOW)
        assert store.events == [] and store.samples == []

    def test_seat_id_comes_only_from_validated_key(self) -> None:
        store = InMemoryTelemetryStore()
        svc = telemetry(store=store)
        written = svc.ingest(
            key_id="key0001",
            request_id="req-1",
            at=NOW,
            prompt_tokens=10,
            completion_tokens=5,
            latency_ms=100,
            cost_source="provider_reported",
            cost_usd=Decimal("0.10"),
            final_status=200,
        )
        assert written.seat_id == SEAT
        assert list(store.samples) == [written]
        assert store.events[0].kind == "usage.recorded"
        assert svc.ledger(SEAT).request_count == 1
        assert svc.state(SEAT, now=NOW).state == "working"

    def test_outcomes_are_written_and_state_is_inferred_from_them(self) -> None:
        store = InMemoryTelemetryStore()
        svc = telemetry(store=store)
        svc.note_outcome(key_id="key0001", at=NOW, request_id="req-1", kind="limit.exceeded")
        assert [row.kind for row in store.events] == ["limit.exceeded"]
        svc.note_outcome(key_id="key0001", at=NOW, request_id="req-2", kind="budget.exhausted")
        svc.note_outcome(key_id="key0001", at=NOW, request_id="req-3", kind="request.refused")
        assert svc.state(SEAT, now=NOW).state == "blocked"

    def test_non_2xx_ingestion_is_not_recorded_as_successful_usage(self) -> None:
        store = InMemoryTelemetryStore()
        svc = telemetry(store=store)
        for index in range(3):
            svc.ingest(
                key_id="key0001", request_id=f"req-{index}", at=NOW,
                final_status=429,
            )
        assert [row.kind for row in store.events] == ["limit.exceeded"] * 3
        assert store.samples == []
        assert svc.state(SEAT, now=NOW).state == "blocked"

    def test_ordinary_client_errors_do_not_block_a_seat(self) -> None:
        store = InMemoryTelemetryStore()
        svc = telemetry(store=store)
        for index in range(3):
            svc.ingest(
                key_id="key0001", request_id=f"req-{index}", at=NOW,
                final_status=404,
            )
        assert store.events == [] and store.samples == []
        assert svc.state(SEAT, now=NOW).state == "unknown"

    def test_expiry_uses_service_clock_not_ingestion_timestamp(self) -> None:
        seats = StubSeats()
        svc = telemetry(seats=seats)
        svc.ingest(key_id="key0001", request_id="req-1", at=NOW - timedelta(days=2))
        assert seats.resolved_at == NOW

    def test_unbound_key_is_refused_before_any_write(self) -> None:
        store = InMemoryTelemetryStore()
        svc = SeatTelemetry(
            settings=HarnessPlaneSettings(enabled=True),
            store=store,
            seats=StubSeats(refuse=True),
        )
        with pytest.raises(SeatRefused):
            svc.ingest(key_id="key9999", request_id="req-1", at=NOW)
        assert store.samples == [] and store.events == []
