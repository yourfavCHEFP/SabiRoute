# TBR-09: Batch worker (slice 2) — **Proposed**

- **Status:** **Proposed (2026-12-06). Not Accepted. No code may start.**
- **Depends on:** TBR-06 (persistence), TBR-04's state machine.
- **Reverses:** D4's "batch/file jobs are a non-goal" only if the owner checks D-09-A.
- **Signer:** owner. See `docs/planning/TBR-SLICE2-SIGNATURE.md`.

## Problem

A batch queue with no worker cannot execute anything. A worker adds a second
execution path, so it must reuse the gateway's one egress path and cannot
introduce its own auth, retry or budget bypass.

## Design

1. One in-process worker loop, started only by explicit config; default off.
2. It claims `pending` jobs FIFO, marks them `running`, and calls the same
   internal request pipeline used by `/v1` — never LiteLLM directly.
3. Each job carries its project key id; budgets, rate limits and tenant
   isolation are enforced exactly as for a normal request.
4. No automatic retry: `failed` is terminal. No file payloads in slice 2.
5. Cancellation applies only to `pending` jobs; running jobs are never killed.
6. A bounded poll interval and concurrency limit prevent a busy loop.

## Non-goals

No HTTP submit/list routes, no file upload, no multi-process leader election,
no retry, no new credential store, no provider-specific code.

## Owner decisions (unchecked = not accepted)

- [ ] **D-09-A:** reverse D4 and build a worker. Recommended: **yes, after TBR-06 lands**.
- [ ] **D-09-B:** worker default = off. Recommended: **yes**.
- [ ] **D-09-C:** max concurrency = 2; poll interval = 1s. Recommended: **yes**.
- [ ] **D-09-D:** failed remains terminal (no automatic retry). Recommended: **yes**.

## Acceptance tests

- With worker off, no extra task runs; with it on, FIFO execution is observed.
- Budget rejection marks the job failed with the ordinary failure category.
- No job reaches LiteLLM except through the internal request pipeline.
- Full suite, ruff and mypy clean; live long-running jobs remain UNVERIFIED.

## Approval

Not accepted. Owner signs in `docs/planning/TBR-SLICE2-SIGNATURE.md`.
