# SabiRoute v1 build scope: 12 features plus additions

Prepared 22 November 2026. Base commit `9f162dede9f1320ec52f6cc654e1269b2e1e7e10` (head of `main` on 2026-11-20, verified by cloning the repository). Companion documents: `ADR-001_memory_trust_boundary.md` and `FS-001_agent_protocol_compatibility.md`. Effort figures are ideal builder-days from the planning catalog unless marked as my estimate.

**Status:** Accepted (2026-12-02, owner)

## Goal and proof rule

The goal of this build is to beat OmniRoute and OpenRouter for the target user. That is a goal to prove, not a claim to make. A "better than" statement is allowed only when backed by a dated, reproducible measurement from the Phase 14 benchmark harness, with the commit, config, fixtures and limitations published.

- **Where they lead today.** OmniRoute: breadth of providers, agent integrations, compression, MCP/A2A and memory, plus a very large community (about 89,000 GitHub stars at the 2026-11-22 check). OpenRouter: hosted operations, catalog breadth, billing and enterprise features.
- **Where SabiRoute can credibly win.** (1) Evidence-backed, explainable routing where unknown stays unknown. (2) Memory with provenance and a real trust boundary. (3) Self-hosted control with published, verified evidence instead of marketing counts.

## Decisions adopted (D-01 to D-06)

| ID | Decision |
|---|---|
| D-01 | Target user: a developer or small team using coding agents, self-hosted. |
| D-02 | Memory stores only explicitly accepted facts and short redacted summaries. No raw prompt or tool-trace capture. |
| D-03 | The authenticated SabiRoute key and project are the only identity authority. |
| D-04 | Tool enforcement only through a controlled MCP proxy or client adapter. |
| D-05 | Stay MIT and self-hosted. |
| D-06 | Synthetic tests by default. Live provider calls only under a spend cap set by the owner. |

## Decisions adopted later (D-07, D-08) — 2026-11-30

Recorded after the Stage 3 joint agreement (`artifacts/dashboard-expansion/STAGE-3-AGREEMENT-2026-11-30.md`). Both override standing documents; per `docs/planning/README.md` precedence, they win over `BUILD_MAP.md` and Stage 1's report.

| ID | Decision |
|---|---|
| D-07 | The dashboard Home surface ships **no** Models/On/Auto/Off topology selector, in any form. It is replaced by a count-bearing map filter — `All routes (n)` / `Serving now (n)` / `Needs attention (n)` — sourced from `/admin/health`, with a permanent visible caption stating it filters what the map draws and does not start, stop or reroute traffic. Rationale: three of the four original words already carry other meanings in this product, and copy cannot outrank a label. Any acceptance criterion naming those four modes is amended accordingly. |
| D-08 | The dashboard is built **now**, on `feat/sabiroute-routing-foundation`, including usage analytics, **overriding `BUILD_MAP.md`'s Phase-15 gate** ("dashboard over verified telemetry", sequenced after Phase 02 and depending on Phases 07/10–12/17). Binding constraints, not optional polish: `unknown` is a first-class state rendered as `unknown` (never `0`, never a pass); Quick Start shows a real ✓/✗/unknown checklist; every panel carries an "as of" time and a `Stale` state; every time-series states its visible left edge (first day the ledger recorded); **and the surface is read-only — no mutating endpoints, no lifecycle/exit/restart controls in this slice.** Analytics may render over a near-empty ledger; charts must say so rather than imply otherwise. |

## Scope table

| ID | Feature | Phases | Slice | Ideal days | Verdict |
|---|---|---|---|---|---|
| 1 | Capability evidence and provider-contract registry | 02, 11, 14 | A | 4 | Agree. Ship together with #4. |
| 2 | Fallback failure drills and circuit-breaker state | 05-07, 14, 18 | A | 6 | Agree. Keep small; the value is published evidence, not the retry mechanism. |
| 3 | Cost provenance and budget reconciliation | 07, 10, 14, 18 | A | 5 | Agree. |
| 4 | Explainable route-decision record | 07, 11-12, 14, 15 | A | 4 | Agree. Ship with #1 as one "why this route" feature. |
| 5 | Memory trust boundary and poisoning defense | 17, 08, 09, 14 | B | 10 | Agree. Specified in ADR-001. |
| 6 | Opt-in cross-client memory MVP | 08, 17, 20 | B | 15 | Agree. The wedge is provenance and trust, not "has memory". |
| 7 | Outcome capture API | 07, 13, 14, 18 | Later | 7 | Defer. Phase 13 training is blocked; revisit after Slice B. |
| 8 | Memory lifecycle controls (edit, opt-out, delete, retention) | 08, 17, 18, 20 | B | 8 | Agree. Built inside the memory MVP, not a separate product. |
| 9 | Config-as-code policies and setup CLI | 03-04, 15, 18-19 | Kit | 8 | Raise priority. Onboarding is where OmniRoute is strong. |
| 10 | Tool-call firewall (narrow MCP proxy) | 17, 18, 20 | Later | 15 | Agree with the narrow scope. Test response-side filtering of model-proposed tool calls first (my inference, unverified). |
| 11 | Privacy-bounded shadow evaluation and replay | 14, 17 | Later | 10 | Defer. Keep only the synthetic benchmark harness. |
| 12 | Offline / local-provider mode with durable queue | 17, 18, 20 | Later | 12 | Split. Local-model fallback sooner (small, not yet estimated); durable queue deferred. |

The twelve catalog items total 104 ideal days.

### Additions (mine)

| ID | Addition | Phases | Slice | Ideal days | Notes |
|---|---|---|---|---|---|
| A1 | Agent-protocol compatibility: Anthropic Messages API, OpenAI Responses API, `GET /v1/models`, streaming tool-call fidelity | 01, 09, 10, 11, 14, 18 | Kit | 14-22 (re-estimated 2026-12-03 after discovery) | Specified in FS-001. The repository exposes only `/v1/chat/completions` for model traffic, and no protocol-neutral internal request form existed; building one is now explicit M1 scope. |
| A2 | Prompt-cache passthrough | 01, 07 | Kit | 1-2 (my estimate) | Coding agents send very large prompts. Verified at the pinned LiteLLM version: markers ride inside content blocks that are already forwarded, so the cost is our own translation not stripping them — tests, not features. |
| A3 | OpenTelemetry export | 07, 15 | Kit | 1-2 (my estimate) | Off by default. No prompt content in spans. |
| A4 | Phase 0 hygiene | 17, 19 | 0 | 1-2 (my estimate) | Pin every third-party Action to a full commit SHA, including `claude.yml`; add a `permissions:` block to `ci.yml`; review the `claude.yml` triggers, write scopes and third-party base URL; pin the `uv` image by digest; raise the LiteLLM floor in `pyproject.toml` (the lockfile already pins 1.110.2). |
| A5 | Event webhooks (settlement failure, budget exhaustion, cooldown entry) | 05-07, 09, 10, 17, 18 | Tier B | 4 (my estimate) | Specified in FS-002, accepted 2026-12-04. Three named events, signed delivery off the request path, bounded queue, read-only console surface. |
| A6 | API-key lifecycle: key listing and per-key model allowlist | 04, 09, 11, 15, 18 | Tier B | 5 (my estimate) | Specified in FS-003, accepted 2026-12-04. `GET /admin/api-keys`, nullable `allowed_models` enforced at eligibility, and `GET /v1/models` as its read surface. Resolves the per-key model-access decision left open by the Tier B analysis. |
| A7 | Per-protocol endpoint and alias management | 09, 11, 15, 18 | Tier B | 3.5 (my estimate) | Specified in FS-007, accepted 2026-12-05. A validated `protocol_aliases` config section resolved before the shared namespace on its own protocol only, startup rejection of unknown protocols, unresolvable targets and duplicates, and a read-only `GET /admin/api-endpoints` with a console view. `/v1/models` stays on the shared namespace in v1. |

## Deferrals: agreed

I agree with all eight deferrals in the planning catalog:

| Candidate | Score | Why deferring is right |
|---|---|---|
| Automatic model onboarding / capability metadata | 55 | Auto-discovery without verified probes is unsafe; the capability registry (#1) comes first. |
| Semantic caching for agent traffic | 50 | False-hit and isolation risk; needs negative tests before any default. |
| MCP / skills registry | 49 | No bounded workflow yet. |
| Traffic distillation into small models | 49 | Local compute, data governance and evaluation constraints. |
| Hedged / speculative parallel requests | 48 | Cost and side-effect risk without evidence of need. |
| Tenant RBAC, SSO, compliance pack | 44 | Not needed for D-01; revisit when a team customer exists. |
| Unified batch scheduler | 42 | No async workload yet. |
| Credits, reseller margins, A2A payments | 28 | Contracts, tax, fraud and regulatory review required. |

## Sequencing

| Slice | Contents | Ideal days |
|---|---|---|
| 0 | A4 Phase 0 hygiene | 1-2 (est.) |
| A | Features 1, 2, 3, 4 (evidence and explainability) | 19 |
| Kit | A1, A2, A3 (est. 11-17 together) plus feature 9 (8) | 19-25 |
| B | Features 5, 8, 6 (memory) | 33 |
| Later | Features 10, 7, 11, 12 and local-model fallback | 44+ |

To reach the second demo (Phase 0 + A + Kit + B) the total is 72 to 79 ideal days. At about two working days a week that is roughly 36 to 40 weeks, which is an assumption; replace it with your real availability.

## Demos

1. **After Slice A and the Kit.** Honest-scope demo: a request from Claude Code or Codex through SabiRoute, the "why this route" record with capability evidence, a controlled failure drill, cost provenance with unknowns kept unknown. No memory, no ML-router claim.
2. **After Slice B.** The same memory used from two different agents, then a poisoning attempt blocked live, with the audit record showing which memories were injected. This depends on the gateway sitting in the path of both agents.

## Proof gates per slice

- **A:** published synthetic baseline against unchanged `deterministic-v1`; fixture hash, config version, machine and limitations.
- **Kit:** published compatibility matrix by client and version (tested / untested), translation overhead p50 and p95.
- **B:** poisoning corpus results by attack family with false-positive rate; retrieval precision and recall only where labels exist; context-token overhead; deletion verified across indexes.
- **All:** no "prevention", "best model", savings or market-superiority claim without a dated reproducible protocol.

## Rules carried over

No ML-router training or claim while Phase 13 gates are failing. No "nobody has this" claim without a recorded search. Unknown prices and capabilities stay unknown. All work stays inside the authorized scope; no phase is renumbered.
