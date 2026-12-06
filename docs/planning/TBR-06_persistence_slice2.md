# TBR-06: Persistence for batch and insights (slice 2) — **Proposed**

- **Status:** **Accepted (2026-12-06, owner).** Signed in `docs/planning/TBR-SLICE2-SIGNATURE.md`; implementation authorised.
- **Depends on:** TBR-04's in-memory queue, TBR-02's read-only insights.
- **Signer:** owner. See `docs/planning/TBR-SLICE2-SIGNATURE.md`.

## Problem

The batch state machine and insights snapshots vanish on restart. A durable
store is needed before any worker or multi-process deployment can be built, but
the storage choice determines the tenant boundary and the deletion contract.

## Design

1. One new adapter, `src/sabiroute/jobs/store.py`, with `load`, `save`, `list`
   and `delete`, keyed by `(tenant_id, job_id)`.
2. `JobQueue` accepts an optional store; without one it stays in memory.
3. Only opaque job ids, specs, states and timestamps are stored. No credential
   value, prompt text or tool argument reaches the store.
4. Deletion is explicit and admin-authenticated; there is no TTL sweep.
5. Startup refuses to run if a stored job references an unknown tenant.

## Non-goals

No worker, HTTP job routes, file uploads, Redis cluster, new dependency,
prompt/memory storage, or change to the API request path.

## Owner decisions (checked by owner 2026-12-06)

- [x] **D-06-A:** store backend = PostgreSQL (`SABIROUTE_TEST_PG_URL` pattern) or Redis. Recommended: **PostgreSQL** for durable job state.
- [x] **D-06-B:** tenant key source = existing admin key's `tenant_id`. Recommended: **yes**.
- [x] **D-06-C:** retention = manual admin delete only. Recommended: **yes**.
- [x] **D-06-D:** unknown tenant at startup = fail closed. Recommended: **yes**.

## Acceptance tests

- Round trip survives a new `JobQueue` instance; FIFO and terminal rules hold.
- Unknown tenant fails closed; no secret-shaped value is persisted.
- Without a store, today's in-memory behavior is byte-identical.
- Full suite, ruff and mypy clean; PG/Redis gate skipped when URL unset.

## Approval

Accepted 2026-12-06 by the owner; see `docs/planning/TBR-SLICE2-SIGNATURE.md`. The recommended defaults were checked.
