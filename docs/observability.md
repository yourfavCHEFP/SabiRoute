# Observability (Phase 07)

SabiRoute records four runtime signals for every routed request and exposes
them through the admin API. This document describes what is recorded, where,
what is readable, and — importantly — what the trackers do **not** do.

Evidence basis: live-provider telemetry was exercised on 2026-11-23 with three
real completions through a real LiteLLM proxy to three real providers
(`sabiroute-groq`, `sabiroute-cloudflare`, `sabiroute-openrouter`). See
`artifacts/sprint-4/PHASE07-LIVE-TELEMETRY-2026-11-23.md` for the captured
values. The success path is **VERIFIED BY RUNTIME**; live *failure*
categorisation is unit-tested but was not triggered by that run (all three
calls returned HTTP 200).

## The four trackers

All four are plain in-memory objects, constructed once and held on
`GatewayState` (`src/sabiroute/gateway.py`). Every component that must observe
traffic reads the same instance.

| Tracker | Module | Keyed by | Records |
|---|---|---|---|
| `Metrics` | `monitoring/metrics.py` | deployment | `requests_total`, `requests_successful`, `requests_failed`, `requests_rate_limited`, `requests_by_model` |
| `LatencyTracker` | `monitoring/latency.py` | deployment | per-attempt `samples`, `average_ms`, `last_ms` (plus a timestamped observation series used by measured scoring) |
| `ErrorTracker` | `monitoring/errors.py` | category | `ErrorRecord(category, model, message, timestamp)`; `counts()` aggregates by category |
| `UsageTracker` | `monitoring/usage.py` | deployment | `UsageRecord(model, prompt_tokens, completion_tokens, total_tokens)`; `totals()` sums `total_tokens` per model |

Keys are **deployment aliases** (e.g. `sabiroute-groq`), not upstream model
ids — the same identifier SabiRoute routes on and returns in the
`X-SabiRoute-Deployment` response header.

## Where recording happens

All writes are in `src/sabiroute/api/completions.py`:

- `metrics.record_request(deployment)` — once per attempt, at attempt start.
- On provider success: `metrics.record_success()`, `latency.record(...)`,
  `health.mark_success(...)`, and `usage.record(...)` populated from the
  response's `usage` object (`_record_usage`).
- On a `LiteLLMClientError`: `metrics.record_failure()`,
  `health.mark_failure(...)`, `errors.record(category, deployment, message)`,
  `latency.record(...)`. The category comes from `_error_category`:
  `auth` (401/403), `rate_limit` (429), `server` (5xx), `client` (other 4xx),
  `timeout`, or `transport`.
- `metrics.record_rate_limited()` — an authenticated request rejected by the
  rate limiter before provider routing.
- Streaming has the same success/failure recording, plus `stream_interrupted`
  and `deadline_exceeded` categories.

A request that fails **before** the attempt loop (e.g. rejected by the
body/credential guard, or a store failure) is accounted for in the durable
usage event but does not increment `requests_total`; this is deliberate —
`requests_total` counts provider attempts.

## Admin endpoints

The telemetry endpoints live under the `/admin` router and require the
environment-provisioned admin secret `SABIROUTE_ADMIN_KEY` as a bearer token
(`security/auth.py::require_admin_key`). They are **not** the same as the
public unauthenticated `/health`.

| Method & path | Returns |
|---|---|
| `GET /admin/metrics` | `Metrics.snapshot()` |
| `GET /admin/latency` | `LatencyTracker.snapshot()` |
| `GET /admin/errors` | `ErrorTracker.counts()` — category → count |
| `GET /admin/usage` | `UsageTracker.totals()` — deployment → total tokens |
| `GET /admin/health` | `HealthRegistry.snapshot()` — passive health/cooldown state |

Public, unauthenticated liveness/readiness is separate: `GET /health`,
`GET /health/live`, `GET /health/ready`.

Admin authentication fails closed with a typed `503`
(`authentication_unavailable`) when `SABIROUTE_ADMIN_KEY` is unset, and refuses
a secret that starts with `sr_live_` or equals `LITELLM_MASTER_KEY`, so a
client credential can never be used as the admin credential.

## What this telemetry is not

- **In-memory, per process.** Restarting SabiRoute resets every counter and
  sample. There is no persistence or export yet; these snapshot endpoints are
  the only read surface. Durable per-request accounting is a *separate* system
  (the usage-event store) and is not the same data.
- **Counts only on `/admin/errors`.** `ErrorRecord.message` is stored (and
  redacted with `redact_secrets`) but not exposed by the endpoint today; it is
  a latent channel, noted in the code at the recording site.
- **Passive health.** `HealthRegistry` reflects observed success/failure and a
  cooldown; there is no active provider health checker wired (Phase 06 gap).
- **No content-quality signal.** A `200` whose `content` is empty because a
  reasoning model spent the whole `max_tokens` budget on reasoning
  (`finish_reason == "length"`) is recorded as a *successful execution* — it
  is, for telemetry purposes. Content quality/truncation is not a Phase 07
  concern and is not counted as an error.

## Reproducing the live evidence

`scripts/phase07_live_telemetry.py` starts a LiteLLM proxy from the
repository's own `config/config.yaml` routes, builds real gateway state, makes
one real request per alias (capped at three), then reads the admin endpoints
back and asserts the invariants. It prints JSON plus a human-readable table and
never prints a credential value.

```bash
PYTHONPATH="$PWD/src" \
SABIROUTE_ENV_FILE=/path/to/.env \
/path/to/.venv/bin/python scripts/phase07_live_telemetry.py
```

`--self-check` re-evaluates the captured 2026-11-23 run through the same
assertion logic with **zero network calls**, so the evaluator can be
regression-tested without spend.

Exit codes: `0` pass, `1` invariant failure or no usable completion, `3`
environment problem (missing credential, proxy would not start).

## Event webhooks (FS-002)

Three events are delivered to operator-configured HTTPS receivers:

| Event | Fires when |
|---|---|
| `request.failed` | a request settles with status ≥ 500 (a 4xx is a client error, not an operator event) |
| `budget.exhausted` | a request is refused because a key's daily or monthly budget ceiling is reached — not a rate limit |
| `deployment.cooldown` | a deployment *enters* cooldown (once per entry, not once per failed request) |

Configuration lives in `config/config.yaml` and is validated at startup. A
receiver whose secret variable is unset, whose URL is not `https://`, or
which subscribes to an unknown event name is a startup error, not a
runtime surprise:

```yaml
webhooks:
  enabled: false            # default: nothing is queued and nothing is sent
  endpoints:
    - name: ops
      url: "https://hooks.example.com/sabiroute"
      secret_env: SABIROUTE_WEBHOOK_SECRET_OPS
      events: [request.failed, budget.exhausted, deployment.cooldown]
  timeout_seconds: 5
  max_attempts: 4
  queue_capacity: 1000
```

Delivery runs on a background worker, never on the request path: `emit`
appends to a bounded in-memory deque, and overflow drops the **oldest**
undelivered event and increments `dropped` rather than silently shrinking.
`GET /admin/webhooks` reports the queue depth, the dropped count, and the
last outcome per (endpoint, event) — `delivered`, `retrying`, or `dead`
with a named error class (`timeout`, `network`, `http_4xx`, `http_5xx`).

Each POST carries `X-SabiRoute-Event` and `X-SabiRoute-Signature:
sha256=<hex>`, an HMAC-SHA256 over the exact bytes sent. A receiver
verifies it the same way it verifies a GitHub webhook. Payloads carry
event metadata only — never prompt text, response text, or secrets.

**Delivery state is process-local.** A restart forgets the queue and the
counters; a `dead` delivery is visible in the console but is not retried
automatically. That is deliberate: replay is a separate design.

## OpenTelemetry export (FS-001 M5b)

Off by default. When enabled, each finished request emits **one span**,
`sabiroute.request`, from the same terminal point as `REQUEST_LOG` and the
Recent Requests ring. Export requires the optional extra:

```bash
uv sync --extra otel
```

Turn it on with either source; `SABIROUTE_OTEL_ENABLED` set to `0`, `false`,
`no` or `off` is a kill switch that overrides the config file:

```yaml
otel:
  enabled: true
```

The collector endpoint is the OTel SDK's own standard variable
(`OTEL_EXPORTER_OTLP_ENDPOINT` or `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`);
SabiRoute adds no endpoint setting of its own.

**Attributes — ids and counts only, never content:**

| Attribute | Meaning |
|---|---|
| `sabiroute.request_id` | Same value as the `X-SabiRoute-Request-ID` header |
| `sabiroute.protocol` | The inbound protocol (`chat_completions` today) |
| `sabiroute.requested_model` | The model the client named, if the route recorded one |
| `sabiroute.deployment` | The deployment that served the request |
| `sabiroute.routing_policy` | The policy that selected it, read from the attempt events |
| `sabiroute.attempts` | How many attempts the request made |
| `sabiroute.status` | The client-facing status code |
| `sabiroute.failure_category` | The classifier's own word, when the request failed |
| `sabiroute.latency_ms` | End-to-end latency |
| `sabiroute.prompt_tokens` / `completion_tokens` / `total_tokens` | Token counts |
| `sabiroute.actual_cost_usd` | Settled cost, when known |
| `sabiroute.failed` | `true` only on a 5xx |

No prompt, completion, memory text, key, or caller address appears in any
attribute. A test asserts that every request string is absent from the span.

**Failure policy.** A failed export logs once and turns export off for the
process; the request still returns its own status. Export requested but the
extra not installed logs a warning and stays disabled — the gateway still
serves.
