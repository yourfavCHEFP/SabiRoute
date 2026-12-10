# ADR-004: Seat messaging and queues — build or integrate OpenRig

- **Status:** Accepted (2026-12-10, owner)
- **Date:** 2026-12-09
- **Phase:** 45 (L-6)
- **Depends on:** phase 37 (R-4 team spec, merged), phase 38 (R-5 OpenRig interop,
  merged)
- **Precedent:** ADR-002 (harness plane architecture), FS-008 §12 (OpenRig interop)

## Context and evidence

FS-008 shipped seats that run, journal and undo, and a team spec that names roles.
What it did not ship is a way for one seat to hand work to another. Today a team is
a set of processes that share a directory; coordination happens through the human.

Phase 38 already built OpenRig interop: `harness/openrig.py` exports community-harness
presets and imports a subset of rig specs. OpenRig is a running system with its own
message transport. The question this ADR answers is whether SabiRoute builds a second
one.

Evidence available today:

| Fact | Source |
|---|---|
| OpenRig interop exists and is merged | `harness/openrig.py`, phase 38 |
| Seats have stable identity, budgets and a journal | FS-008 §2, §8 |
| No message transport exists in SabiRoute | `harness/` module listing |
| The team spec has no messaging block | FS-008 §9, `sabicrew.yaml` format 1 |
| L-6 was never estimated | `HARNESS_PLANE_SCOPE.md` |

## Options

### Option A — Build a SabiRoute message bus

A new module: per-seat inboxes, a durable queue, delivery semantics, retry, and a
`seat send` verb.

- **For:** full control; one identity model; one journal; no external dependency.
- **Against:** a message bus is a product. Delivery semantics, ordering, backpressure
  and failure handling are exactly the surface that takes years to get right. It
  duplicates a solved problem, and it would be the largest single module in the
  harness plane.

### Option B — Integrate OpenRig's transport, build only the envelope

SabiRoute keeps seat identity, budget attribution and journal linkage; OpenRig moves
the bytes.

- **For:** reuses a transport that already exists and is already integrated; keeps
  SabiRoute's differentiators (identity, budget, journal) in SabiRoute; small surface.
- **Against:** a dependency on OpenRig's delivery semantics, which SabiRoute does not
  control; a version-skew risk; the envelope must be designed so a future transport
  swap is possible.

### Option C — Do nothing; coordinate through the filesystem

Seats already share a project directory and a journal.

- **For:** zero new surface.
- **Against:** no delivery guarantee, no addressing, no backpressure. Fine for two
  seats, unusable for a team.

## Decision

**Option B — integrate OpenRig's transport, build only the envelope.** Adopted at the
safe default; the owner may overturn.

Rationale: the harness plane's value is identity, budget and audit, not transport.
Building a bus would spend the phase's entire budget on the part that is least
differentiated and hardest to get right, and it would create a second delivery
semantics that the journal would then have to reconcile with.

### What SabiRoute builds

1. **Envelope** — a versioned message shape carrying `from_seat`, `to_seat`,
   `team_id`, `budget_attribution`, `journal_ref`, `correlation_id`, `body`.
2. **Addressing** — seat ids from the team spec; a broadcast to a role, resolved to
   seats at send time.
3. **Attribution** — every message is charged to the sending seat's budget, and the
   receiving seat's work is charged to the receiving seat. A message never moves
   budget between seats.
4. **Journal linkage** — a message that causes a change is journaled with
   `journal_ref` pointing at the message, so `undo` can explain why a change happened.
5. **One verb** — `sabiroute seat send <to> --body <file>` and
   `sabiroute seat inbox <seat>`.

### What SabiRoute does not build

- Delivery guarantees beyond what OpenRig provides. The envelope states
  `delivery: at_most_once | at_least_once` as reported by the transport, and never
  claims more.
- A broker, a daemon, or a second port.
- Cross-machine messaging. That is L-9 (ADR-006) and is out of scope here.

## Threat model

| Threat | Mitigation |
|---|---|
| A seat impersonates another | `from_seat` is set by the supervisor from the process identity, never from the message body |
| A message smuggles a tool call past the firewall | Message bodies are not executed; a seat that acts on a message goes through the same tool path as any other action |
| Budget laundering between seats | Attribution is per-seat and never transferred (§Decision 3) |
| Replay of an old message | `correlation_id` is unique; a duplicate is delivered once and logged |
| Message content leaks into the journal | The journal records `journal_ref` and metadata, never the body |

## Data model (proposed names)

```
harness/messaging.py
  MessageEnvelope(format, from_seat, to_seat, team_id, budget_attribution,
                  journal_ref, correlation_id, delivery, body)
  send(envelope) -> MessageReceipt
  inbox(seat_id, limit) -> list[MessageEnvelope]
```

## Acceptance tests

| # | Test | Expected |
|---|---|---|
| 1 | Send to a seat | Delivered, receipt returned |
| 2 | Send to an unknown seat | Refused, seat named |
| 3 | Broadcast to a role | Resolved to current seats at send time |
| 4 | `from_seat` forged in the body | Ignored; supervisor identity wins |
| 5 | Budget attribution | Charged to sender, never to receiver |
| 6 | Journal linkage | `undo` explains the change via `journal_ref` |
| 7 | Duplicate `correlation_id` | Delivered once, duplicate logged |
| 8 | OpenRig unavailable | Send fails closed with a stated reason; no silent drop |
| 9 | Harness plane off | `harness_plane_disabled` |
| 10 | Full suite | No regression |

## Effort

Not estimated in the phase map. This ADR's estimate: **6-9 days** — envelope and
addressing (2), attribution and journal linkage (2), verbs (1), tests (2), plus
OpenRig transport integration risk.

## Open questions (owner, safe default)

| # | Question | Safe default |
|---|---|---|
| Q1 | Integrate OpenRig or build? | Integrate (Option B) |
| Q2 | Is at-most-once acceptable for the first version? | Yes, stated in the envelope, never claimed as more |
| Q3 | Should a message be able to carry a tool call? | No — bodies are data, never executed |
| Q4 | Cross-machine messaging in this phase? | No — that is ADR-006 |

## Build slice

Four slices, phase 45. Estimated 6-9 days (this ADR's estimate; the phase map
carries `n/e`). See `docs/planning/PHASES-45-48-BUILD-PLAN.md` for the order.

| Slice | Build | Tests |
|---|---|---|
| 45.1 | `harness/messaging.py`: `MessageEnvelope`, `MessageReceipt`, `Transport` protocol, `FileTransport` | envelope round-trip; duplicate `correlation_id` delivered once; body size cap |
| 45.2 | Addressing (`seat id`, `role:<name>` broadcast resolved at send time) and attribution | unknown seat refused and named; broadcast resolves current seats; attribution per-seat |
| 45.3 | Journal linkage (`journal_ref` on the seat event) and `OpenRigTransport`, fail-closed | `undo` explains the change via `journal_ref`; OpenRig absent → stated refusal, no silent drop |
| 45.4 | CLI `seat send <to> --body <file>` and `seat inbox <seat> [--limit]`; config `seat_messaging` | flag off → `seat_messaging_disabled`; forged `from_seat` ignored |

**Transport note (owner-overturnable):** OpenRig is not guaranteed to be
installed. The spec therefore defines a `Transport` protocol and ships
`FileTransport` as the reference implementation — a durable local mailbox, not a
broker, daemon or port. `OpenRigTransport` is the adapter used when
`seat_messaging.transport: openrig`. A configured transport that is unavailable
fails closed with a stated reason.

## Approval

Accepted (2026-12-10, owner). See APPROVALS.md.

## Amendment (2026-12-10, Factory review-r2 REVISE fixes)

- **Attribution (F45-2):** the supervisor stamps `SABIROUTE_SEAT_NAME`/`SABIROUTE_SEAT_ID` into the seat process environment at launch. `seat send` refuses `sender_impersonation` when a stamped caller claims another seat. An unstamped operator CLI invocation is caller-asserted and local-only; `from_seat` in an envelope body is never trusted.
- **Journal linkage (F45-3):** sender journal records `message_sent`; each receiver journal records `message_received` with `journal_ref` = `correlation_id`.
- **Transports (F45-4/F45-5):** only `FileTransport` is implemented. Its stated delivery is `durable-log` (append-only, re-readable; `seat inbox --consume` advances a per-seat cursor). `transport: openrig` is retained in config only and always refuses `openrig_unavailable` — no broker wire is claimed.
- **Body (F45-6):** `seat send` accepts `--body <text>` or `--body-file <path>`.

## Amendment 2 (2026-12-10, r2 spot-check 05-review-r2.md)

L1 residual accepted-by-design: sender attribution (`SABIROUTE_SEAT_NAME` stamp + `sender_impersonation` guard) applies to supervisor-up seats only. `seat connect` seats are `SeatRecord`s with no supervisor row, so they cannot be senders/recipients via `seat send`/`inbox` until/unless connect registers supervisor rows — a separate decision, not a one-line stamp. The PR #107 stamp was wrong (non-existent `SeatRecord.name`; crashed `seat connect --exec`, F107-1); PR #109 corrected it to `context.name` (`SeatContext.name`), retained here.
