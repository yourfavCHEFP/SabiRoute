# Stage 1 — Investigation Report
## SabiRoute Dashboard Expansion, BrewKeg Integration & OmniRoute Feature Adaptation

**Status:** Stage 1 of 5. Investigation only. **Implementation not authorised.**
**Date:** 2026-11-30
**Branch:** `feat/sabiroute-routing-foundation` @ `33d1e5a` (2026-11-27)
**Author role:** Lead
**Nothing in this document authorises code, migrations, dependency, config, or deployment changes.**

Evidence tags follow `docs/planning/README.md`:
`[V]` Verified (read in repo, with path/line) · `[W]` Verified by web fetch · `[I]` Inference · `[U]` Unverified.

---

## 0. Headline findings

1. **There is no dashboard in this repository.** `[V]` `web/` contains exactly three files —
   `index.html`, `styles.css`, `app.js` — and is **SabiChat**, a chat client, not a console.
   `tools/monitor/` is a loopback developer monitor. Dashboards exist only in *other* checkouts
   (`.sabiroute-main`, `.sabiroute-console-v3`). **The dashboard is not on this branch.**
2. **"Recent Requests" does not exist on this branch either.** Per the owner-approved v4.1 spec it
   is a planned bounded in-memory deque (`/admin/requests/recent`) — *not yet built*.
   So "replace Recent Requests" replaces a **spec**, not shipped code.
3. **Zero providers currently have runtime evidence.** `[V]` The single recorded verification
   (`reports/provider_verification.json`, generated **2026-10-10**) tested **one** alias and it
   **FAILED** with `AUTHENTICATION_ERROR`. Config has changed since. **Quick Start cannot
   truthfully advertise a single verified provider today.**
4. **Daily stats and an activity heatmap are supportable — but not from the metrics endpoint.**
   `[V]` In-memory telemetry (`Metrics`, `UsageTracker`) is process-lifetime only and
   `UsageRecord` has **no timestamp**. However a **persisted** per-request ledger exists
   (`sabiroute_request_usage`) with a timezone-aware `created_at` and a `(key_id, created_at)`
   index. The gap is an *aggregate endpoint*, not a data model.
5. **A prior, owner-approved design already exists** — `artifacts/console-v4.1-spec.md`
   (2026-11-28). It independently reached the same "activity over time is deferred" conclusion.
   This directive **supersedes** its §4 (Recent Requests) and **extends** §2 (topology) with the
   four-mode control.

---

## 1. Reference analysis — BrewKeg and OmniRoute

### 1.1 BrewKeg — what is verifiable, and what is not

`[W]` `https://brewkeg.dev/dashboard/setup` resolves to a **login wall**, not a dashboard.
No authenticated content is reachable. `[W]` What *is* publicly visible:

| Visible on the public site | Value |
|---|---|
| Product type | Credit-based, multi-provider LLM reseller ("one key, every provider") |
| Providers named | OpenAI, Anthropic, Google, Meta |
| Pricing | NGN 16,000/mo including 125,000,000 tokens, +5,000,000 bonus, 130,000,000 total |
| Credit policy | "Credit doesn't expire. Use it next week or next year - it waits." |
| Sign-in subline | "Your credit is exactly where you left it." |
| Footer tag | "BREWKEG - credit never expires" |

**Hard limit `[U]`:** the three pages named in the directive — `/dashboard/setup`,
`/dashboard/requests`, `/dashboard/context` — are behind authentication and were **not read**.
Their internal layout, the daily-usage widget and the activity heatmap are therefore
**not verified**. Everything below about those three widgets comes from the directive's own
description plus this public positioning, and is tagged accordingly.

**Category difference that governs the Adopt/Reject decision `[I]`:** BrewKeg is a
*paid reseller whose product is expiry-proof credit*. Its usage surfaces exist to reassure a
customer about a **balance**. SabiRoute is a *self-hosted routing gateway* whose product is a
**routing decision**. Copying BrewKeg's usage screens would import a billing mental model
SabiRoute does not have (D-01, D-05: self-hosted, MIT, no account). SabiRoute should adopt the
*question* ("what did I do recently, and is the trend healthy?") and reject the *frame*
("what is left of my credit").

### 1.2 OmniRoute — verified public surface

`[W]` `https://omniroute.online/` is a **product marketing site**, not a live app; its dashboard
imagery is explicitly labelled "Example data". Verified capabilities:

- One OpenAI-compatible endpoint at `localhost:20128/v1`; accepts OpenAI, Claude, Gemini and
  Responses API formats.
- 394-provider catalog; 22 routing strategies; multi-tier fallback.
- Reliability: provider circuit breaker, connection cooldown, model lockout.
- Dashboard tabs: **Providers, Combos, Analytics, Health, Costs**.
- Analytics panel includes a **"Requests over time" chart**, provider share, model/endpoint
  breakdowns, success rate, median latency, spend split by free/subscription/paid.
- Sidebar **language selector** present.
- 35 client integrations, including **Claude Code and Codex**.
- Local-first SQLite; no OmniRoute account required.

**Most important negative finding `[W]`:** OmniRoute advertises **no interactive topology or
node-graph view**. Its closest element is a static three-column tools to gateway to providers
diagram. SabiRoute's Obsidian topology is therefore **genuinely differentiated**, not copied —
which matters for the "build a coherent product, not a collection of copied components"
constraint.

**Provenance warning `[V]`** from `artifacts/console-v4.1-design-review-20261128.md`: the
earlier OmniRoute reference set was **nine screenshots of one page** (`localhost:20128/home`),
supporting a *shell* inventory only. The dense reference image cited in this directive is not in
this session's context. Any panel-level claim about OmniRoute requires a fresh capture.

### 1.3 What each side contributes to SabiRoute

| Contribution | Source | Verdict |
|---|---|---|
| Daily usage statistics + activity heatmap | BrewKeg | **Adapt** — pattern only; SabiRoute's own data model |
| "Setup" as a first-class home section | BrewKeg | **Adopt** (already in v4.1 §3) |
| Language switching | OmniRoute | **Defer** — see §4 |
| Light/dark toggle | OmniRoute | **Adopt** |
| Exit control from Home | OmniRoute | **Adapt** — maps to lifecycle (§5 of v4.1) |
| Requests-over-time chart | OmniRoute | **Adapt** — becomes Activity Roadmap |
| Interactive provider topology | *neither* | **SabiRoute-native** — the differentiator |
| Credit/balance framing | BrewKeg | **Reject** — wrong product category |

---

## 2. Repository assessment

### 2.1 Frontend (this branch)

| Path | Lines | What it actually is |
|---|---|---|
| `web/index.html` | 74 | SabiChat auth + chat shell. `<title>SabiChat</title>` `[V]` |
| `web/app.js` | 518 | Chat API client, memory-only session token `[V]` |
| `web/styles.css` | 250 | Chat styles `[V]` |
| `tools/monitor/index.html` | 224 | Loopback dev monitor `[V]` |
| `tools/monitor/server.py` | 251 | Routes: `/`, `/bg.jpg`, `/api/state`, `/events` `[V]` |

`[V]` `web/dashboard/` **does not exist**. `artifacts/dashboard-expansion/` existed but was
empty at investigation time (created 2026-11-30 17:29) — this report is its first content.

**Frontend outside this branch `[V]`** (read-only, unmerged):

| Checkout | Files |
|---|---|
| `~/.sabiroute-main/web/dashboard/` | `index.html`, `dashboard.css`, `dashboard.js` |
| `~/.sabiroute-console-v3/web/dashboard/` | above + `landing.html/css/js`; `dashboard.js` is **2,484 lines**, `dashboard.css` **1,342** |

The console-v3 shell is a rail + stage SPA (21-line `index.html`, all rendering in JS). Any
dashboard work therefore starts from **unmerged, externally-held source**, not from this branch.

### 2.2 Backend data sources — the decisive section

**In-memory (lost on restart) `[V]`:**

| Module | Shape | Time-series capable? |
|---|---|---|
| `monitoring/metrics.py` | counters + `_by_model` | **No** — totals only |
| `monitoring/usage.py` | `UsageRecord(model, prompt, completion, total)` | **No** — **no timestamp field** |
| `monitoring/latency.py` | samples, totals, `(observed_at, ms)` tuples, `state_scope_id` uuid | Shapes only; in-memory |

`[V]` `monitoring/usage.py:5-10` — `UsageRecord` carries **no `created_at`**. This alone rules out
a heatmap built on the metrics endpoint.

**Persisted (survives restart) `[V]`:**
Table `sabiroute_request_usage` (`security/store.py:65`):

```
request_id (PK)  key_id (FK)  project_id  created_at(tz)  requested_alias
final_deployment  final_status  prompt_tokens  completion_tokens  total_tokens
failure_category  estimated_input_tokens  reserved_tokens
estimated_cost_usd  actual_cost_usd  routing_decisions(JSON)
feature_schema_version  pre_routing_features(JSON)  usage_source
```

`[V]` Index `ix_sabiroute_request_usage_key_time (key_id, created_at)` at `store.py:88`.
`[V]` Store implementation is **Postgres-only** (`PostgresApiKeyStore`, SQLAlchemy Core, with
versioned schema migrations — `applied_schema_revisions`, `_apply_schema_migrations`).

**This is the single most important technical fact in the report.** Per-request rows with a
timezone-aware timestamp, token counts, cost, and routing decisions **already exist**. A daily
usage series and a 365-day heatmap are derivable. What is missing is aggregation, not storage.

### 2.3 Existing admin API surface

`[V]` All under `/admin`, admin-key protected (`require_admin_key`), `api/admin.py`:

| Endpoint | Returns | Suitable for Home? |
|---|---|---|
| `GET /admin/health` | health snapshot | Yes |
| `GET /admin/metrics` | in-memory counters | Yes (no history) |
| `GET /admin/latency` | in-memory per-model ms | Yes (no history) |
| `GET /admin/errors` | failure counts | Yes |
| `GET /admin/usage` | in-memory token totals by model | Yes (no history) |
| `GET /admin/api-keys/{id}/usage` | **persisted** events, `limit<=100`, `offset` | **Partial** |
| `GET /admin/api-keys/{id}/budget` | per-period token + cost usage | **Partial** |
| `POST/PUT/DELETE` api-keys, budget, rate-limit | mutations | Out of Home scope |

`[V]` `admin.py:281-331` — `client_usage_events` is **per-key, paginated, no date range, no
aggregation**. `[V]` `store.py:1524-1532` — `list_usage_events(key_id, *, limit, offset)` filters
on `key_id` only.

**Gap statement (precise):** to render "today's requests, tokens, cost" and a 365-day heatmap the
backend needs an **aggregate, cross-key, date-ranged query**. It does not have one. The index is
key-leading, so a global by-day scan would not use
`ix_sabiroute_request_usage_key_time` efficiently at volume.

### 2.4 Provider registry

`[V]` `config/config.yaml` (298 lines) declares **14 aliases**:
`sabiroute-openai`, `-gemini`, `-groq`, `-together`, `-deepinfra`, `-kimi`, `-minimax`,
`-cloudflare`, `-openrouter`, `-huggingface`, `-cerebras`, `-nvidia`, `-cohere`, `-pollinations`.

`[V]` `reports/provider_verification.json` — **generated 2026-10-10**:
`total: 1, passed: 0, failed: 1, skipped: 0`. The one result is `sabiroute-together`, status
`FAIL`, `error_type: AUTHENTICATION_ERROR`, `"Invalid API key provided"`.

`[V]` `git log`: commit `f977305 "fix(config): repair retired nvidia model and invalid pollinations
model"` landed **after** that report. So even the tested configuration is stale.

> **Correction to carry into the team record:** any statement that "3 of 14 aliases have runtime
> evidence" is **not supported by this repository**. On the evidence present, **0 of 14** are
> verified. This is a correction, not a new claim.

### 2.5 Governance constraints that bind this directive

| Source | Constraint | Effect on this work |
|---|---|---|
| `SCOPE_v1.md` D-06 `[V]` | "Live provider calls only under a spend cap set by the owner." | **I will not run live provider tests.** Verification needs an owner-set cap first. |
| `SCOPE_v1.md` D-01 `[V]` | Target user: developer/small team, self-hosted. | Argues against expensive i18n and billing-style surfaces. |
| `SCOPE_v1.md` D-05 `[V]` | Stay MIT, self-hosted. | No account, no credit balance concept. |
| `APPROVALS.md` `[V]` | No slice starts until its document is **Accepted**; only the owner accepts. | Design approval is not build authorisation. |
| `BUILD_MAP.md:117` `[V]` | "**Phase 15: dashboard over verified telemetry**". | Dashboard is sequenced *after* Phase 02 provider evidence — which is currently absent. |
| `docs/planning/README.md` `[V]` | Precedence: owner decisions > ADR/FS > SCOPE_v1 > BUILD_MAP > BUILD_GUIDE. | Owner's current directive outranks all of the above. |

---

## 3. Stop conditions triggered

The planning README's stop conditions require stopping and reporting rather than forcing the plan.
Three are active:

1. **`[U]` BrewKeg's authenticated pages are unreadable.** The directive requires a BrewKeg
   feature breakdown from three named dashboard pages; they sit behind a login wall. I have not
   invented their contents.
2. **`[V]` The dashboard is not on this branch.** The target surface for "replace Recent
   Requests" and "integrate into Home" does not exist here. Choosing a location (build fresh on
   this branch vs. continue the unmerged console-v3 line) is an **owner decision**, not mine.
   I will not merge, rebase or reset to bridge this — standing instruction.
3. **`[V]` Quick Start cannot name a verified provider.** Deliverable 6 requires "all genuinely
   supported providers". On current evidence that set is **empty**, and D-06 blocks the live
   test that would populate it.

---

## 4. Preliminary feature decision matrix

Recorded now so the decision is auditable; **not** the final matrix (that follows the team's
independent assessments in Stage 3).

### 4.1 BrewKeg-derived

| Feature | Decision | Technical reason |
|---|---|---|
| Daily usage statistics on Home | **Adopt** | `sabiroute_request_usage.created_at` + token/cost columns make it derivable `[V]` |
| Activity heatmap on Home | **Adapt** | Data exists; requires a new **aggregate** endpoint + a `created_at`-leading index. Not a chart exercise. `[V]` |
| Credit/balance display | **Reject** | Wrong product category (D-01, D-05); SabiRoute has no account or credit `[I]` |
| Setup page as Home section | **Adopt** | Already specified in v4.1 §3; matches "usable in under a minute" `[V]` |

### 4.2 OmniRoute-derived

| Feature | Decision | Technical reason |
|---|---|---|
| Light/dark toggle from Home | **Adopt** | CSS custom-property swap; no backend; must persist and respect `prefers-color-scheme` `[I]` |
| Exit icon from Home | **Adapt** | OmniRoute "exit" = leave session. SabiRoute is local-first, so this maps to the **already-specified** lifecycle controls (v4.1 §5), which need three gates and two mutating endpoints — **not** a pure UI change `[V]` |
| Language switching | **Defer** | No i18n framework, no message catalogue, no locale routing in repo `[V]`. Against D-01 target. Cost is a cross-cutting refactor of every string, including server messages. |
| Requests-over-time chart | **Adapt** | Becomes the **Activity Roadmap** (deliverable 7) — same data, different information hierarchy `[V]` |
| Sidebar shell / active-pill nav | **Adopt** | v4.1 design review already specified active pill **plus** a 2px left rail for colour-blind safety `[V]` |
| Interactive topology | **Reject as "copied"** | OmniRoute advertises no such view `[W]`; this is SabiRoute-native work, not adaptation |
| 22 routing strategies, 394 providers | **Reject** | Out of scope; SabiRoute's strategy set is its own and Phase-gated `[V]` |

### 4.3 The four topology modes — preliminary semantics

The directive requires Models / On / Auto / Off to be **user-selectable** and to **never imply a
routing change when only the visualisation changed**. Preliminary position:

- These are **view-state selectors**, not routing controls. There is no backend field to bind them
  to today `[V]` — no per-alias `enabled` flag exists in `config/config.yaml`, and no endpoint
  mutates routing enablement `[V]`.
- Therefore **"Off" must not mean "disabled in routing."** It must mean *hidden from the view*.
  The moment a mode is read as a routing toggle, the product lies. This is the highest-risk item
  in the whole design and belongs in the joint agreement, not a unilateral choice.
- Full semantics + the Obsidian motion specification are deliverable 8 and will be drafted in
  Stage 3 with dev.design leading.

---

## 5. What is blocked, and on what

| # | Blocked item | Blocked on | Can I proceed without it? |
|---|---|---|---|
| B1 | BrewKeg per-page feature breakdown | Authenticated access **or** owner confirming description-only analysis | Yes, if description-only is accepted and labelled `[U]` |
| B2 | Home UI target surface | Owner decision: fresh build on this branch vs. continue console-v3 line | No — it determines every file path |
| B3 | Quick Start "genuinely supported providers" | Owner-set spend cap (D-06) to run verification | Partly — I can ship a *status-honest* Quick Start that reports configuration vs. verified state |
| B4 | Dense OmniRoute reference (7th image) | Re-supply in this session | Yes — the v4.1 design review already supplies a shell inventory |

---

## 6. Recommended sequencing

1. **Owner resolves B1 and B2** (facts and policy, not approvals).
2. **Stage 2** — three independent assessments (dev.design, Advisor, dev.build) against *this*
   evidence, each written without seeing the others', so disagreements are real.
3. **Stage 3** — joint agreement; Lead resolves disputes on evidence and records dissent.
4. **Stage 4** — owner approval. Work stops there and waits.
5. **Stage 5** — builder mobilisation only after explicit approval.

---

## 7. Change log

| Date | Stage | Change |
|---|---|---|
| 2026-11-30 | 1 | Investigation opened. Repo, frontend, backend, provider and governance evidence gathered. BrewKeg and OmniRoute public surfaces fetched. Four stop conditions assessed (three active). |
