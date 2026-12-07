# TBR-17: Playground, radar and search-tools (row 10) — **Accepted**

- **Status:** **Accepted (2026-12-07, owner — signature page `TBR-14-TBR-17-SIGNATURE.md`).**
- **Depends on:** TBR-10 memory storage + phase 34 durable lifecycle (Accepted 2026-12-06), `src/sabiroute/api/insights.py` (TBR-02 read-only aggregation), `GET /admin/routing/health`, `GET /admin/costs`, `GET /admin/capabilities`.
- **Closes:** Tier B §3 row 10's remaining three surfaces. Memory shipped under TBR-10/FS-006; playground, radar and search-tools are what is left.

## Problem

Row 10 bundled four console surfaces. Memory is built. The other three are absent, and each answers a question the console currently cannot:

| Surface | Operator question it answers | Today |
|---|---|---|
| **Radar** | "What is every deployment's live state in one place — health, cooldown, price, capabilities — without opening five views?" | Four separate endpoints, no joined view |
| **Search-tools** | "Which deployments can actually do *this* — tools, JSON mode, vision, long context — and what does each cost?" | `capabilities.py` exists but is not queryable by an operator |
| **Playground** | "Send one request by hand and see exactly what the gateway did with it." | Only `curl` |

## Design — read-first, one metered write

### Radar (`GET /admin/radar`) — read-only

1. One aggregated read over existing state: per deployment, `{deployment, model, provider, healthy, observed, success, failure, cooldown_remaining_s, exclusion_reason, input_per_1m, output_per_1m, capabilities}`.
2. **Composed, not stored.** Every field comes from an existing source (`routing/health.py`, `config`, `cost.py`, `capabilities.py`); radar adds no state and writes nothing.
3. **Honest nulls:** an unknown price is `null` (rendered `—`, never `0`); an unobserved deployment is `observed: false, healthy: null`, never `healthy: true`.
4. Concurrency gates, where shown, are **one row per gate with its own denominator** — never summed (the Tier D §7.1 rule).

### Search-tools (`GET /admin/tool-catalog`) — read-only

5. A queryable, read-only index over the **existing** tool/capability registry: filter by capability, provider, min context, max output, price-known, health. No new storage; built from the same snapshot radar uses.
6. Search over memory already exists (`GET /admin/memory/search`, FS-006). This spec does **not** duplicate it; the tool catalog links to it.

### Playground (`POST /admin/playground`) — the only write, metered, not the routing path

7. An admin-only endpoint that takes one `InternalRequest` and runs it through the **normal** gateway path — same auth domain, same budget meter, same settlement, same decision record. It is a client of the gateway, not a shortcut through it.
8. **Marked as not the routing path**: the response carries `x-sabiroute-playground: 1` and the decision record is tagged `surface: playground`, so the traffic is never counted as production routing traffic in any aggregate.
9. **Budget-metered per call**, with a hard per-request cap (`playground.max_tokens_cap`, default 4096) and a per-tenant hourly cap (`playground.max_calls_per_hour`, default 60). Exceeding either is a refusal, not a truncation.
10. **Off by default.** `playground.enabled: false`; off means 404.

## Non-goals

No prompt library, no prompt versioning, no saved sessions, no streaming playground in slice 1, no multi-turn playground beyond what TBR-13 conversations already governs, no eval scoring, no chaos/parallel fan-out (that is A7 and stays out), no new storage, no console write beyond this one endpoint.

## Owner decisions

- **D-17-A:** radar and search-tools are **read-only, composed from existing state**; no new tables, no caching layer. **Recommended: yes.**
- **D-17-B:** playground is a **normal gateway client** — metered, settled, tagged, never a policy bypass. **Recommended: yes.**
- **D-17-C:** playground off by default, 404 when off, hourly and per-request caps. **Recommended: yes.**
- **D-17-D:** unknown price renders `null`/`—`, never `0`; unobserved health renders `null`, never `true`. **Recommended: yes.**
- **D-17-E:** concurrency gates are never summed into one number. **Recommended: yes.**

## Acceptance tests

- Radar returns one row per configured deployment with no new persisted state; a restart loses nothing because nothing was stored.
- An unobserved deployment renders `observed: false`/`healthy: null`; an unpriced one renders `input_per_1m: null`.
- Search-tools filters are exact: a deployment lacking `tools` never appears in a `tools: true` query.
- With `playground.enabled: false` the route 404s and no provider call is made.
- A playground call appears in `/admin/requests` with `surface: playground` and its true settlement; it does not enter any production aggregate.
- A playground call beyond the hourly cap is refused before any provider attempt, with no settlement record.
- The console issues no mutating call on any view load or poll other than an explicit playground submit.
- Full suite, `ruff` and `mypy` clean.

## Approval

Accepted 2026-12-07. Owner signed in `docs/planning/TBR-14-TBR-17-SIGNATURE.md`; recorded in `APPROVALS.md`.
