# FS-010: Local-model fallback

- **Status:** Accepted (2026-12-09, owner)
- **Date:** 2026-12-09
- **Phase:** 41 (L-2, feature 12 part a)
- **Depends on:** phase 25 (A-3 failure drills and circuit-breaker state), phase 17
  (security and redaction), phase 18 (telemetry)
- **Precedent:** FS-004 (failure drills), FS-002 (capability evidence)

## Why this exists

Today, when every cloud provider in a route is unavailable, the request fails. The
circuit breaker from phase 25 knows the route is dead; it has no alternative to offer.
A local model — Ollama, llama.cpp, LM Studio, vLLM on the same machine — is often
already running and is the difference between "the agent stops" and "the agent
continues at lower quality".

The risk this spec is written against is not the fallback itself. It is a **silent**
fallback: a request that quietly lands on a 3B model, returns a plausible answer, and
nobody — not the caller, not the ledger, not the dashboard — can tell it happened.
Every rule below exists to make that impossible.

## Goals

1. When the normal route is exhausted, optionally serve the request from a declared
   local provider instead of failing.
2. Make the fallback **visible in the response**, in the ledger, and in telemetry.
3. Refuse the fallback when the local model cannot honour the request's declared
   requirements, rather than degrading silently.

## Non-goals

- Downloading, installing or managing local models. SabiRoute connects to a local
  endpoint that already exists; it never pulls weights.
- Local models as a *primary* route. This is a fallback, consulted only after the
  normal chain is exhausted. A user who wants local-first configures a normal route
  pointing at the local provider.
- Quality parity. A local fallback is a degraded answer and is labelled as one.
- The durable queue (phase 44). This spec ends at "the local call failed too"; what
  happens to the request after that is FS-013.

## 1. Where the fallback sits in the request path

```
request
  → route selection (unchanged)
  → attempt providers in order (unchanged)
  → all attempts failed
      → local_fallback.enabled?  ── no ──→ return the original error (unchanged)
                │ yes
                ▼
      → capability gate (§3)  ── cannot honour ──→ return the original error
                │ can honour
                ▼
      → attempt the local provider
          → success → return, marked as fallback (§4)
          → failure → return the ORIGINAL cloud error, not the local one (§6)
```

The fallback is consulted **only** on total exhaustion. It is never tried
speculatively, never in parallel with cloud attempts, and never as a retry of a
single failed provider while others remain.

## 2. Configuration

```yaml
local_fallback:
  enabled: false                 # default off; nothing changes until opted in
  providers: []                  # ordered list of provider ids, e.g. [ollama-local]
  timeout_s: 60                  # per-attempt ceiling for the local call
  max_prompt_tokens: 8192        # refuse rather than truncate (§3.3)
  on_capability_mismatch: refuse # refuse | allow-degraded (see §3.4)
```

`enabled: false` is the default and the flag-off behaviour is byte-identical to
today. Validation refuses `enabled: true` with an empty `providers` list, and refuses
a provider id that is not a registered local provider (§5).

## 3. Capability gate

A local model is not a drop-in for a cloud model. Before the fallback is attempted,
the request's declared requirements are checked against the local provider's declared
capabilities.

### 3.1 Requirements read from the request

| Requirement | Source | Blocks fallback when |
|---|---|---|
| Tool use | request carries `tools` | local provider does not declare `tools` |
| Vision | request carries image content parts | local provider does not declare `vision` |
| Streaming | request sets `stream: true` | local provider does not declare `streaming` |
| JSON mode | request sets `response_format` | local provider does not declare `json_mode` |
| Context size | estimated prompt tokens | estimate exceeds `max_prompt_tokens` |

### 3.2 Capabilities are declared, never probed

The local provider declares its capabilities in configuration. SabiRoute does not
probe a local endpoint to discover what it can do: a probe that succeeds once is not
evidence, and phase 23 already established that capability claims need evidence
behind them. A local provider with no declared capabilities is treated as
`chat`-only.

### 3.3 Context overflow is a refusal, not a truncation

If the estimated prompt exceeds `max_prompt_tokens`, the fallback is refused. Silent
truncation would return an answer to a different question than the one asked, which
is worse than an error.

### 3.4 `on_capability_mismatch`

- `refuse` (default): the fallback is not attempted; the original cloud error is
  returned with a `fallback_refused` reason in the decision record.
- `allow-degraded`: the fallback is attempted with the unsupported features stripped
  (tools removed, images dropped), and the response is marked `degraded: true` with
  the list of stripped features. This is opt-in because dropping tools changes what
  the agent can do, not just how well it does it.

## 4. Visibility: the fallback is never silent

Three surfaces, all mandatory:

1. **Response header** — `x-sabiroute-fallback: local` and
   `x-sabiroute-fallback-provider: <id>` on every fallback response. A caller that
   ignores headers still gets the body field below.
2. **Response body** — the OpenAI-compatible envelope gains
   `sabiroute: {fallback: {provider: "<id>", reason: "<closed reason>", degraded: bool}}`.
   Additive; existing clients ignore unknown keys.
3. **Decision record** — the phase 23 route-decision record gains
   `fallback_used: true`, `fallback_provider`, `fallback_reason`, and the original
   failure chain that triggered it.

A response that came from a local model and does not carry all three is a bug, and
the acceptance tests assert it.

## 5. Provider registration

A local provider is a normal provider with `kind: local`:

```yaml
providers:
  ollama-local:
    kind: local
    base_url: http://127.0.0.1:11434/v1
    model: qwen2.5-coder:7b
    capabilities: [chat, streaming, tools]
    cost_basis: local
```

- `kind: local` providers are **excluded from normal route selection**. They are
  reachable only through `local_fallback.providers`. This prevents a local model
  from being picked as a primary route by accident.
- `base_url` must resolve to a loopback address. A non-loopback `kind: local`
  provider is refused at validation: "local" means this machine, and a remote
  endpoint is a normal provider wearing the wrong label.
- No API key is read for a local provider. A `kind: local` provider that declares
  `api_key_env` is refused.

## 6. Failure behaviour

| Failure | Outcome |
|---|---|
| Local provider unreachable | Return the **original** cloud error; the local error is attached as `fallback_error` in the decision record only |
| Local provider times out | Same as unreachable; `timeout_s` bounds the wait |
| Local returns a malformed response | Same as unreachable; the malformed body is not passed to the caller |
| Local returns 4xx for a request the gate approved | Return the local 4xx — the request itself is likely wrong, and the cloud error would be misleading |
| Capability gate refuses | Return the original cloud error, `fallback_refused` recorded |
| `enabled: true`, no providers | Refused at config validation, not at request time |

**The original error wins.** A caller debugging a failure must see why the cloud
route failed, not why the backup failed. The local error is diagnostic detail, never
the headline.

## 7. Cost and ledger

- A local call is recorded in the ledger with `cost_basis: local` and `cost_usd: 0`.
- It is **not** recorded as a free cloud call. Budget arithmetic that treats local
  calls as zero-cost cloud calls would understate spend on the cloud side and
  overstate local capacity.
- The dashboard shows local calls in their own series, labelled "local (no provider
  cost)", with the same "as of" and `Stale` rules as every other panel (D-08).

## 8. Rollback and flag-off behaviour

`local_fallback.enabled: false` restores today's behaviour exactly: no local provider
is consulted, no header is added, no ledger row is written. Removing the feature
removes one module, one config block and one provider kind; no data migration.

## 9. Acceptance tests

| # | Test | Expected |
|---|---|---|
| 1 | All cloud providers fail, fallback off | Original error returned, unchanged |
| 2 | All cloud providers fail, fallback on, local healthy | 200, `x-sabiroute-fallback: local`, body `sabiroute.fallback` present |
| 3 | Same, decision record inspected | `fallback_used: true`, original failure chain present |
| 4 | Request with `tools`, local declares no `tools`, `refuse` | Original cloud error, `fallback_refused` recorded |
| 5 | Same with `allow-degraded` | 200, `degraded: true`, stripped features listed |
| 6 | Prompt exceeds `max_prompt_tokens` | Refused, never truncated |
| 7 | Local provider unreachable | Original cloud error returned, local error only in decision record |
| 8 | Local provider times out | Same, within `timeout_s` |
| 9 | `kind: local` with non-loopback `base_url` | Config validation refuses |
| 10 | `kind: local` with `api_key_env` | Config validation refuses |
| 11 | `kind: local` provider in normal route selection | Never selected |
| 12 | Ledger after a fallback | `cost_basis: local`, `cost_usd: 0`, separate dashboard series |
| 13 | Flag off | Byte-identical to pre-feature behaviour |
| 14 | Full suite | No regression |

## 10. Build slice

One slice, phase 41. Estimated 5 days (this spec's estimate; the phase map carries
`n/e`): provider kind and validation (1), capability gate (1.5), fallback path and
visibility surfaces (1.5), ledger and dashboard series (0.5), tests (0.5).

## 11. Decisions taken in this spec (owner-overturnable)

- **D-1:** The fallback is consulted only on total exhaustion, never speculatively.
- **D-2:** A fallback response is marked in header, body and decision record; a
  silent fallback is a defect.
- **D-3:** Capability mismatch refuses by default; degraded mode is opt-in and
  labelled.
- **D-4:** Context overflow refuses rather than truncates.
- **D-5:** `kind: local` providers are loopback-only, keyless, and excluded from
  normal route selection.
- **D-6:** The original cloud error is always the error the caller sees.
- **D-7:** Local calls are `cost_basis: local`, never free cloud calls.

## Approval

Accepted by the SabiRoute owner on 2026-12-09. The verbatim acceptance is recorded
in `docs/planning/APPROVALS.md` under "FS-010 (local-model fallback)".

Approved by: SabiRoute owner Date: 2026-12-09 Conditions: none.
