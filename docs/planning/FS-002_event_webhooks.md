# FS-002: Event webhooks (settlement failure, budget exhaustion, cooldown entry)

- **Status:** Accepted (2026-12-04, owner). Implementation may start.
- **Date / owner:** 4 December 2026 / SabiRoute owner
- **Existing phases:** 07 (observability), 09 (authentication), 10 (budgets), 05–06 (fallback, health cooldown), 17 (security hardening), 18 (regression tests)
- **Base commit:** `9e09d8e` (`origin/main` head on 2026-12-04)
- **Scope source:** none in `SCOPE_v1.md`. This is a **new addition** in the Tier B band of `artifacts/omniroute-reverse-engineering-2026-12-04.md` §3; accepting it amends SCOPE_v1's additions table (see §Approval).
- **Effort:** estimate, not a measurement: about 4 ideal days.

## User and task

An operator running SabiRoute for a small team attaches a webhook endpoint to receive a signed HTTP notification when the gateway does something they will need to react to — a settled request failed, a key hit its budget, or a deployment entered cooldown — instead of polling the console.

## Problem and verified evidence

**[Verified by inspection, `9e09d8e`]**
- `REQUEST_LOG.record(...)` in `src/sabiroute/api/completions.py` is the existing per-request settlement record (status, failure category, tokens, cost). Tier A A2 (`/admin/requests`) reads it.
- `src/sabiroute/routing/health.py` already exposes `mark_failure(model_name, failure_class=None)` with `last_failure_class` persisted on each health snapshot. Cooldown is the consequence of that call; the entry point is therefore one function, not a scan.
- Budget admission and settlement run through `ApiKeyStore.reserve_budget` / `reconcile_budget` / `release_budget` (`src/sabiroute/security/keys.py`). Budget-exhaustion refusal is a distinct path there today, and it is not logged as an event.
- Admin auth: client admin endpoints are gated on a single `SABIROUTE_ADMIN_KEY` and client keys are refused. **`ApiKeyRecord` has no allowlist field** (`src/sabiroute/security/keys.py:20`); the per-key model allowlist remains the open decision from §6 of the reverse-engineering artifact.
- No outbound HTTP client is used on the request path today. Adding one is a **new failure mode** on the hot path and must not.

**[Inference]** SabiRoute is a gateway; every operational reaction an operator needs is already an observability fact (a settlement, a refusal, a cooldown). The cheapest useful thing to build is therefore *delivery* of those facts — not a second mechanism that discovers them.

## Goals and non-goals

**Goals**
1. Emit exactly three event types: `request.failed`, `budget.exhausted`, `deployment.cooldown`.
2. Deliver signed (`X-SabiRoute-Signature: sha256=<hex>` over the raw body) HTTP POSTs to operator-configured endpoints.
3. Deliver **off** the request path. A slow, broken or hostile endpoint must never slow or fail a model request.
4. Bound the work: bounded queue, bounded retries with backoff, bounded payload. Drop oldest on overflow and count the drop.
5. Surface delivery state (delivered / retrying / dead, plus last error class) on a read-only console view.

**Non-goals (first release)**
- A general event bus. This is three named events, not an extensible schema.
- Replaying history. A dead delivery is visible and not retried automatically.
- Anything on the request path. No synchronous delivery, no request-path HTTP client, no blocking retries.
- Admin-console writes. The console remains read-only (pinned by existing tests); endpoints are configured in `config.yaml` and validated at startup.
- OmniRoute's event *set* (completion errors, model fallbacks, usage limits) copied wholesale. Ours is three events because three is the set we can name and defend.

## Design

**Configuration** — `webhooks:` block in `config/config.yaml`, typed and validated at startup like every other section:

```yaml
webhooks:
  enabled: false            # default off; no outbound traffic until the owner turns it on
  endpoints:
    - name: ops-slack
      url: "https://..."    # https only; a plain-http URL is a startup error
      secret_env: SABIROUTE_WEBHOOK_SECRET_OPS   # name of the env var; never a literal secret
      events: [request.failed, budget.exhausted, deployment.cooldown]
  timeout_seconds: 5
  max_attempts: 4           # 1 initial + 3 retries, exponential backoff
  queue_capacity: 1000
```

- `secret_env` names an environment variable. A literal `secret:` key is a **startup error**, not a quiet warning — configuration cannot carry a credential (CLAUDE.md §9).
- `enabled: false` means the emitter is constructed but delivers nothing; tests can observe that it was never called.

**Sources** — one observation point per event, all existing:

| Event | Observation point | Fires when |
|---|---|---|
| `request.failed` | `REQUEST_LOG.record` | the settlement record has `status >= 500` or a named failure category other than `client` |
| `budget.exhausted` | `ApiKeyStore` budget refusal | a request is refused because a budget ceiling is reached (not because a rate limit was hit) |
| `deployment.cooldown` | `HealthRegistry.mark_failure` | a deployment transitions *into* cooldown (edge-triggered; not once per failed request) |

**Delivery** — one background worker, `anyio` task started in the app lifespan:
- Emit is `queue.put_nowait`; overflow drops the **oldest** undelivered event and increments `dropped`.
- Worker drains, POSTs with the signature header, and on non-2xx or timeout retries with backoff up to `max_attempts`, then marks the delivery `dead` with the error class.
- Signals are classified with the existing failure-class vocabulary (CLAUDE.md §7): `timeout`, `network`, `http_4xx`, `http_5xx`. "Unknown" is not a terminal class.

**Payload** — fixed, minimal, redaction-safe: `{event, at, request_id?, key_id?, deployment?, failure_class?, budget?}`. **No prompt text, no response text, no secrets.** A redaction test asserts the payload never contains a prompt fixture.

**Surface** — read-only console view "Webhooks": configured endpoints, last delivery outcome per event type, drop count, and a "send a test event" that is a **printed curl command**, not a live button — console stays read-only, same rule as Tier A A7.

## Tests

- Config: literal `secret:` is a startup error; `http://` URL is a startup error; `enabled: false` emits nothing.
- Signature: `sha256=<hex>` over the raw bytes, verified against a known vector; wrong signature is rejected by the test receiver.
- Each of the three events fires exactly once from its named observation point, with a stub endpoint.
- **Off the request path (the load-bearing test):** a receiver that sleeps past the timeout does not change request latency by more than the queue append; the request still settles 200. Mutational check: making emit synchronous must fail this test.
- Overflow: 1001 events → 1 dropped, count exposed; oldest dropped.
- Retry: 2×503 then 200 → delivered on attempt 3; 4×503 → `dead` with `http_5xx`.
- Redaction: payload for a request with a known prompt fixture never contains it.
- Console: read-only, freshness-declared, listed in the freshness census; a11y census extended for the new view.

## Acceptance

This document is accepted when the owner fills the Approval block below and changes the status line to `Accepted (YYYY-MM-DD, owner)`. Acceptance also amends `SCOPE_v1.md`'s additions table with row **A5 — event webhooks**. **No code ships until that line is changed**, including partial code and tests — tests that cannot be run against an unaccepted design are how design drift starts.

## Open questions for the owner

1. **Delivery off the request path is non-negotiable in this design.** Is there a reason to accept a slow (synchronous) first release instead? Default: no.
2. **Evidence for budget exhaustion.** Should `budget.exhausted` carry the exact ceiling and the observed amount, or only the key id and the budget period? Default: carry amounts — they are not secret, and a webhook that cannot say *how much* is not actionable.
3. **Is `enabled: false` default acceptable?** Default: yes, and the owner turns it on per deployment via config.
4. **Third-party URLs and SSRF.** First release allows any `https://` URL. Should we allow-list hosts by config? Default: no allow-list in v1; the webhook is operator-configured and is not a user-facing channel.

## Approval

- [x] Open questions 1–4 answered or defaults accepted (delivery never on the request path; budget event carries amounts; `enabled: false` default; no host allow-list in v1).
- [x] I accept that this document adds `A5` to `SCOPE_v1.md`'s additions table.
- [x] I accept the webhooks block as a new section of `config/config.yaml`, validated at startup like every other section.
- [x] I accept that the console stays read-only and the "send a test event" control is a printed command.

Approved by: SabiRoute owner  Date: 2026-12-04  Conditions: none

> **Recording note.** Entered by the agent on the owner's explicit instruction of 2026-12-04 ("Accept both"). The owner did not hand-type this block; the acceptance is the owner's.

## Implementation order (after acceptance)

1. Config block + validation + tests. 2. Signature helper + test receiver + tests. 3. Emitter and source calls + off-path test. 4. Console view + a11y/freshness tests. 5. Docs: `docs/observability.md` webhook section and a README phase-row note.
