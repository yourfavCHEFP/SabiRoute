# FS-003: Cost provenance and budget reconciliation

- **Status:** Accepted 2026-12-05 (see `APPROVALS.md`). Acceptance keys to this document path; the `FS-003` number collides with `FS-003_api_key_lifecycle.md` and is not resolved here.
- **Date / owner:** 2 December 2026 / SabiRoute owner
- **Phase:** 24 in `PHASE_MAP.md` (Proposed, unsigned — number provisional). Existing phases touched: 07 (observability), 10 (budgets and rate limits), 14 (benchmarks), 18 (regression tests). Phases 00–20 are not renumbered.
- **Base commit:** `fd78413cdf58f9f0b64765a3b1c4c904b895d727`. Working tree has tracked edits to `docs/capabilities.md` and `docs/planning/APPROVALS.md` from other work; evidence below is read from the committed tree. Part 2 preflight requires a clean tracked tree (`prompts/02_sliceA_evidence.md:41`).
- **Scope source:** `SCOPE_v1.md` feature 3 (cost provenance and budget reconciliation), catalog effort 5 ideal days; `PHASE_MAP.md` phase 24: 5.
- **Dependencies:** phase 23 (FS-002) — the decision record supplies the per-attempt linkage cost provenance needs.

## User and task

An operator wants to answer "what did this request cost, on whose budget, at which prices, and how much of that number is actually known?" Today three different quantities exist and are easy to confuse: a byte-based worst-case estimate used for admission, a config-price calculation from actual tokens, and a reservation/settlement ledger. The task is to label every stored cost with its provenance, keep unknown as unknown, and make reconciliation between estimate, reservation and settlement checkable per request — including the duplicate-callback and crash cases.

## Problem and verified evidence

**[Verified, repository at `fd78413`, read 2026-12-02]**

- Prices are explicit per-deployment config and nullable: `src/sabiroute/providers/base.py:49-50` `input_cost_per_million_tokens: Decimal | None = None`, `output_cost_per_million_tokens: Decimal | None = None`.
- The admission estimate is a conservative upper bound, not a tokenizer: `src/sabiroute/security/budgets.py:16-40` `estimate_input_tokens` serializes messages and returns UTF-8 byte length plus framing (`:40`), and **fails closed** (`UnsupportedBudgetRequest`) for multimodal or non-scalar message content (`:26-35`). The docstring says why: JSON bytes upper-bound byte-oriented tokenizers.
- The worst-case quote is `max` over candidates and returns `None` if *any* candidate price is missing, non-finite or negative: `budgets.py:43-71`, with the unknown-preserving checks at `:53-63`. Unknown price never becomes zero.
- Actual cost is derived, not reported: `src/sabiroute/api/completions.py:2046-2066` `_actual_cost(state, parts, has_unknown_usage)` sums `prompt × input_price + completion × output_price` per attempted deployment and returns `None` when any token count is unknown, any price is missing, or `has_unknown_usage` is set (`:2051-2061`).
- Usage is recorded with both cost fields and an explicit unknown-usage flag: `completions.py:388` `estimated_cost`; `:400-402` `actual_usage_parts`, `cost_usage_parts`, `provider_usage_unknown`; the usage event carries `estimated_cost_usd` and `actual_cost_usd` (`:684-685`) and is finalized through `store.finalize_usage_event` (`:694`, implementation `src/sabiroute/security/store.py:1517`).
- Telemetry and settlement deliberately differ: `completions.py:666-672` reports best-known actual tokens for telemetry while the settlement value is `None` when any attempt's usage is unknown, so the settlement cannot over-claim.
- Persistence exists: `store.py:65` `sabiroute_request_usage` (per-request usage event, including the `routing_decisions` JSON column at `:83`), budgets at `store.py:439` `sabiroute_api_key_budgets` and reservations at `store.py:449` `sabiroute_budget_reservations`, settlement at `store.py:1359` `settle_quota`; additive migration mechanism at `store.py:153` `SCHEMA_MIGRATIONS`.
- Failure paths also record cost where it is known: `completions.py:1621-1638` computes a failure cost via `_actual_cost` and stores it on the failure usage event.
- Existing tests that constrain the work: `tests/test_completions_cost_caps.py`, `tests/test_security_budgets_estimation.py`, `tests/test_accounting_lineage.py`, `tests/test_admin_usage_analytics.py` `[Verified by file presence; not run for this document]`.

**Unknowns kept unknown**

- Whether the pinned LiteLLM 1.110.2 exposes a provider-reported cost field on its response/callback payloads is `[Unverified]`; this spec does not assume one.
- The full column list of `sabiroute_request_usage` beyond `routing_decisions` was not read line by line `[Unverified]`; the migration plan below is additive and does not depend on it.
- Whether any currency field exists today: none was found, and every column is named `_usd` `[Verified: naming; `[Unverified]` that no other unit exists elsewhere in the repo]`.

## Goals and non-goals

**Goals**

1. Every stored cost carries a provenance label: estimated (admission), computed (tokens × config price), provider-reported (only if such a source exists and is verified), or unknown.
2. Unknown never becomes zero and never becomes a guess; a measured zero remains distinguishable from an unknown.
3. One settlement per logical request, idempotent under duplicate callbacks and retries; the estimate, the reservation and the settlement are reconcilable per request.
4. An admin-only reconciliation report shows mismatches (estimated vs settled, reserved vs used, unknown-cost counts) without exposing prompts.
5. Unit and currency are explicit rather than implied by a column name.

**Non-goals (explicit)**

- No invoicing, billing, tax, credits or reseller margins (parked P-8 in `PHASE_MAP.md`).
- No tokenizer dependency; the byte upper bound stays the admission estimate.
- No live provider spend without an owner-set cap (D-06).
- No dashboard claims of savings; the phase 15 surface is not changed here.
- No memory or protocol work.

## Novelty and prior art

Per-request cost labeling with unknown-preserving semantics is not claimed as novel. The falsifiable claim is that SabiRoute can produce, from its own ledger, a per-request reconciliation with a stated provenance for every figure and an explicit unknown count — and publish it. Competitor cost-attribution behaviour (LiteLLM cost tracking, Helicone, Portkey in catalog §3) is background `[Unverified]` for this document and not used as proof.

## Design

**Provenance model.** Each stored cost gets `cost_source`:

| `cost_source` | Meaning | When written |
|---|---|---|
| `estimated_config` | Worst-case admission quote (`budgets.estimated_cost_usd`) | At admission, before execution |
| `actual_config_price` | `tokens × config price` from `_actual_cost` | At finalize, only when every attempt's tokens and prices are known |
| `provider_reported` | A cost the provider itself reported | Only if a verified source exists (Q2); otherwise never written |
| `unknown` | Explicitly not known | Whenever the computation returned `None` — `cost_usd` stays NULL |

**Rules.**

- `cost_usd = 0` only ever means a *measured* zero-token or zero-price request. Null means unknown. No code path may default a null cost to zero for display, aggregation or budgeting.
- The three figures are never summed, ratioed or tiled together. The admission estimate and the settlement answer different questions; the reconciliation report compares them explicitly, it does not add them.
- Currency: today's implicit unit is USD (all columns named `_usd`). The spec records `currency` explicitly (nullable, `CHAR(3)`); a row whose currency is unknown stays null rather than defaulting to USD.
- A settlement is written once. A duplicate callback or retry finds the existing finalized row and is a no-op (`finalize_usage_event` already returns a boolean at `store.py:1517` — the settlement path must branch on it, and the test below asserts the second call writes nothing).
- Price changes are versioned by config commit; `price_version` stores the referenced bulk/commit label supplied by config so a past settlement can be re-explained against the prices it used.
- A crash between reservation and settlement leaves a reservation with no settlement; the reconciler reports it as `unsettled` — it never assumes the reservation value is the final cost.

## Data model and API/config

Additive and nullable only.

| Change | Detail | Defaults / nullability |
|---|---|---|
| `sabiroute_request_usage`: new `cost_source` | `VARCHAR(32)` | NOT NULL DEFAULT `'unknown'` for existing rows |
| `sabiroute_request_usage`: new `currency` | `CHAR(3)` | nullable; null = unknown unit |
| `sabiroute_request_usage`: new `price_version` | `VARCHAR(64)` | nullable |
| `sabiroute_request_usage`: new `provider_reported_cost_usd` | `NUMERIC(18, 8)` | nullable; written only for `provider_reported` |
| Index | `(created_at, cost_source)` on `sabiroute_request_usage` | — |
| Migration | one appended `SCHEMA_MIGRATIONS` revision; `ADD COLUMN IF NOT EXISTS`; backfill sets `cost_source='unknown'` where a cost column is null, `'actual_config_price'` where `actual_cost_usd` is non-null — **backfill is an UPDATE of a new column only**, no existing column is rewritten | reversible by dropping the new columns |
| Config | optional `price_version` label per deployment; optional `currency` default | absent = today's behaviour (implied USD, no version) |

**API (admin-only, read-only):**

- `GET /admin/cost/reconciliation?since=&until=` — counts and totals by `cost_source`, unknown-cost count, unsettled reservations, estimated-vs-settled differences with the number of affected requests.
- `GET /admin/requests/recent` (existing, phase 15) may expose `cost_source` later; that is a dashboard row, not this phase.
- No mutating endpoint. No public response field changes.

## Security, privacy, licenses

- No prompt text, no response text, no credentials in any cost row or report; the existing telemetry-only rule holds.
- Tenant/budget identity comes from the authenticated principal (D-03); a client-supplied user or project header is never trusted for attribution (catalog §3 lists "forged user/project headers" as a failure mode).
- Reports are admin-scoped with the same authentication as the rest of `/admin/*`.
- No new dependency; `Decimal` arithmetic already used. No LiteLLM `enterprise/` code; license boundary unchanged.
- Money arithmetic uses `Decimal` end to end; no float conversion of stored costs.

## Acceptance tests

| Layer | Test |
|---|---|
| Unit | `cost_source` matrix: known prices → `actual_config_price`; missing input price → NULL + `unknown`; missing output price → NULL + `unknown`; unknown usage → NULL; measured zero tokens → `0` with a real source |
| Unit | `estimate_input_tokens` fails closed for multimodal input (existing contract, re-asserted) |
| Unit | Duplicate settlement is a no-op; second `finalize_usage_event` returns false and writes nothing |
| Integration | Crash between reserve and settle → reconciler reports `unsettled`; no cost is invented |
| Integration | Forged `X-User`/project headers do not change attribution |
| Contract | Migration on populated data: existing rows get `cost_source` defaults without touching other columns; reversibility by dropping new columns |
| Regression | `test_completions_cost_caps.py`, `test_security_budgets_estimation.py`, `test_accounting_lineage.py`, `test_admin_usage_analytics.py` green |
| Privacy | Report payload contains no prompt/response text; scan asserts it |

## Benchmarks

- **Fixtures:** a provider-attempt/fallback fixture set with (a) complete prices, (b) one missing price, (c) unknown usage, (d) mixed attempts, (e) duplicate callback, (f) crash-between-reserve-and-settle.
- **Baseline:** unchanged current cost computation on the same fixtures; compare provenance labels and NULL counts, not just totals.
- **Metrics:** count of unknown-cost rows, reconciliation mismatch count, added write latency, report query latency at 10k/100k rows.
- **Environment:** synthetic only, no live calls (D-06); fixture hash, commit and machine published. Estimates vs reported usage are reported as measured differences, not as accuracy claims.

## Failure modes and rollback

| Failure | Behaviour | Rollback |
|---|---|---|
| Missing or changed price | Cost NULL, `cost_source='unknown'`; never zero | Config fix; no data migration |
| Token estimator mismatch (estimate < actual) | Settlement uses actual when known; the reconciliation report shows the overshoot | Report only; no silent correction |
| Duplicate callback | No-op on the already-finalized row | — |
| Crash between reserve and settle | Reservation remains; reported `unsettled`; never treated as final cost | Reconcile manually or by a later run |
| Currency disagreement | Cost NULL + `unknown`; mismatch counted | Set currency in config |
| Migration failure | Additive DDL is idempotent; nothing else touched | Drop the new columns |

## Dependencies and sequencing

Phase 23 (FS-002) for per-attempt linkage; existing Phases 07, 10, 14, 18. Must land after FS-002, before FS-004's published evidence (drill reports quote cost).

## Estimate

**5 ideal builder-days** (catalog; `PHASE_MAP.md` phase 24), planning figure only.

Assumptions: no provider-reported cost (Q2 default), so `provider_reported` is defined but unused; one engineer; disposable PostgreSQL; no LiteLLM upgrade. If provider-reported cost turns out to exist and is required, add 1–2 days to verify the payload against the pinned version and to add its contract tests.

## Open questions (owner, safe default)

| ID | Question | Safe default |
|---|---|---|
| Q1 | Is USD the only supported unit for v1? | Yes; `currency` nullable, null = unknown, never assumed |
| Q2 | Do we adopt provider-reported cost if LiteLLM 1.110.2 exposes it? | No in phase 24; `provider_reported` stays unused until verified |
| Q3 | What exactly does `price_version` reference — config commit, or an owner-supplied label? | Owner-supplied label written into config; commit id as fallback |
| Q4 | Reconciliation report retention | 90 days, configurable |
| Q5 | May the dashboard show a cost figure at all before phase 24 lands? | No new cost surface in phase 15 |

## Approval

Approved by: SabiRoute owner  Date: 2026-12-05  Conditions: none
