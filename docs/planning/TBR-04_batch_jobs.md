# TBR-04: Batch / file jobs (bounded first slice)

- **Status:** **Accepted (2026-12-06, owner).**
- **Tier:** B — ledger row 4; supersedes D4's non-goal at spec level.
- **Depends on:** no async worker exists; this slice deliberately uses none.
- **Owner instruction:** "okay, let's accept the specs then, bring it on !"

## Problem

There is no batch submission primitive. Building a durable worker and HTTP API
first would add an execution plane to a gateway whose single egress path is a
core invariant. The safe first slice is the job state machine itself, provable
without threads, persistence or provider calls.

## Goals / non-goals

Goals:
1. An in-memory, bounded job queue with explicit states
   (`pending`, `running`, `succeeded`, `failed`, `cancelled`).
2. Deterministic ids, FIFO order, fixed capacity, and refusal when full.
3. No automatic retry and no implicit state transition.
4. No file I/O, no network, no request-path wiring.

Non-goals: file uploads, a worker process, PostgreSQL/Redis persistence, HTTP
routes, cancellation of a running job, and any LiteLLM call.

## Slice 1 (this build)

`src/sabiroute/jobs/batch.py` plus tests. A later accepted slice must define
durability, auth and worker isolation before any HTTP surface exists.

## Acceptance

- Capacity is enforced; full queue refuses with a stable reason.
- FIFO order and id sequence are deterministic across runs.
- Terminal states are terminal; a failed job is never silently retried.
- No file or socket is touched; full suite and mypy stay green.

## Approval

Accepted by the owner 2026-12-06: "okay, let's accept the specs then, bring it on !".
Open questions: none — the defaults above are accepted.
