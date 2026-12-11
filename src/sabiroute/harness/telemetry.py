"""FS-007 H3: wire telemetry, seat state inference and the per-seat ledger.

Pure, execution-free policy. Nothing here reads prompts, provider keys or
plaintext seat keys: every input is a server-side record already carrying a
``seat_id`` derived from a validated key. Costs are tagged by provenance and
``unknown`` is never summed as zero -- ledger totals carry an explicit
``unknown_cost_count`` so a missing price can never masquerade as free usage.
"""

from __future__ import annotations

import csv
import io
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Literal, Protocol

from .host import HarnessPlaneView

if TYPE_CHECKING:
    from .seats import SeatKeyBinding, SeatRecord, SeatService

#: Q1 safe defaults: 30s idle window, three refusals before blocked.
IDLE_AFTER_SECONDS = 30
BLOCKED_AFTER_REFUSALS = 3
#: FS-007 line 43: degraded is an error *rate* over a five-minute window.
DEGRADED_WINDOW_SECONDS = 300
DEGRADED_ERROR_RATE = Decimal("0.5")

SeatState = Literal["unknown", "working", "idle", "blocked", "degraded", "closed"]
CostSource = Literal["estimate", "provider_reported", "unknown"]

#: Budget/rate-limit/authentication refusals that can block a seat. An
#: upstream error is not a refusal; it belongs to the degraded rule.
REFUSAL_EVENTS = frozenset(
 {"request.refused", "budget.exhausted", "limit.exceeded", "key.expired"}
)
IN_FLIGHT_EVENTS = frozenset({"request.started", "attempt.started"})
#: Every event that represents a completed or refused request outcome.
REQUEST_OUTCOME_EVENTS = frozenset(
 {
  "request.refused",
  "usage.recorded",
  "budget.exhausted",
  "limit.exceeded",
  "capability.blocked",
  "upstream.error",
  "key.expired",
 }
)
BLOCK_EVENTS = frozenset(
 {
  "request.refused",
  "budget.exhausted",
  "limit.exceeded",
  "capability.blocked",
  "upstream.error",
  "key.expired",
 }
)

@dataclass(frozen=True, slots=True)
class SeatEventRecord:
    """One append-only, redacted wire/seat observation."""

    seat_id: str
    at: datetime
    kind: str
    detail: str | None = None
    request_id: str | None = None


@dataclass(frozen=True, slots=True)
class UsageSample:
    """One finalized request attributed to a seat, never to a client input."""

    seat_id: str
    request_id: str
    at: datetime
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: int | None = None
    cost_source: CostSource = "unknown"
    cost_usd: Decimal | None = None
    final_status: int | None = None
    usage_source: str = "unknown"


@dataclass(frozen=True, slots=True)
class StateInference:
    """Scored state with the evidence that produced it, never a claim about mood."""

    seat_id: str
    state: SeatState
    at: datetime
    last_seen_at: datetime | None
    reason: str
    evidence_kinds: tuple[str, ...]
    refusal_count: int


@dataclass(frozen=True, slots=True)
class SeatLedgerEntry:
    seat_id: str
    request_count: int
    prompt_tokens: int
    completion_tokens: int
    latency_samples: int
    latency_ms_total: int
    estimated_cost_usd: Decimal
    provider_reported_cost_usd: Decimal
    unknown_cost_count: int
    unknown_token_count: int
    status_counts: dict[str, int]

    @property
    def average_latency_ms(self) -> Decimal | None:
        if self.latency_samples == 0:
            return None
        return Decimal(self.latency_ms_total) / Decimal(self.latency_samples)


@dataclass(frozen=True, slots=True)
class Reconciliation:
    """Compares an upstream-reported figure to a local one without guessing."""

    seat_id: str
    upstream_cost_usd: Decimal | None
    ledger_cost_usd: Decimal
    delta_usd: Decimal | None
    status: Literal["reconciled", "mismatch", "unknown"]

    def as_dict(self) -> dict[str, object]:
        return {
            "seat_id": self.seat_id,
            "upstream_cost_usd": _money(self.upstream_cost_usd),
            "ledger_cost_usd": _money(self.ledger_cost_usd),
            "delta_usd": _money(self.delta_usd),
            "status": self.status,
        }


class TelemetryStore(Protocol):
    def events_for(self, seat_id: str) -> Sequence[SeatEventRecord]: ...

    def samples_for(self, seat_id: str) -> Sequence[UsageSample]: ...

    def seat_ids(self) -> Sequence[str]: ...

    def record_event(self, event: SeatEventRecord) -> None: ...

    def record_sample(self, sample: UsageSample) -> None: ...


class TelemetryDisabled(Exception):
    """Ingestion was attempted while the harness plane was configured off."""


class SeatTelemetry:
 """Wire ingestion that derives seat identity from a validated key only."""

 def __init__(
  self,
  *,
  settings: HarnessPlaneView,
  store: TelemetryStore,
  seats: SeatService,
  now: Callable[[], datetime] | None = None,
 ) -> None:
  self.settings = HarnessPlaneView.from_settings(settings)
  self.store = store
  self.seats = seats
  self._clock = now or (lambda: datetime.now(UTC))

 def _seat(self, key_id: str) -> tuple[SeatRecord, SeatKeyBinding]:
  # Expiry is checked against the service clock, never a caller-
  # supplied observation timestamp that could be stale.
  return self.seats.resolve_key(key_id, now=self._clock())

 def ingest(
  self,
  *,
  key_id: str,
  request_id: str,
  at: datetime,
  prompt_tokens: int | None = None,
  completion_tokens: int | None = None,
  latency_ms: int | None = None,
  cost_source: CostSource = "unknown",
  cost_usd: Decimal | None = None,
  final_status: int | None = None,
  usage_source: str = "unknown",
 ) -> UsageSample:
  """Attribute one finalized successful request to its seat."""
  if not self.settings.enabled:
   raise TelemetryDisabled("harness_plane is disabled; no seat telemetry is written")
  seat, _binding = self._seat(key_id)
  sample = UsageSample(
   seat_id=seat.id,
   request_id=request_id,
   at=at,
   prompt_tokens=prompt_tokens,
   completion_tokens=completion_tokens,
   latency_ms=latency_ms,
   cost_source=cost_source,
   cost_usd=cost_usd,
   final_status=final_status,
   usage_source=usage_source,
  )
  if final_status is not None and not 200 <= final_status < 300:
      if 400 <= final_status < 500 and final_status not in (401, 403, 429):
          return sample  # client error, not a blocking refusal
      kind = (
          "limit.exceeded" if final_status == 429
          else "request.refused" if final_status in (401, 403)
          else "upstream.error" if final_status >= 500
          else "request.refused"
      )
      self.note_outcome(
          key_id=key_id, at=at, request_id=request_id, kind=kind,
          detail=f"status={final_status}",
      )
      return sample
  self.store.record_event(
   SeatEventRecord(
    seat.id, at, "usage.recorded", f"request={request_id}",
    request_id=request_id,
   )
  )
  self.store.record_sample(sample)
  return sample

 def note_outcome(
  self,
  *,
  key_id: str,
  at: datetime,
  request_id: str,
  kind: str,
  detail: str | None = None,
 ) -> None:
  """Record a refusal/error outcome so state inference sees real wire events."""
  if not self.settings.enabled:
   raise TelemetryDisabled("harness_plane is disabled; no seat telemetry is written")
  if kind not in REQUEST_OUTCOME_EVENTS or kind == "usage.recorded":
   raise ValueError(f"Not a request outcome event: {kind!r}")
  seat, _binding = self._seat(key_id)
  text = f"request={request_id}"
  if detail:
   text += f" {detail}"
  self.store.record_event(
      SeatEventRecord(seat.id, at, kind, text, request_id=request_id)
  )

 def state(
  self,
  seat_id: str,
  *,
  now: datetime,
  closed_at: datetime | None = None,
 ) -> StateInference:
  return infer_state(
   seat_id, self.store.events_for(seat_id), now=now, closed_at=closed_at
  )

 def ledger(self, seat_id: str) -> SeatLedgerEntry:
  return build_ledger(seat_id, self.store.samples_for(seat_id))

 def all_ledgers(self) -> list[SeatLedgerEntry]:
  return [self.ledger(seat_id) for seat_id in self.store.seat_ids()]

class InMemoryTelemetryStore:
    """Small deterministic store for scripted scenarios and unit tests."""

    def __init__(self) -> None:
        self.events: list[SeatEventRecord] = []
        self.samples: list[UsageSample] = []

    def record_event(self, event: SeatEventRecord) -> None:
        self.events.append(event)

    def record_sample(self, sample: UsageSample) -> None:
        self.samples.append(sample)

    def events_for(self, seat_id: str) -> Sequence[SeatEventRecord]:
        return tuple(e for e in self.events if e.seat_id == seat_id)

    def samples_for(self, seat_id: str) -> Sequence[UsageSample]:
        return tuple(s for s in self.samples if s.seat_id == seat_id)

    def seat_ids(self) -> Sequence[str]:
        seen: list[str] = []
        for seat_id in [e.seat_id for e in self.events] + [s.seat_id for s in self.samples]:
            if seat_id not in seen:
                seen.append(seat_id)
        return tuple(seen)


def infer_state(
 seat_id: str,
 events: Iterable[SeatEventRecord],
 *,
 now: datetime,
 closed_at: datetime | None = None,
 idle_after_seconds: int = IDLE_AFTER_SECONDS,
 blocked_after_refusals: int = BLOCKED_AFTER_REFUSALS,
) -> StateInference:
 """Infer one of six states from redacted wire events (FS-007 lines 42-44).

 `unknown` persists until the first request; `blocked` needs the last N
 request outcomes to be refusals; `degraded` needs an above-threshold error
 rate in a five-minute window. Never emits "thinking" or "waiting for the
 user" -- neither is observable on the wire.
 """
 rows = sorted(events, key=lambda e: e.at)
 kinds = tuple(sorted({row.kind for row in rows}))
 # One completed outcome per request; in-flight starts are tracked apart.
 by_request: dict[str, SeatEventRecord] = {}
 starts: dict[str, SeatEventRecord] = {}
 for row in rows:
     if row.kind in IN_FLIGHT_EVENTS and row.request_id:
         starts[row.request_id] = row
     if row.kind not in REQUEST_OUTCOME_EVENTS:
         continue
     key = row.request_id or f"__event_{row.at.isoformat()}_{row.kind}"
     by_request[key] = row  # last outcome for this request wins
 outcomes = sorted(by_request.values(), key=lambda e: e.at)
 completed_ids = {row.request_id for row in outcomes if row.request_id}
 in_flight = [row for key, row in starts.items() if key not in completed_ids]
 last_seen = outcomes[-1].at if outcomes else (rows[-1].at if rows else None)

 if closed_at is not None:
  return StateInference(seat_id, "closed", now, last_seen, "Seat was closed.", kinds, 0)
 if any(row.kind == "seat.closed" for row in rows):
  return StateInference(
   seat_id, "closed", now, last_seen, "Seat close event recorded.", kinds, 0
  )
 if not outcomes and not in_flight:
  return StateInference(
   seat_id,
   "unknown",
   now,
   last_seen,
   "The seat has made no request yet.",
   kinds,
   0,
  )

 last = [row.kind for row in outcomes[-blocked_after_refusals:]]
 if len(last) == blocked_after_refusals and all(k in REFUSAL_EVENTS for k in last):
  return StateInference(
   seat_id,
   "blocked",
   now,
   last_seen,
   f"Last {blocked_after_refusals} requests ended in refusals.",
   kinds,
   len(last),
  )

 recent = [
  row
  for row in outcomes
  if now - row.at <= timedelta(seconds=DEGRADED_WINDOW_SECONDS)
 ]
 errors = sum(1 for row in recent if row.kind == "upstream.error")
 if recent and Decimal(errors) / Decimal(len(recent)) > DEGRADED_ERROR_RATE:
  return StateInference(
   seat_id,
   "degraded",
   now,
   last_seen,
   f"{errors}/{len(recent)} recent outcomes were upstream errors "
   f"(window {DEGRADED_WINDOW_SECONDS}s, threshold {DEGRADED_ERROR_RATE}).",
   kinds,
   0,
  )

 if in_flight:
     return StateInference(
         seat_id,
         "working",
         now,
         last_seen,
         "A request is in flight with no completed outcome yet.",
         kinds,
         0,
     )
 if now - outcomes[-1].at <= timedelta(seconds=idle_after_seconds):
  return StateInference(
   seat_id,
   "working",
   now,
   last_seen,
   "Recent request activity within the idle window.",
   kinds,
   0,
  )
 return StateInference(
  seat_id,
  "idle",
  now,
  last_seen,
  "No request activity within the idle window.",
  kinds,
  0,
 )

def build_ledger(seat_id: str, samples: Iterable[UsageSample]) -> SeatLedgerEntry:
 """Aggregate by cost provenance; unknown cost stays unknown, never zero."""
 rows = list(samples)
 prompt = sum(sample.prompt_tokens or 0 for sample in rows)
 completion = sum(sample.completion_tokens or 0 for sample in rows)
 unknown_tokens = sum(
  1 for sample in rows if sample.prompt_tokens is None or sample.completion_tokens is None
 )
 latencies = [sample.latency_ms for sample in rows if sample.latency_ms is not None]
 estimates = sum(
  (sample.cost_usd for sample in rows
   if sample.cost_source == "estimate" and sample.cost_usd is not None),
  Decimal(0),
 )
 reported = sum(
  (sample.cost_usd for sample in rows
   if sample.cost_source == "provider_reported" and sample.cost_usd is not None),
  Decimal(0),
 )
 unknown = sum(
  1
  for sample in rows
  if sample.cost_source == "unknown" or sample.cost_usd is None
 )
 statuses = Counter(str(sample.final_status) for sample in rows)
 return SeatLedgerEntry(
  seat_id=seat_id,
  request_count=len(rows),
  prompt_tokens=prompt,
  completion_tokens=completion,
  latency_samples=len(latencies),
  latency_ms_total=sum(latencies),
  estimated_cost_usd=estimates,
  provider_reported_cost_usd=reported,
  unknown_cost_count=unknown,
  unknown_token_count=unknown_tokens,
  status_counts=dict(sorted(statuses.items())),
 )

def reconcile(
    seat_id: str,
    samples: Iterable[UsageSample],
    upstream_reported_cost_usd: Decimal | None,
    *,
    tolerance_usd: Decimal = Decimal("0.000001"),
) -> Reconciliation:
    """Reconcile reported usage against the seat ledger on synthetic runs.

    Only ``provider_reported`` rows may be compared to an upstream figure. A
    mixed ledger (estimates present, or unknown costs) cannot be asserted as
    reconciled and is reported as ``unknown`` with the delta withheld.
    """
    rows = list(samples)
    ledger = build_ledger(seat_id, rows)
    has_estimates = any(row.cost_source == "estimate" for row in rows)
    if ledger.unknown_cost_count or has_estimates:
        return Reconciliation(
            seat_id, upstream_reported_cost_usd, ledger.provider_reported_cost_usd,
            None, "unknown",
        )
    if upstream_reported_cost_usd is None:
        return Reconciliation(
            seat_id, None, ledger.provider_reported_cost_usd, None, "unknown"
        )
    delta = upstream_reported_cost_usd - ledger.provider_reported_cost_usd
    return Reconciliation(
        seat_id,
        upstream_reported_cost_usd,
        ledger.provider_reported_cost_usd,
        delta,
        "reconciled" if abs(delta) <= tolerance_usd else "mismatch",
    )


def export_csv(entries: Iterable[SeatLedgerEntry]) -> str:
    """Stable, prompt-free CSV. Costs keep their provenance as columns."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            "seat_id",
            "request_count",
            "prompt_tokens",
            "completion_tokens",
            "average_latency_ms",
            "estimated_cost_usd",
            "provider_reported_cost_usd",
            "unknown_cost_count",
            "unknown_token_count",
        ]
    )
    for entry in entries:
        writer.writerow(
            [
                entry.seat_id,
                entry.request_count,
                entry.prompt_tokens,
                entry.completion_tokens,
                "" if entry.average_latency_ms is None else str(entry.average_latency_ms),
                _money(entry.estimated_cost_usd),
                _money(entry.provider_reported_cost_usd),
                entry.unknown_cost_count,
                entry.unknown_token_count,
            ]
        )
    return buffer.getvalue()


def _money(value: Decimal | None) -> str:
    return "" if value is None else format(value, "f")
