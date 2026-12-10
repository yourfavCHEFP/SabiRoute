# OmniRoute 3.8.54 — reverse-engineering shortlist for SabiRoute

- **Date:** 2026-12-04
- **Source:** the owner's authenticated Chrome tab at `http://localhost:20128/home`, read over CDP: rendered DOM, 43 loaded JS chunks, and the route table extracted from them.
- **Evidence:** **VERIFIED BY INSPECTION** — 103 dashboard routes and 9 nav group titles exist in the served bundle. **VERIFIED BY RUNTIME** (deep pass, §7) — 12 of those routes were navigated and their rendered controls, headings and empty-state copy captured. **UNVERIFIED** — what the backend does behind any control. No OmniRoute source was read; nothing was run against its API.
- **License:** do not copy OmniRoute code or assets. This document records *what exists* so SabiRoute can design its own. Engineering guidance, not legal advice.

## 1. What it is

One gateway for many providers, with a very large operator console. Route count by area:

| Area | Routes | Examples |
|---|---|---|
| settings | 12 | general, routing, resilience, security, cache, modality-bridge, feature-flags, access-tokens |
| context | 12 | prompt compression: rtk, llmlingua, caveman, headroom, omniglyph, session-dedup, exclusions |
| analytics | 6 | combo-health, compression, evals, search, utilization |
| costs | 5 | pricing, budget, quota-share, teams |
| logs | 4 | console, proxy, timeline, export |
| tools | 3 | agent-bridge, traffic-inspector, translator |
| resilience | 3 | cooldowns, connections, settings |
| providers | 3 | accounts, services, free-provider-rankings |
| other | 55 | combos, chaos, memory, mcp, a2a, acp-agents, conductor, batch, cache, webhooks, plugins, playground, quota, tokens, health, models, radar, search-tools, gamification, leaderboard |

Nav groups: OmniProxy · Analytics · Costs · Monitoring · Dev Tools · Agentic Features · Other Features · Configuration · Help.

## 2. Tier A — build these in SabiRoute (ordered)

Each row says what it is, where it lands in SabiRoute, and the smallest honest version.

### A1. Combos — named fallback chains across models and providers
**OmniRoute:** `/dashboard/combos`, `combos/live`, `analytics/combo-health`.
**Why:** this is the product's core promise and SabiRoute already has the engine: `routing/policies.py` (six validated route policies) plus bounded fallback in `api/completions.py`. What is missing is a *user-authored* chain: "try claude-sonnet, then gpt-5, then deepseek" as a first-class object, with per-hop health shown live.
**Implement:** add `combos:` to `config/config.yaml` (ordered `deployments`, per-hop timeout, `on: [429, 5xx, timeout]`); resolve a combo name in `routing/policies.py` to an ordered candidate list; the existing fallback loop consumes it unchanged. `/dashboard/combos` renders each hop with its live health and last failure class. **Effort 3-5 days.** Risk: low — no new policy path, the chain is just an ordering input.

### A2. Request logs with a per-request trace
**OmniRoute:** `/dashboard/logs`, `logs/console`, `logs/proxy`, `logs/timeline`, `log-export`.
**Why:** routing decisions must be explainable (CLAUDE.md §6) and we can only explain what we stored. Today telemetry is aggregate; there is no per-request record a human can open.
**Implement:** a `RequestRecord` written at settlement in `api/completions.py`: request id, protocol, virtual model, combo, candidates considered, capability/health exclusions with reason, chosen deployment, attempt count, status, token counts, latency. In-memory ring (default 500) plus optional Postgres table. Endpoint `GET /admin/requests?limit=`; `/dashboard/logs` is a table over it. **Effort 3-4 days** (ring) / **+3** (Postgres). Risk: medium — must never store prompt or completion text; test that explicitly.

### A3. Cost tracking with a price table
**OmniRoute:** `/dashboard/costs` (`pricing`, `budget`, `quota-share`, `teams`), `tokens`.
**Why:** Phase 10 budgets exist but are token/request counts. A spend cap needs prices. An operator cannot answer "what did today cost" today.
**Implement:** `pricing:` block in `config.yaml` keyed by deployment with `input_per_1m` / `output_per_1m` (nullable; unknown price is `null`, never 0). Settle cost at the same point tokens are settled, store per record (A2), aggregate in `/admin/usage`. `/dashboard/costs` shows per-deployment, per-combo, per-day. **Effort 3 days.** Risk: low. Do not invent prices for deployments we have not confirmed — a null column is the honest rendering.

### A4. Health and cooldown console
**OmniRoute:** `/dashboard/health`, `resilience/cooldowns`, `provider-stats`, `quota`, `radar`.
**Why:** Phase 06 is passive cooldown only and its state is invisible. The owner's own experience this week was "which deployment is actually being used" — that is this page.
**Implement:** read-only endpoint over `routing/health.py` state: per deployment, success/failure counts, last failure class (the classification vocabulary from CLAUDE.md §7), cooldown remaining, and why it is excluded right now. `/dashboard/health` is a table; the existing topology map already has the node positions. **Effort 2 days.** Risk: low, read-only.

### A5. Protocol translator view
**OmniRoute:** `/dashboard/translator`, `tools/traffic-inspector`.
**Why:** FS-001 is exactly this work, and the moment two protocols exist the support question becomes "what did we send upstream". A translator that shows inbound -> `InternalRequest` -> upstream body, with the same redaction, is the debugger for the whole compatibility kit.
**Implement:** a dev-only route `POST /admin/translate` that runs the *existing* parsers (`protocols/anthropic_messages.py`, `protocols/openai_responses.py`, `projection.py`) and returns the three shapes plus the capability requirements derived. No provider call. `/dashboard/translator` is a two-pane diff. **Effort 2-3 days.** Risk: low; strongest value per day on this list because it doubles as the FS-001 conformance harness.

### A6. Prompt-compression pipeline, switched on
**OmniRoute:** the twelve `/dashboard/context/*` pages plus `compression/studio` and `analytics/compression`.
**Why:** `request_transform/` exists in this repo but ships dark — `OptimizationPolicy.enabled` defaults `False`, and `canonical.py` models `messages` only (no system prompt, tools, `max_tokens`). We have the skeleton and none of the benefit.
**Implement:** do not port their twelve knobs. Build one pass with three stages — canonical serialisation (extend `canonical.py` to the full `InternalRequest`), cache-marker preservation, and a single optional compressor behind an explicit flag — with an exclusions list per model. Report tokens before/after per request in the A2 record so the saving is measured, not claimed. **Effort 5-8 days.** Risk: medium-high (it changes what the model sees); off by default, default-deny on any content it cannot compress losslessly.

### A7. Chaos / parallel compare
**OmniRoute:** `/dashboard/chaos`, `analytics/evals`.
**Why:** the fastest way to produce the benchmark evidence Phase 14 and Phase 12 both lack. One prompt, N deployments, side-by-side, scored.
**Implement:** an admin-only endpoint that fans one `InternalRequest` to a named set of deployments *in parallel*, bypassing selection but not authentication/budget, and returns each result with latency and cost. `/dashboard/chaos` renders the comparison. **Effort 3 days.** Risk: medium — it must be budget-metered per branch and marked clearly as not the routing path, or it becomes a policy bypass (FS-001 goal 4).

## 3. Tier B — real, but after Tier A

| Feature | OmniRoute pages | SabiRoute note |
|---|---|---|
| Endpoint/alias management per protocol | `endpoint`, `api-endpoints`, `api`, `api-manager/routing` | Follows FS-001; each alias is a flag-gated route. Build after the translator (A5). |
| Webhooks on events | `webhooks` | Cheap once A2 exists: emit on settlement failure, budget exhaustion, cooldown entry. |
| API key lifecycle UI | `api-keys`, `apikeys`, `settings/access-tokens` | Phase 09 store exists; the UI does not. Needs the model-allowlist decision first (see §6). |
| Batch / file jobs | `batch`, `batch/files` | Explicit FS-001 non-goal for the first release. |
| MCP server + agent protocols | `mcp`, `a2a`, `acp-agents`, `agent-skills`, `omni-skills`, `tools/agent-bridge` | `a2a`/`acp` are agent-to-agent protocols, a different axis from FS-001's client protocols. Out of scope until FS-001 closes. |
| CLI-agent fleet | `conductor`, `cli-agents`, `cli-code`, `cloud-agents` | This is a product of its own (fleet orchestration). Do not absorb it. |
| Free-tier discovery / rankings | `free-tiers`, `free-provider-rankings`, `discovery` | Phase 02 is 3-of-14 live; discovery is legitimate but is a read-only workstream (CLAUDE.md §10). |
| Caching (response and media) | `cache`, `cache/media`, `settings/cache` | Prompt-cache passthrough is FS-001 M5a; response caching is a different feature with a correctness cost. Defer. |
| Conversations | `conversations` | Requires durable message storage — a privacy decision before an engineering one. |
| Playground / radar / search-tools / memory | `playground`, `radar`, `search-tools`, `memory` | Memory is ADR-001 and belongs after FS-001; playground follows A1. |

## 4. Tier C — do not build

- `gamification`, `gamification/admin`, `leaderboard`, `profile`, `activity` — engagement mechanics with no routing value.
- Host-introspection pages (`system`, `system/proxy`) unless a real operational need appears.
- The twelve-way compression menu. One good pipeline beats twelve flags, and every flag is a support surface.
- Anything that gives the console a second write path into routing policy. Settings must write config, and config must be validated at startup exactly as it is today.

## 5. Where SabiRoute is already ahead

| SabiRoute | Why it wins |
|---|---|
| Capability derivation (`capabilities.py`, `request_transform/capability.py`) | Exclusions are reasoned at selection time, not discovered as a failed request. |
| Deterministic-v1 scoring (`routing/scoring.py`) | Reproducible ordering with recorded inputs; a combo hop list alone cannot explain why *this* deployment. |
| Failure classification vocabulary (CLAUDE.md §7) | Every failure has a named class; "unknown" is not terminal. |
| Flag-gated protocols with a 404 default | A disabled protocol does not exist, rather than existing and half-working. |
| Typed config + startup validation | The catalog is checked before the process serves a request. |

## 6. The one decision this list cannot make

`api-keys` in OmniRoute implies per-key model access. SabiRoute's `ApiKeyRecord` has no allowlist field, which is exactly why FS-001 M0 (`GET /v1/models`) is still Planned. Nothing in Tier A depends on it; **A1 to A7 can proceed before it is settled**, and A5 is the cheapest first step.

## 7. Tier D — observed behaviour (deep pass, 2026-12-04)

Tier A was written from route names. This tier is what the pages *actually render*: 12 routes navigated in the owner's tab, controls and empty-state copy captured per page. **VERIFIED BY RUNTIME** for the rendered surface; **UNVERIFIED** for the backend behind it. Tier D supersedes Tier A's guesses where they disagree.

### 7.1 What each page actually is

| Route | Rendered contents | Implication for SabiRoute |
|---|---|---|
| `dashboard/combos` | Empty state; nav copy "Group providers for failover"; sibling `Combo Studio` = "Live routing cascade" | A1 gains a *cascade view* — render the resolved hop order with each hop's health, not a static list |
| `dashboard/logs/console` | Level filter `All/Debug+/Info+/Warn+/Error+`, a **Time Range** select (`All,Last 1h,24h,168h`), log search, `Load More`, `Pause`, `Auto-scroll` | A2's endpoint needs `level`, `since`, `q`, `limit` query params — these are the four controls, so the storage must support them |
| `dashboard/resilience/cooldowns` | "See every connection that is resting after failures, **lift cooldowns in bulk**, and **tune how long they last**" | A4 is read-only in our build; bulk-lift is a *write* that mutates routing state — defer, and say why |
| `dashboard/translator` | Source format → **OpenAI hub** → target provider; modes `Preview translation only` vs `Send and see response`; `Test Bench (8 scenarios)` reporting **pass/fail + compatibility %**; `Stream Transformer (Chat → Responses SSE)`; `Compression Preview` | A5's design is confirmed and gains two deliverables: a **compatibility %** and a preview/send split. The hub-and-spoke shape is what our `protocols/internal.py` already is |
| `dashboard/chaos` | "Loading providers…" — fans a prompt across selected providers | A7 confirmed; selection is by provider checkbox, result is per-branch |
| `dashboard/costs/pricing` | "Custom pricing configuration for token cost calculations" | A3 already has the two per-deployment price fields; what is missing is the **editing surface and the null-not-zero rendering** |
| `dashboard/health` | "System health overview: **providers, circuit breakers, rate limits, and database**"; a `Concurrency gates` card with the warning *"Counts overlap across gates; do not add them"* | A4 must render each gate with its own denominator, never a summed "in-flight" number |
| `dashboard/models` | Filters: Provider, Type, Subtype, **Capability**, **Pricing** (Free only), **Visibility**, **Provider health**, **Test result**, Min context, Min max output; bulk `Assign to API keys…`, `Test selected`, `Test all filtered` | A6/A1 read path; the capability filter already exists on our side as `capabilities.py` |
| `dashboard/webhooks` | Totals `TOTAL/ACTIVE/INACTIVE/ERRORED`; events named as *completion errors, model fallbacks, usage limits*; verifies `X-Webhook-Signature` **HMAC-SHA256** | Tier B webhooks now has a concrete event set and an auth mechanism |
| `dashboard/settings/routing` | Sections: Routing Strategy, Combo Defaults, **Models API listing**, **Model Aliases** (`Exact Match` / `Wildcard Pattern`, per-alias op counters + enabled state), **Fallback Chains**, Model Routing Rules, Zero-Config Auto-Routing, System-block Transform Pipeline, **CLI Fingerprint Matching** | A1's combo defaults = retries + timeout + provider overrides, which maps onto our per-hop fields. The alias section is the FS-001 M0 surface |
| `dashboard/settings/feature-flags` | Grouped by `Security / Network / Policies / Runtime / CLI / Health`, each flagged **Requires Restart** | Confirms our flag-gated-protocol choice; flags must be restart-scoped, not hot-swapped |
| `dashboard/analytics/utilization` | `Global View` vs `Account Split`; windows `1h / 24h / 7d / 30d` | The time-window vocabulary our `/admin/usage` should accept |

### 7.2 Mechanisms named in the deep pass that we should **not** copy

| Mechanism | Why not |
|---|---|
| **Zero-Config Auto-Routing** | Selection with no declared policy. SabiRoute's whole claim is that a decision is explainable; a zero-config default is the opposite |
| **CLI Fingerprint Matching** | Detects which CLI called it and alters routing. That is a client-identification surface with no auth value, and it invites spoofing |
| **System-block Transform Pipeline** | Rewrites the system prompt in flight. Silent prompt mutation is the highest-risk thing on their console |
| **LKGP cache** (`Clear LKGP Cache`) | An opaque cache with a manual clear button is a debugging hazard; any cache we add must be keyed, bounded and inspectable |
| **Bulk cooldown lift** | Writes routing state from the console. Our rule stands: the console reads; config writes route *through validated config* |
| **12-mode compression menu** | Already rejected in §4; the deep pass confirms each mode is a separate page with its own controls |

### 7.3 What the deep pass changes in Tier A

1. **A1** now includes a resolved-cascade view (hop order + per-hop health + last failure class), and combo defaults are exactly three fields: per-hop `timeout`, per-hop `retries`, per-hop `provider_override` — all of which fit the existing `RoutingPolicy` shape.
2. **A2** logging controls are `level`, `since`, `q`, `limit`, `pause`. Implement as query parameters over one ring buffer; no per-view storage.
3. **A3** pricing is already modelled; the work is the surface and the honesty rule (unknown price renders `—`, never `0`).
4. **A4** must not sum concurrency gates. Each gate is a row with its own limit and its own count.
5. **A5** gains a measurable acceptance criterion: a `compatibility %` over a fixed scenario set. That is the FS-001 conformance harness, and it is the reason A5 stays first.
6. **A7** result shape is per-branch: `{deployment, status, latency_ms, tokens, cost, output}`, with the branches run in parallel and metered individually.

## 8. Tier A — completion record (2026-12-04)

Every Tier A surface is built, tested at the HTTP boundary, and rendered in the
console. This table is the evidence, one row per item, with the deviation that
matters where there is one.

| Item | Endpoint | Module | Console view | Evidence |
|---|---|---|---|---|
| A1 | `GET /admin/combos` | `routing/combos.py` | Chains | 9 tests in `tests/test_combos.py`; cascade renders hop order, per-hop health and last failure |
| A2 | `GET /admin/requests` | `monitoring/request_log.py` | Traces | level / since / q / limit / **pause** over one ring, plus a pause watermark test that proves the list stops moving |
| A3 | `GET /admin/pricing`, `GET /admin/costs` | `api/admin.py` | Spend | unknown price and unknown cost both render as words, never `0` |
| A4 | `GET /admin/routing/health` | `routing/health.py` | Cooldowns | four status counts; `last_failure_class` and `cooldown_remaining_seconds` per row |
| A5 | `POST /admin/translate`, `GET /admin/translate/scenarios` | `protocols/translator.py` | Protocol | 8/8 scenarios, `compatibility_percent` = 100.0 |
| A6 | `POST /admin/transform/preview`, `GET /admin/transform/policy` | `request_transform/preview.py` | Protocol | preview measures without applying; the policy reports itself disabled |
| A7 | `POST /admin/chaos` | `benchmarks/chaos.py` | Compare | per-branch `{deployment, status, latency_ms, tokens, cost, output}`, run in parallel, metered individually |

### 8.1 The two deviations, and why

1. **A1 ships two combo fields, not three.** §7.3 asked for per-hop `timeout`,
   `retries` and `provider_override`. Per-hop timeouts and retry counts are
   deliberately not modelled: `LiteLLMClient.chat_completion` forwards `**extra`
   into the request body and takes no per-attempt timeout, so the field would be
   accepted and then ignored — a setting that lies. `strategy` and
   `max_attempts` are honoured by `RoutingPolicy` today. A field that does
   nothing is worse than an absent one, and the module documents the rejection
   next to the dataclass.
2. **A7 is a command builder in the console, not a button that fires.** The
   console is pinned read-only by `test_dashboard_issues_no_mutating_requests`,
   and the brand line says so. Compare is the one Tier A surface that needs a
   mutating request, so the console names the branches, builds the exact `curl`,
   and offers it to copy. The run belongs in a terminal, where a benchmark's
   result is a file worth keeping. §4's rule — the console reads; writes go
   through validated config — is unchanged.

### 8.2 What the console now proves

`scripts/phase15_a11y_tree_verify.mjs` gained **A16**: each of the six Tier A
views is visited by hash, and the check requires the titles *that view* owns to
be present. The first version of A16 waited only for "a panel rendered" and
passed against a deliberately bogus view id, because the console falls back to
its first view; it was rewritten to assert a specific title set and then
re-broken to confirm it fails. The census now runs 18 checks.

## 9. Tier B — completion record (2026-12-05)

Tier B has ten rows in §3. Three are buildable and built (webhooks, API key
lifecycle, endpoint/alias management). The rest are not blocked on effort; each
is blocked on a verdict this table already carries, or on a decision only the
owner can make. "Tier B 100% done" is not a reachable state without those
decisions, so this record states what was built, what was deliberately not
built, and who each remaining row waits on.

**Update 2026-12-05, PR #60:** FS-001 M5b (OpenTelemetry export) shipped, and
with M5a (PR #59) that closes FS-001. Caching's prompt-cache half is now built;
the endpoint/alias row shipped as FS-007 (PR #58); the MCP/a2a/acp hold's
condition is met but the work still needs its own spec. None of that changes
the row count below — it changes three rows from "waiting" to "settled".

| Row | State | Evidence, or what it waits on |
|---|---|---|
| **Webhooks on events** | **Built** (FS-002, A5) | `monitoring/webhooks.py`; three sources (`request.failed`, `budget.exhausted`, `deployment.cooldown`); HMAC over exact bytes; emit never performs I/O on the request path. 26 tests across `tests/test_fs002_webhooks.py` and `tests/test_fs002_webhook_events.py`. Console view **Webhooks**. |
| **API key lifecycle UI** | **Built** (FS-003, A6) | `GET /admin/api-keys` (paginated, never returns a hash or plaintext, carries rate limit / budget / usage), `GET /v1/models` (caller's own allowlist), per-key `allowed_models` enforced at eligibility. 21 tests in `tests/test_fs003_key_lifecycle.py`, including real-PostgreSQL migration. Console view **Keys**. |
| Endpoint/alias management per protocol | **Built** (FS-007, merged 2026-12-05) | `config.models.ProtocolAliasesConfig`, `validate_protocol_aliases` (startup refusal naming the file and entry), resolution ahead of the shared namespace on `/v1/messages` and `/v1/responses`, `GET /admin/api-endpoints` listing every alias with its target, resolution, enabled state and shadowed shared names. Built against FS-001's translator, exactly as §3 says it must be. |
| Batch / file jobs | Not built, correctly | Explicit FS-001 non-goal for the first release. |
| MCP server + agent protocols | Not built | §3 said "out of scope until FS-001 closes". **FS-001 now closes** (M5a PR #59, M5b PR #60, 2026-12-05), so the hold's condition is met — but the work still needs its own Accepted spec before any slice starts. Owner decision #5, amendment 2026-12-05. |
| CLI-agent fleet | Not built, correctly | §3: "this is a product of its own. Do not absorb it." |
| Free-tier discovery / rankings | Not built | §3 assigns it to a read-only workstream under CLAUDE.md §10. Phase 02 is 3-of-14 live; discovery ranks a catalogue that is not yet measured. |
| Caching (response and media) | Not built, correctly | Prompt-cache passthrough shipped as FS-001 M5a (PR #59, merged 2026-12-05); response caching was declined by owner decision #4. |
| Conversations | Not built | §3: "requires durable message storage — a privacy decision before an engineering one". Not an engineering call. |
| Playground / radar / search-tools / memory | Not built | Memory is ADR-001 and belongs after FS-001; playground follows A1. |

### 9.1 Deviations recorded, not hidden

1. **The allowlist column is `JSON`, not the `text[]` FS-003 specifies.** The
   SQLite schema-group tests build `sabiroute_api_keys`, so a `text[]` type
   would make those tests diverge from production. Semantics are identical for
   a list of strings, and the value reads back as a list of strings either way.
   Recorded in `docs/security.md`.
2. **FS-003 asks for allowlist validation in `config/validation.py` against
   `config.yaml`.** Allowlists are not in `config.yaml` — they are issued
   through the admin API and stored per key — so validation happens in the two
   places the names actually enter: at **issuance** (422, naming the unknown
   entries) and at **startup** (a persisted allowlist naming an unknown model
   fails startup, naming the key, the model and the config file). The
   acceptance criterion — "a startup error, not a runtime 404 an operator
   discovers later" — holds. Reading `config.yaml` for a key store it does not
   contain would have been the lie.
3. **The unknown-allowlist startup check reads the key table.** For a large
   deployment this is one paginated scan at boot. It is a read, it runs once,
   and it never mutates or prunes.

### 9.2 What is verified by running it, not just by testing it

- A real `uvicorn` process against a real PostgreSQL database: a restricted key
  receives `403 model_not_allowed` for a model outside its list **and reaches
  the upstream** for one inside it (observed 502 from a deliberately invalid
  provider credential — proof the gate opened rather than a stub short-circuit).
- `GET /v1/models` returns exactly the caller's allowlist over HTTP.
- `GET /admin/api-keys` returns the inventory with `x-snapshot-max-age`, and
  neither `sr_live_` nor `key_hash` appears anywhere in the body.
- The migration is exercised against PostgreSQL in both directions: a fresh
  database gets the column, and a table with the column dropped gets it
  re-added additively with existing rows left `NULL`.
- The a11y census (`scripts/phase15_a11y_tree_verify.mjs`) ran against that
  live server: **18/18 checks passed**, with A16 confirming every Tier A view
  renders the title it owns — `chains`, `traces`, `spend`, `cooldowns`,
  `protocol`, `webhooks`, **`keys`**, `compare`.
- Startup validation was observed refusing to boot, not merely unit-tested: a
  database holding a key whose allowlist named `primary` (correct for the test
  config, absent from `config.yaml`) produced
  `Gateway startup failed: API key '8572329…' ('restricted') allows ['primary',
  'secondary'], which config.yaml does not define`, and key management then
  failed closed with 503 rather than serving grants it could not verify.

## 10. Tier B — 100% accounted for (2026-12-05)

This section is the answer to "is Tier B done". It is done in the only sense
that is true: **every one of the ten rows has a recorded terminal state, and no
row is waiting on engineering.** Six of them were never going to be built, and
each of those has an owner decision or a written non-goal behind it.

| # | Row | Terminal state | Basis |
|---|---|---|---|
| 1 | Endpoint/alias management per protocol | **Built** | FS-007, PR #58 merged |
| 2 | Webhooks on events | **Built** | FS-002, earlier tranche |
| 3 | API-key lifecycle (list + allowlist) | **Built** | FS-003 |
| 4 | Batch / file jobs | **Not built — non-goal** | FS-001 non-goals; D4 2026-12-05 |
| 5 | MCP server + agent protocols (mcp/a2a/acp) | **Not built — declined for v1** | D1 2026-12-05 |
| 6 | CLI-agent fleet (conductor, cli-agents, cloud-agents) | **Not built — a different product** | no spec, outside 00-20; not a gateway feature |
| 7 | Free-tier discovery / rankings | **Not built — deferred; measurement run once** | Phase 02 work, not Tier B engineering; 6/6 configured aliases probed 2026-12-05 |
| 8 | Caching (response and media) | **Not built — declined; passthrough half shipped** | #5 declined; prompt-cache passthrough is FS-001 M5a, PR #59 |
| 9 | Conversations | **Not built — declined for v1** | #3, 2026-12-05; needs durable message storage |
| 10 | Playground / radar / search-tools / memory | **Not built — deferred; memory is ADR-001's** | D2 2026-12-05 |

Alongside the rows, FS-001 closed on 2026-12-05: M0 under FS-003, M1-M3
complete, M4 built as `setup_cli.py` under the narrowed FS-005, M5a PR #59 and
M5b PR #60 (merged 14:57Z).

### 10.1 Reopened by owner 2026-12-06 (TBR-01 to TBR-05)

The owner accepted five specs in `docs/planning/APPROVALS.md`, reversing the
terminal states of rows 4, 5, 7 and 10 **for these first slices only**:

| Row | New terminal state | Spec |
|---|---|---|
| 4 Batch / file jobs | Accepted first slice: bounded in-memory state machine; no worker | `docs/planning/TBR-04_batch_jobs.md` |
| 5 MCP / a2a / acp | Accepted first slice: deny-by-default tool-call filter; no server | `docs/planning/TBR-03_tool_call_firewall.md` |
| 6 CLI-agent fleet | Accepted as a boundary, not absorbed | `docs/planning/TBR-05_cli_agent_fleet_boundary.md` |
| 7 Free-tier discovery / rankings | Accepted read-only ranking over probe evidence | `docs/planning/TBR-01_free_tier_rankings.md` |
| 10 Playground / radar / search-tools | Accepted read-only insights; memory remains ADR-001 | `docs/planning/TBR-02_console_insights.md` |

§10 above remains the historical 2026-12-05 closure record; this section is the
later owner decision and takes precedence. Each spec's slice 2 needs its own
acceptance before code.

### 10.2 Slice-2 build record (2026-12-06 to 2026-12-07)

Every reopened row's slice 2 was accepted and built, and the memory row closed
under ADR-001. All of it is on `main`.

| Row | Slice-2 spec | Built | PR |
|---|---|---|---|
| 4 Batch / file jobs | TBR-04, TBR-09 | In-memory state machine + optional Postgres store + batch worker | #67 |
| 5 MCP / a2a / acp | TBR-03, TBR-08 | Deny-by-default tool filter + MCP server surface | #67 |
| 6 CLI-agent fleet | TBR-05, TBR-11 | Boundary confirmed, not absorbed | #67 |
| 7 Free-tier rankings | TBR-01 | Read-only ranking over probe evidence | #64 |
| 10 Playground / radar / memory | TBR-02, TBR-10 | Read-only insights + ADR-001 memory store, injection, admin counts | #64, #71 |

TBR-10 (memory) is the last of these: `memory/store.py`, `memory/injection.py`,
`api/memory_admin.py`, `MemoryPolicy` config and 13 tests, merged as `fcc3e31`
(PR #71). It is inert by default (D-10-A), returns counts only (D-10-D), and
persists nothing (D-10-C). With it, every Tier B row that the owner reopened has
a built slice on `main`; rows 8 (response caching) and 9 (conversations) remain
declined and need a new spec and a new owner decision to reopen.

**What "100%" does not mean.** It does not mean ten features exist. It means
the question "when is Tier B finished" now has an answer that does not depend on
another engineering session: three rows shipped, seven were decided against, and
one of those seven (caching) shipped its in-scope half. A future session that
wants any of the seven to exist opens a new spec and a new decision — it does
not reopen Tier B.

### 10.3 Tier A + Tier B completion record (2026-12-08)

This is the sign-off the earlier sections were building toward. **Every Tier A
item and every Tier B row now has a built, tested surface on the branch, or a
recorded owner decision not to build it.** Nothing in either tier is waiting on
engineering.

**Tier A — 7 of 7 built.** The 2026-12-04 record in §8 stands unchanged: A1
through A7 are built, tested at the HTTP boundary and rendered in the console,
with the two deviations in §8.1 (A1's two combo fields; A7 as a command builder
rather than a button). No Tier A item was reopened or regressed since.

**Tier B — 10 of 10 accounted for.** §10's 2026-12-05 closure, §10.1's
reopening and §10.2's slice-2 record are the history. The four rows the owner
reopened on 2026-12-07 (TBR-14 to TBR-17) are the last of it, and all four are
now built:

| Row | Spec | Built | Evidence |
|---|---|---|---|
| 3 API-key lifecycle console | TBR-14 | Console write half: seven key-lifecycle routes, `console.writes_enabled` off by default, typed confirmation, secret shown once, `actor: console` audit | `tests/test_tbr14_console_writes.py`, `tests/test_dashboard_contract.py` |
| 5 MCP / a2a / acp | TBR-15 | A2A inbound and ACP outbound, both off by default and 404 when off, metered and settled like a chat request | `tests/test_tbr15_agent_protocols.py` |
| 8 Caching (media half) | TBR-16 | Inline base64 media cache, tenant-scoped, content-addressed, in-memory LRU with a byte cap, counts-only admin surface | `tests/test_tbr16_media_cache.py` |
| 10 Playground / radar / search-tools | TBR-17 | Radar and tool catalog (read-only, composed), playground (client-key, metered, tagged, capped, off by default) | `tests/test_tbr17_radar_search_tools.py` (14), `tests/test_tbr17_playground.py` (15) |

Rows 4, 6, 7 and 9 keep their recorded terminal states from §10 and §10.1:
batch jobs and the CLI-agent fleet are non-goals, free-tier rankings shipped as
a read-only slice, and conversations remain declined for v1. Row 8's response
half remains declined; only the media half was reopened and built.

**What the sign-off rests on.** The full suite passes (2641 passed, 17 skipped
for want of a live Redis or PostgreSQL), `ruff` and `mypy` are clean, and every
new surface is off by default with its route absent rather than refused. The
skips are the same live-service controls as before; nothing in this record
depends on them.

**What it does not mean.** It does not mean the product is finished, and it
does not authorise anything §10.2's closing paragraph did not: a new surface
still needs a new spec and a new owner decision. It means the two tiers the
owner asked to be closed are closed, with the evidence named above.

## 11. Tier D completion record (2026-12-10)

Tier D is §7 of this document: the twelve pages observed in the deep pass
(§7.1), the six implications drawn from them (§7.3), and the mechanisms
deliberately not copied (§7.2). The spec is `docs/planning/TBR-18_tier_d_observed_behaviour.md`,
accepted by the owner 2026-12-10; `docs/planning/APPROVALS.md` carries the
signed entry. As with Tiers A and B, "complete" means every item has a
terminal state — built, or declined by recorded owner decision — not that
every observed OmniRoute feature was copied.

**The twelve §7.1 pages — 12 of 12 dispositioned.** Built earlier and recorded
in §8/§10.3: combos, translator, chaos (A7), health, webhooks (FS-002), model
aliases (FS-001). Split or declined by record: cooldowns (bulk lift forbidden;
duration stays config), models (catalogue built as tool-catalog; Type/
Subtype/Visibility filters and bulk assign/test declined), settings/routing
(combo defaults declined per §8.1; CLI fingerprint matching declined;
system-block transform forbidden). Sliced by TBR-18: pricing/providers
(Slice 2, read-only), feature-flags (Slice 3), logs/console console half
(Slice 4).

**The six §7.3 implications — 6 of 6 dispositioned.** Combo cascade view,
`/admin/requests` parameters, per-provider pricing read, unsummed concurrency
gates, `compatibility_percent`, and per-branch chaos carried the Tier A
record; TBR-18 Slices 2 and 4 closed the console halves.

**The four TBR-18 slices — built.**

| Slice | Built | Evidence |
|---|---|---|
| 1 Usage windows | `GET /admin/usage?window=1h\|24h\|7d\|30d\|all`, 422 on unknown window, filter over the same ledger; no account split | `tests/test_tbr18_usage_windows.py` (16), `monitoring/usage.py`, `api/admin.py` |
| 2 Provider view | Read-only console view composed from radar+pricing; per-gate concurrency rows, never summed; no `/admin/providers` endpoint, no pricing edit surface | `tests/test_tbr18_provider_view.py` (7), `api/radar_admin.py` |
| 3 Feature flags | `GET /admin/feature-flags`, grouped restart-scoped register, read-only; no switchable flags | `tests/test_tbr18_feature_flags.py` (8), `api/feature_flags.py` |
| 4 Console logs controls | Load More (`before` cursor, strictly older), Pause, Auto-scroll toggle with honest note, three-way empty states (unavailable / no match / empty ring) | `tests/test_tbr18_logs_paging.py` (6), `monitoring/request_log.py`, `web/dashboard/dashboard.js` |

**Deliberately not built, by record:** account split, pricing edit surface,
context-window and discounted-price columns (no cost basis in SabiRoute's
price model), switchable flags, key reveal, bulk cooldown lift, system-block
transform, CLI fingerprint matching, zero-config auto-routing, LKGP cache,
12-mode compression menu (§7.2 prohibitions stand).

**Deviations recorded in the spec, not hidden:** usage response envelope
(`?window=all` value-identical, not byte-identical); radar concurrency field
added for Slice 2; exclusive `before` paging cursor added beside inclusive
`until`; restart-action wording guard narrowed to actions only.

**What the sign-off rests on.** Full suite, `ruff`, and `mypy` clean on the
rebased head; live a11y census (18/18) against a real uvicorn server in
headless Chromium, including the new Providers and Flags views. Numbers are
restated at the commit that carries this record (docs are not re-counted
here). The §7.2 prohibitions and the off-by-default discipline are unchanged.

**What it does not mean.** It does not authorise any new slice. Tier C
remains do-not-build (§4), and the Phase 13 ML gate remains closed
(`training_authorized` false). It means Tier D's twelve pages, six
implications, and seven prohibitions all carry terminal states, with the
evidence named above.
