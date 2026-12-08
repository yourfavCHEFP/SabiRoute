# FS-013: Durable offline queue

- **Status:** Accepted (2026-12-09, owner)
- **Date:** 2026-12-09
- **Phase:** 44 (L-5, feature 12 part b)
- **Depends on:** phase 41 (FS-010 local-model fallback), phase 17 (security), phase 18
  (telemetry), phase 20 (operations)
- **Precedent:** FS-010 (fallback), TBR-06 (durable batch job state)

## Why this exists

FS-010 gives a request one more place to land when the cloud is gone. When the local
model is also unavailable — a laptop on a plane, a machine that just booted, a
network that is down for an hour — the request still dies, and the work behind it is
lost.

A durable queue turns "lost" into "deferred". The risk is equally clear: a queue that
silently replays a request the user has forgotten about, twice, or out of order, is
worse than a clean failure. This spec is written to make replay **boring**: explicit,
bounded, idempotent, and visible.

## Goals

1. When a request cannot be served by any route including the local fallback, persist
   it durably and return a receipt instead of an error.
2. Replay it when connectivity returns, at-least-once, deduplicated by an
   idempotency key the client supplies.
3. Never queue what cannot be replayed honestly.

## Non-goals

- A general job system. TBR-06 already provides durable batch jobs; this queue is for
  interactive requests that failed, and it does not replace or extend the batch store.
- Background prefetch, speculative execution, or scheduling.
- Multi-node queues. This is a single-machine, single-process queue backed by SQLite.
  A distributed queue is a different product.
- Guaranteeing delivery. The queue guarantees *durability of the attempt*, not
  success; a replayed request can still fail, and then it is reported as failed.

## 1. What may be queued

A request is eligible only when **all** of these hold:

| Condition | Why |
|---|---|
| Every route failed, including the local fallback | The queue is a last resort, not a retry layer |
| The client sent an `Idempotency-Key` header | Replay without one cannot be deduplicated |
| `stream: false` | A stream cannot be replayed honestly; the caller is gone |
| The request carries no tool calls, **or** the client set `x-sabiroute-replay-safe: true` | Tool calls have side effects; replaying them is a decision the client must make |
| The request body is under `max_body_bytes` | Bounded storage |
| The queue is below `max_entries` | Bounded storage |

A request that fails any condition is **not** queued and the original error is
returned unchanged. The response says which condition failed, so the client can fix
it rather than guess.

## 2. The receipt

When a request is queued, the caller gets `202 Accepted`:

```json
{
  "queued": true,
  "queue_id": "q_01J...",
  "idempotency_key": "client-supplied",
  "expires_at": "2026-12-10T10:00:00Z",
  "position": 3,
  "sabiroute": {"queued_reason": "all_routes_unavailable"}
}
```

`202` is not success. It means "accepted for later", and the body says so. A client
that treats `202` as a completed answer is misusing the contract, and the header
`x-sabiroute-queued: true` makes that hard to do by accident.

## 3. Storage

SQLite at `.sabiroute/queue.db`, one table:

| Column | Notes |
|---|---|
| `queue_id` | ULID, monotonic |
| `idempotency_key` | unique per client scope |
| `client_scope` | derived from the auth identity, never the raw key |
| `body_sha256` | digest of the stored body |
| `body` | the request body, redacted per phase 17 |
| `enqueued_at`, `expires_at` | TTL |
| `attempts`, `last_error_class` | replay bookkeeping |
| `state` | `pending`, `replaying`, `delivered`, `failed`, `expired` |

- The body is stored **redacted** using the phase 17 redaction path. A queue that
  stores raw prompts is a second copy of user content with weaker controls than the
  first.
- `client_scope` is a hash of the auth identity, so one client cannot read or drain
  another's entries.

## 4. Replay

```
sabiroute queue status
sabiroute queue drain [--limit N] [--dry-run]
sabiroute queue purge --expired
```

- Replay is **manual by default**. `queue.auto_drain: false` is the default; an
  operator runs `drain`, or enables auto-drain explicitly.
- Ordering is FIFO per `client_scope`. Entries from different clients may interleave;
  entries within one client never do.
- Replay is at-least-once. Deduplication is by `idempotency_key`: if the downstream
  provider already saw that key, the entry is marked `delivered` without a second
  call. Where the provider has no idempotency support, the entry is replayed and the
  duplicate risk is stated in `queue status` rather than hidden.
- A replayed request that fails again increments `attempts`. At
  `max_attempts` (default 3) the entry moves to `failed` and stays there until
  purged. It is never silently dropped.
- `--dry-run` reports what would be replayed and makes no calls.

## 5. Expiry

- Default TTL: 24 hours, configurable 1 hour to 7 days.
- An expired entry moves to `expired` and is purged on the next `purge` run.
- Expiry is checked at replay time as well as by the purge command, so a stale entry
  is never replayed just because nobody ran `purge`.

## 6. Failure behaviour

| Failure | Outcome |
|---|---|
| Queue full | Request not queued; original error returned with `queue_full` |
| Body over `max_body_bytes` | Not queued; original error returned with `body_too_large` |
| No `Idempotency-Key` | Not queued; original error returned with `idempotency_key_required` |
| Streaming request | Not queued; original error returned with `stream_not_queueable` |
| SQLite write fails | Original error returned; the queue never masks a storage failure as a queue success |
| Replay fails | `attempts` incremented; entry stays `pending` until `max_attempts` |
| Queue file corrupt | `queue status` reports `corrupt` and refuses to drain; no partial replay |

**The queue never turns a failure into a success.** If the entry cannot be stored,
the caller gets the original error.

## 7. Configuration

```yaml
queue:
  enabled: false            # default off
  path: .sabiroute/queue.db
  max_entries: 1000
  max_body_bytes: 262144
  ttl_hours: 24
  max_attempts: 3
  auto_drain: false
```

With `enabled: false` no request is ever queued and the CLI verbs refuse with
`queue_disabled`.

## 8. Rollback and flag-off behaviour

Flag off stops all enqueues and all drains. Existing entries remain on disk and
readable through `queue status`; they are not deleted by a rollback. Removing the
feature removes one module, one SQLite file and one config block.

## 9. Acceptance tests

| # | Test | Expected |
|---|---|---|
| 1 | All routes fail, local fails, key present | `202`, receipt, entry `pending` |
| 2 | Same without `Idempotency-Key` | Original error, `idempotency_key_required` |
| 3 | Streaming request | Original error, `stream_not_queueable` |
| 4 | Tool-call request without replay-safe flag | Original error, not queued |
| 5 | Tool-call request with replay-safe flag | Queued |
| 6 | Queue at `max_entries` | Original error, `queue_full` |
| 7 | Body over `max_body_bytes` | Original error, `body_too_large` |
| 8 | Drain replays in FIFO order per client | Order preserved |
| 9 | Duplicate `idempotency_key` | Second entry refused, first untouched |
| 10 | Replay fails 3 times | Entry `failed`, retained, not dropped |
| 11 | Entry past TTL | Not replayed, `expired`, purged on `purge` |
| 12 | `--dry-run` | Reports, makes no calls |
| 13 | Stored body inspected | Redacted per phase 17 |
| 14 | Client A drains | Client B's entries untouched |
| 15 | Flag off | `queue_disabled`, nothing stored |
| 16 | Full suite | No regression |

## 10. Build slice

One slice, phase 44. Estimated 12 days (phase map): schema and store (2), enqueue
path and eligibility gate (2), replay and dedupe (3), CLI verbs (1.5), expiry and
purge (1), tests (2.5).

## 11. Decisions taken in this spec (owner-overturnable)

- **D-1:** The queue is a last resort, consulted only after every route and the local
  fallback have failed.
- **D-2:** An `Idempotency-Key` is mandatory; without one the request is not queued.
- **D-3:** Streaming requests are never queued.
- **D-4:** Tool-call requests are queued only with an explicit client opt-in.
- **D-5:** Bodies are stored redacted, never raw.
- **D-6:** Replay is manual by default; auto-drain is opt-in.
- **D-7:** The queue never converts a failure into a success.
- **D-8:** Failed entries are retained until purged, never silently dropped.

## Approval

Accepted by the SabiRoute owner on 2026-12-09. The verbatim acceptance is recorded
in `docs/planning/APPROVALS.md` under "FS-013 (durable offline queue)".

Approved by: SabiRoute owner Date: 2026-12-09 Conditions: none.
