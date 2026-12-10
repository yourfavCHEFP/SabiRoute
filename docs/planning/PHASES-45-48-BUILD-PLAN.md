# Phases 45-48: build plan

- **Status:** Accepted (2026-12-10, owner)
- **Date:** 2026-12-10
- **Scope:** phases 45 (L-6), 46 (L-7), 47 (L-8), 48 (L-9)
- **Specs:** ADR-004 (45), FS-014 (46), ADR-005 (47), ADR-006 (48)
- **Precedent:** FS-008 (seats), ADR-002 (harness plane), D-08 (read-only dashboard)

## Why this plan exists

The four specs for phases 45-48 were drafted on 2026-12-09 and are all still
`Proposed`. Each one is a decision document; none of them says what to build
first, what a slice is, or what "done" means. This plan supplies that, so the
four phases can be built in one pass without re-litigating the decisions.

It does not change any decision in the four specs. Where a spec leaves a build
detail open, this plan names the choice and marks it owner-overturnable.

## What already exists (all merged on `main`)

| Capability | Module | Phase |
|---|---|---|
| Seat records, keys, budgets, capability gate | `harness/seats.py` | 31 |
| Supervisor: state file, events, lock, restart, quarantine | `harness/supervisor.py` | 36 |
| Team spec parse and plan | `harness/team.py` | 37 |
| OpenRig preset export / rig import | `harness/openrig.py` | 38 |
| Seat telemetry, ledger, reconciliation | `harness/telemetry.py` | 31 |
| Seat CLI (`connect`, `ps`, `logs`, `up`, `down`, `undo`) | `seat_cli.py` | 36 |
| Web dashboard mount | `api/dashboard.py`, `web/dashboard/` | 15 |

Every dependency named in the four specs is merged. Nothing in 45-48 blocks
anything else in 45-48 except the two ordering constraints below.

## Ordering

```
47 (isolation)  ──►  46 (dashboard shows isolation)
48 (defer)      ──►  independent; docs + refusal only
45 (messaging)  ──►  independent of 46/47/48
```

Recommended build order: **47 → 48 → 46 → 45**. Smallest first, and 46 renders
the `isolation` field 47 introduces. 45 is the largest and is independent, so it
runs last with the most budget.

## Definition of done (applies to every phase)

A phase is complete only when all of the following hold:

1. The spec's acceptance table passes, each row backed by a named test.
2. The feature is off by default and, with the flag off, the request path and
   the CLI output are byte-identical to pre-feature behaviour.
3. `ruff` and `mypy` are clean on every touched file.
4. The full suite passes (excluding the pre-existing `test_fs001_otel_export.py`
   environment gap, which fails identically on `main`).
5. A phase report exists under `docs/planning/reports/PHASE4x-<date>.md` with
   the evidence, labelled as evidence.
6. No protected path is touched (`.env`, `uv.lock`, `.github/**`, `.mcp.json`,
   `.claude/**`, `.playwright-cli/**`, `brag-output/**`,
   `reports/provider_verification.json`).

## Phase 47 — sandboxed execution (declare-and-refuse)

**Spec:** ADR-005. **Estimate:** 4-6 days. **Slices:** 3.

| Slice | Build | Tests |
|---|---|---|
| 47.1 | `harness/isolation.py`: `IsolationLevel`, `IsolationEvidence`, `probe()`, `check()` | probe on bare host; probe inside container; `check` matrix |
| 47.2 | Manifest field `isolation` (required, default `none`), validation, supervisor launch gate | invalid value refused; `container` on bare host refused; `container` in container launches |
| 47.3 | `seat ps` and dashboard render declared + detected, with the "cooperative, not enforced" label | CLI row; dashboard row |

**Build detail (owner-overturnable):** the probe reads `/.dockerenv`,
`/proc/1/cgroup`, `/proc/cpuinfo` (`hypervisor` flag) and, when present,
`systemd-detect-virt`. It reports the evidence lines it found and never
summarises them into a verdict. `check()` refuses only when the declaration
exceeds the evidence; `none` and `process` always launch.

## Phase 48 — remote hosts (defer)

**Spec:** ADR-006. **Estimate:** 0.5-1 day. **Slices:** 1.

| Slice | Build | Tests |
|---|---|---|
| 48.1 | CLI refusal for `--host` on every seat verb; docs record the constraint, the precondition and the two-installations workaround | `--host` refused with `remote_seats_unsupported`; no `--host` flag exists on any verb |

**Build detail:** no transport, no agent, no coordinator. The phase's product is
a stated refusal and a written precondition. A flag that exists but is
unsupported is worse than no flag, so the refusal is at argument parse time.

## Phase 46 — seat dashboard

**Spec:** FS-014. **Estimate:** 5-7 days. **Slices:** 3.

| Slice | Build | Tests |
|---|---|---|
| 46.1 | Read-only router `api/seat_dashboard.py`: `GET /dashboard/seats`, `/seats/{name}`, `/seats/{name}/journal`, `/seats/{name}/budget`; reads supervisor state file, journal and ledger only | route table has no mutating route; POST → 405; missing/malformed state file |
| 46.2 | State vocabulary (`running`, `starting`, `stopped`, `failed`, `quarantined`, `unknown`), `Stale` and "as of" discipline, empty states | `unknown` never rendered as `stopped`; ledger unavailable → `unknown`, never `$0.00`; stale age shown |
| 46.3 | Frontend seat panel module in `web/dashboard/`; config `seat_dashboard: {enabled, refresh_s, journal_limit}` | flag off → phase 15 dashboard unchanged |

**Build detail:** the router never holds a socket to the supervisor process; a
hung supervisor must not hang the dashboard. Reads are files and the ledger
only. `enabled: false` removes the seat panels and nothing else.

## Phase 45 — seat messaging

**Spec:** ADR-004. **Estimate:** 6-9 days. **Slices:** 4.

| Slice | Build | Tests |
|---|---|---|
| 45.1 | `harness/messaging.py`: `MessageEnvelope`, `MessageReceipt`, `Transport` protocol, `FileTransport` (durable local inbox, at-most-once) | envelope round-trip; duplicate `correlation_id` delivered once; body size cap |
| 45.2 | Addressing (`seat id`, `role:<name>` broadcast resolved at send time) and attribution (charged to sender, never transferred) | unknown seat refused and named; broadcast resolves current seats; attribution per-seat |
| 45.3 | Journal linkage (`journal_ref` on the seat event) and the `OpenRigTransport` adapter, fail-closed when unavailable | `undo` explains the change via `journal_ref`; OpenRig absent → stated refusal, no silent drop |
| 45.4 | CLI `seat send <to> --body <file>` and `seat inbox <seat> [--limit]`; config `seat_messaging` | flag off → `seat_messaging_disabled`; forged `from_seat` ignored |

**Build detail (owner-overturnable):** ADR-004 chose OpenRig's transport. OpenRig
is not guaranteed to be installed, so the spec defines a `Transport` protocol
and ships `FileTransport` as the reference implementation — a durable local
mailbox, not a broker, daemon or port. `OpenRigTransport` is the adapter used
when `seat_messaging.transport: openrig`. A configured transport that is
unavailable fails closed with a stated reason.

## Gates

| Gate | Command | Applies |
|---|---|---|
| Unit | `pytest tests/test_fs0xx_*.py -q` | each slice |
| Lint | `ruff check <touched>` | each slice |
| Types | `mypy <touched>` | each slice |
| Full suite | `pytest -q --ignore=tests/test_fs001_otel_export.py` | each phase |
| Flag-off | the phase's own flag-off test | each phase |

## Risks

| Risk | Mitigation |
|---|---|
| 45 grows into a message bus | `FileTransport` is a mailbox; no ordering, retry or backpressure beyond at-most-once, stated in the envelope |
| 46 becomes a second control surface | No mutating route; the route table is asserted read-only in tests |
| 47's probe false-positives | The probe reports evidence, not a verdict; the evidence is always shown |
| 48 is read as "remote seats work" | The CLI refuses at parse time and the docs name the workaround |
| Four phases in one pass blur the evidence | One phase report per phase, each with its own gate output |

## Owner decisions needed

| # | Decision | Safe default |
|---|---|---|
| Q1 | Accept the four specs (ADR-004, FS-014, ADR-005, ADR-006) | Accept as written |
| Q2 | Build order 47 → 48 → 46 → 45 | As written |
| Q3 | 45 ships `FileTransport` as the reference transport | Yes |
| Q4 | 48 builds only the refusal and the docs | Yes |

## Approval

Accepted (2026-12-10, owner): "I ACCEPT , start building immediately, and send the result to factory for validation !" Build order 47 → 48 → 46 → 45.
