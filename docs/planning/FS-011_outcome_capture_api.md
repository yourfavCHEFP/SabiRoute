# FS-011: Outcome capture API

- **Status:** Accepted (2026-12-09, owner)
- **Date:** 2026-12-09
- **Phase:** 42 (L-3, feature 7)
- **Depends on:** phase 35 (B-3 cross-client memory MVP), phase 23 (A-1 route-decision
  record), phase 24 (A-2 cost provenance), phase 18 (telemetry)
- **Precedent:** FS-002 (route-decision record), FS-003 (cost provenance)

## Why this exists

Phase 23 records **why** a route was chosen. Phase 24 records **what it cost**. Neither
records **what happened next**: whether the answer was used, whether the caller
retried, whether the tool call worked, whether the user threw it away.

Without that, every routing improvement is guesswork. The scoring model can see that
a provider was fast and cheap; it cannot see that its answers were discarded. This
spec adds the missing half of the loop — and it is deliberately the *smallest*
possible version of it, because outcome data is the most privacy-sensitive thing
SabiRoute would ever store.

## Goals

1. A single append-only endpoint that records the outcome of a logical request,
   keyed to the decision record that produced it.
2. `unknown` as a first-class outcome, never inferred, never defaulted to success.
3. Metadata only — no prompt text, no completion text, no tool arguments.

## Non-goals

- Training. Phase 13 training remains blocked; this spec stores outcomes, it does not
  consume them for model training.
- User-facing analytics or scoring changes. The data is captured and readable; no
  routing behaviour changes in this phase.
- Feedback UI. A client may send a signal; SabiRoute does not build the widget.
- Content capture of any kind. If a future phase wants content, it needs its own
  spec and its own threat review.

## 1. The record

One outcome per `(logical_request_id, source)`. `logical_request_id` is the
identifier phase 23 already mints for the decision record.

```json
{
  "format": 1,
  "logical_request_id": "lr_01J...",
  "source": "gateway",
  "outcome": "success",
  "error_class": null,
  "latency_ms": 1840,
  "attempts": 2,
  "tokens": {"prompt": 1204, "completion": 380},
  "cost_usd": 0.0042,
  "cost_basis": "provider",
  "fallback_used": false,
  "user_signal": null,
  "recorded_at": "2026-12-09T10:00:00Z",
  "supersedes": null
}
```

### 1.1 `outcome` is a closed set

| Value | Meaning |
|---|---|
| `success` | The caller received a response and did not report a problem |
| `failure` | The request ended in an error |
| `partial` | A response was returned but the caller reported it incomplete or wrong |
| `abandoned` | The caller disconnected or cancelled before completion |
| `unknown` | No outcome was reported |

`unknown` is the default for a request with no outcome record. It is **never**
rendered as `success`, never counted as a success in any aggregate, and never
excluded from a denominator. This is the same rule D-08 applies to the dashboard's
`unknown` state.

### 1.2 `error_class` is a closed set

`provider_error`, `timeout`, `rate_limited`, `auth`, `invalid_request`,
`capability_mismatch`, `budget_exceeded`, `cancelled`, `internal`. A free-text error
message is never stored — it can contain prompt fragments.

## 2. API

### 2.1 Write

```
POST /v1/outcomes
Content-Type: application/json
```

- Requires the same auth as any other `/v1` write.
- Returns `201` with the stored record, or `200` if an identical record already
  exists (idempotent on the full body digest).
- A second record for the same `(logical_request_id, source)` with a different body
  is accepted as a **correction**: it is stored with `supersedes` set to the prior
  record's id. Nothing is overwritten; the history is append-only.
- `404` if `logical_request_id` has no decision record — an outcome with no decision
  is not an outcome, it is an orphan, and accepting it would let a client invent
  request ids.

### 2.2 Read

```
GET /v1/outcomes/{logical_request_id}          → all records, newest first
GET /v1/outcomes?since=…&until=…&outcome=…     → bounded query, paginated
```

Reads return the same shape as writes. Aggregates are computed at read time, never
stored, so a correction is reflected immediately and no stale rollup can drift.

### 2.3 What is refused

| Request | Response |
|---|---|
| Body contains `prompt`, `messages`, `completion`, `content`, `tool_args` | `400 content_not_permitted` — the field is named in the error |
| `logical_request_id` unknown | `404 unknown_request` |
| `outcome` outside the closed set | `400 invalid_outcome` |
| `error_class` outside the closed set | `400 invalid_error_class` |
| Record older than the retention window | `410 expired` |

The content refusal is a **hard** refusal, not a strip-and-accept. A client that
sends content is told it did something wrong, because silently dropping it teaches
the client that sending content is fine.

## 3. Retention

- Default retention: 90 days, configurable down to 7, never up beyond 365.
- Retention is enforced by the same lifecycle machinery phase 34 built for memory
  (`memory/lifecycle.py`), not by a second scheduler.
- Expiry deletes the outcome record and leaves the decision record intact. A decision
  with no outcome reads as `unknown`, which is true.

## 4. Privacy

- No content, ever (§2.3).
- `user_signal` is a closed enum: `accepted`, `rejected`, `edited`, `null`. No free
  text, no rating scale that could be re-identified.
- The record carries no client identifier beyond `source` (`gateway`, `seat:<id>`,
  `harness:<id>`). Per-seat attribution already exists in the seat ledger; this
  record does not duplicate it.
- Export (`sabiroute outcomes export`) emits the same metadata-only shape.

## 5. Failure behaviour

| Failure | Outcome |
|---|---|
| Store unavailable on write | `503`, the caller retries; no partial record is written |
| Store unavailable on read | `503`, never an empty list — an empty list would read as "no outcomes" |
| Duplicate identical write | `200`, no second row |
| Correction write | `201`, `supersedes` set, prior row retained |
| Retention job fails | Logged, retried next cycle; records are never deleted early |

## 6. Configuration

```yaml
outcomes:
  enabled: false          # default off
  retention_days: 90
  max_records_per_request: 8   # corrections beyond this are refused
```

With `enabled: false` the endpoints return `404` and nothing is stored. The decision
record is unaffected.

## 7. Rollback and flag-off behaviour

Flag off returns the endpoints to `404` and stops all writes. Existing records remain
readable through the export path only, so a rollback does not destroy data. Removing
the feature removes one module, one table and one config block.

## 8. Acceptance tests

| # | Test | Expected |
|---|---|---|
| 1 | Write a valid outcome | `201`, record readable |
| 2 | Identical write twice | `200` second time, one row |
| 3 | Correction write | `201`, `supersedes` set, both rows present |
| 4 | Body with `prompt` field | `400 content_not_permitted`, field named |
| 5 | Unknown `logical_request_id` | `404 unknown_request` |
| 6 | Invalid `outcome` value | `400 invalid_outcome` |
| 7 | Request with no outcome record | Reads as `unknown`, never `success` |
| 8 | Aggregate over mixed outcomes | `unknown` counted separately, never in the success numerator |
| 9 | Retention expiry | Outcome deleted, decision record intact, reads `unknown` |
| 10 | Store down on read | `503`, never an empty list |
| 11 | Flag off | `404`, nothing stored |
| 12 | Export | metadata-only shape, no content fields |
| 13 | Full suite | No regression |

## 9. Build slice

One slice, phase 42. Estimated 7 days (phase map): schema and store (2), write and
read endpoints with refusals (2), retention wiring to phase 34 lifecycle (1),
aggregates and export (1), tests (1).

## 10. Decisions taken in this spec (owner-overturnable)

- **D-1:** `unknown` is the default and is never counted as success.
- **D-2:** Content fields are refused, not stripped.
- **D-3:** Records are append-only; corrections supersede, never overwrite.
- **D-4:** An outcome requires an existing decision record.
- **D-5:** Retention reuses phase 34's lifecycle machinery; no second scheduler.
- **D-6:** Aggregates are computed at read time, never stored.

## Approval

Accepted by the SabiRoute owner on 2026-12-09. The verbatim acceptance is recorded
in `docs/planning/APPROVALS.md` under "FS-011 (outcome capture API)".

Approved by: SabiRoute owner Date: 2026-12-09 Conditions: none.
