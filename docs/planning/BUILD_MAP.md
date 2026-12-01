> **Status note (added 22 Nov 2026):** sequencing in this map is superseded by `SCOPE_v1.md` (protocol compatibility is in the Kit slice; memory is Slice B under ADR-001). The temporary image links it originally had were replaced with inline Mermaid diagrams (sources in `reference/diagrams/`). Everything else stands unless a newer ADR or FS document says otherwise.

# BUILD_MAP — SabiRoute proposed implementation map

**Evidence snapshot:** repository commit `9f162dede9f1320ec52f6cc654e1269b2e1e7e10`, inspected 2026-11-22. This is a planning proposal, not approval to modify any protected phase, data, deployment, or governance-controlled artifact. Reconcile it with the repository’s current ADR, phase records, and owner authorization before implementation. **No roadmap phase is renumbered.**

## Existing phases and proposed scope

The current README defines Phases 00–20 and distinguishes “complete,” “implemented,” “in progress,” “blocked,” and “planned.” In particular, Phase 13 training is blocked; Phase 14 benchmarking, Phase 15 admin dashboard, Phase 17 security hardening, Phase 18 testing/regression, and Phase 20 production architecture are planned. Phase 19 is implemented as local checks, while hosted Actions remains unverified. [Verified; retrieved 2026-11-22] [1] [2]

| Existing phase | Current repository status | Proposed goal and bounded scope | Deliverables and dependencies | Testable acceptance criteria | Benchmarks/evidence to publish | Key risk and rollback |
|---|---|---|---|---|---|---|
| **02 — Provider expansion** | In progress; 3 of 14 aliases have runtime evidence in the README snapshot. [Verified] [1] | Close deployment-specific capability and failure evidence for the providers actually needed by the first demo. Do not treat a configured alias as operational. | Sanitized capability-evidence records; tests require Phase 11 eligibility metadata. Provider requests require explicit credentials, spend cap, and approval. | Each enabled deployment has a dated success, capability, streaming and failure result or is marked unverified/disabled. No secrets appear in reports. | Success/stream compatibility by deployment; latency and cost only when observed and calculable. No provider-wide claims from a single deployment. | External costs, credential leaks, accidental real-provider retries. Use stub/local tests by default; revoke test keys and remove deployment eligibility if a safe test fails. |
| **05–06 — Fallback engine / health monitoring** | Implemented; unit-tested fallback/cooldown, but live-provider failure injection is not verified. [Verified] [1] | Add a controlled failure-drill harness and breaker-state observability without replacing existing bounded fallback. Add per-deployment concurrency caps only if measured need exists. | Deterministic fault-injection fixtures; metrics for attempts, reason, cooldown transitions; depends on existing request path and route policy. | Injected retryable errors select the next eligible target; permanent errors do not retry; no candidate repeats in one logical request; cooldown expiry restores eligibility; concurrent requests obey any configured cap. | Fallback success, extra attempts, p50/p95 overhead in local tests, duplicate cost avoided, cooldown recovery time. Clearly label synthetic results. | Retry storms, duplicate side effects, degraded streaming semantics. Roll back via feature flag/config to current deterministic fallback; keep provider calls off in CI. |
| **07 — Observability** | Implemented for local stored records/admin endpoints; live-provider telemetry remains unverified. [Verified] [1] | Extend existing request-attempt linkage with cost provenance and versioned route-decision evidence; do not create a parallel logging stack. | Schema/ADR for tariff snapshot, estimate-vs-reported cost, correlation IDs and decision version; retain existing route/usage semantics. Depends on Phase 08 storage choices. | Every attempted provider request links to one logical request and one decision; estimates, reported usage and unknowns are separate; missing prices never become zero-cost facts. | Record completeness, attribution error, cost variance where comparable; telemetry overhead and retention/size. | Increased sensitive-data retention or schema migration. Roll back new columns/tables behind migration-compatible reads; never delete source records to make a demo clean. |
| **08 — PostgreSQL** | Complete for current key/usage storage. [Verified] [1] | If memory is approved, add a minimal opt-in, tenant-scoped memory schema only after threat model and deletion semantics. Avoid adding a vector extension by assumption. | Separate migration/ADR; tables for records, provenance, consent/lifecycle events; decide whether metadata/embeddings need another extension. Depends on Phase 17 design and Phase 20 operating boundary. | Cross-tenant access tests deny by default; deletion is verified across active records and indexes; migration forward/backward behavior is documented and rehearsed on disposable DB. | Search recall/precision and context token overhead on LongMemEval-style tasks only after benchmark fixture is approved. | Persistent sensitive data and irreversible migrations. Keep feature default-off; backup/restore on disposable data; rollback by disabling retrieval and restoring a verified backup. |
| **09–10 — Authentication / budgets and rate limits** | Phase 09 complete; Phase 10 implemented with integration evidence and documented live-path limits. [Verified] [1] | Use trusted key/project identity for cost attribution and memory namespace; do not trust client-supplied user labels for billing or access. Add precedence tests before policy expansion. | API/config changes and adversarial tests; depends on the existing client/admin boundary. | Missing/invalid key is rejected before memory lookup/provider call; budget reservations are released or settled once; tenant/project scope is taken from authenticated principal. | Correct attribution under forged metadata; admission latency; reservation reconciliation. | Lockout or misattribution. Keep existing limits as baseline and disable new budget logic behind a flag. |
| **11–12 — Capability-aware routing / measured deterministic scoring** | Implemented; capability evidence is incomplete; Phase 12 benchmarks are synthetic. [Verified] [1] | Add a source-backed capability evidence registry and expose why a deployment is allowed/unknown/excluded. Preserve `deterministic-v1` until a separately reviewed benchmark approves a change. | Registry fields: capability, claim source, verified date/expiry, deployment/version, test evidence, confidence/status. Depends on Phase 02 and existing configuration. | Unknown capability never counts as supported; expired evidence is visible and cannot silently enable a requirement; route order remains stable when evidence is missing. | False-eligibility rate on fixtures; decision reproducibility; overhead. | Stale provider claims or accidental route starvation. Fall back to current route order/allowlist and restore prior catalog snapshot. |
| **13 — ML-assisted routing** | In progress; 13.3 training and later deployment are blocked by current data-quality gates. [Verified] [1] | **Do not train or enable ML in this proposal.** Preserve existing gates. Add only an approved, read-only outcome capture schema if it closes documented integrity gaps; no manufactured labels, no random routing to create data. | Data-contract ADR; trusted caller provenance; append-only attempt/outcome linkage; human-reviewed audit. Depends on Phases 07, 11–12, 14 and Phase 17 threat model. | Training gate continues to fail closed until temporal pairing, outcome variation, adequate coverage and leakage-safe chronological split pass. Each provider attempt has its own result; unselected deployments get no invented outcome. | Dataset completeness, mismatch counts, provenance coverage, variation and chronological split report; no quality metrics without an approved label. | Poisoned/selection-biased observations and accidental training. Keep training commands inaccessible/default-off; rollback by excluding new records, not falsifying or rewriting history. |
| **14 — Benchmarking** | Planned. [Verified] [1] | Create a reproducible, privacy-safe harness for route policy, memory (if approved), reliability, security and cost overhead. Baseline against unchanged deterministic routing. | Versioned fixtures, workload manifest, scorer protocol, environment manifest, raw result schema. Depends on Phases 05–07, 11–13 and 17. | Every published number can be regenerated from committed synthetic fixtures or explicitly consented sanitized traces; report sample definition and uncertainty; compare same workload/model/version. | Routing decision overhead, p50/p95 latency, provider attempts, calculable cost, memory recall/update/abstention, poisoning outcomes. Synthetic and live results separated. | Misleading comparison or prompt disclosure. Default benchmark is synthetic/local; require approval and a separate budget for provider calls. |
| **15 — Admin dashboard** | Planned. [Verified] [1] | Surface route rationale, evidence freshness, spend provenance, circuit state and (only if separately approved) memory lifecycle controls. | Read-only first; API contracts and role checks before UI writes. Depends on Phases 07, 10–12 and 17. | Dashboard views match API records; secrets and raw prompts are absent by default; unauthorized users cannot enumerate tenants; destructive operations require scoped confirmation and audit. | Page/API latency, record freshness, filter correctness, accessibility smoke results. | UI may imply correctness or expose content. Hide sensitive fields by default; rollback by disabling the dashboard route while preserving API controls. |
| **16 — Private remote access / Tailscale** | Planned. [Verified] [1] | No feature-specific expansion required. Preserve private-network-only assumption for early demos; remote access does not replace application authentication. | Deployment notes and explicit network boundary; depends on Phase 17 access control. | Requests still require valid application identity when arriving over private access; no admin endpoint is publicly exposed in the documented topology. | External surface scan under owner-approved test conditions. | “Private network” mistaken for authorization. Remove remote access and rotate credentials if exposure is found. |
| **17 — Security hardening** | Planned, with baseline controls maintained; full audit and external-scan evidence remain unverified. [Verified] [1] | Threat-model memory poisoning, MCP/tool authorization boundaries, secret mediation, retention, tenant isolation and CI supply-chain controls. Treat prompt injection as residual risk, not solved. | Threat model, dependency/license inventory, secret-flow map, red-team fixtures, audit design; depends on exact plugin/MCP scope. | Negative tests cover cross-tenant reads, poisoned/untrusted memory promotion, unauthorized tool actions, credential leakage, replay and deletion. Release artifacts pass dependency/license review. | Attack success and false-positive rates on a named versioned corpus; secret canary exposure count; no “prevention” claim from one benchmark. | Test corpus overfitting or security theater. Keep risky feature disabled; revert to no memory/no MCP execution and preserve logs. |
| **18 — Testing and regression** | Planned cross-cutting tests already exist; formal phase planned. [Verified] [1] | Convert evaluation and incident cases into deterministic tests; require fixture freshness and no real provider use unless explicitly opted in. | Unit, contract, integration, red-team, migration, regression suites; depends on Phases 05–17. | PR gate runs locally reproducibly; external tests are tagged/skipped with reason; streaming, midstream failure, policy denial, migration and tenant boundaries tested. | Test flake rate, scenario coverage, regression delta. No quality scores without a declared evaluator. | Slow/noisy gates block work or false confidence. Quarantine flaky test with issue and expiry; never silently skip security-critical tests. |
| **19 — CI/CD** | Implemented definition/local execution; hosted Actions unverified; inspected action references are not SHA-pinned. [Verified] [1] [2] | Tighten the existing workflow: pin third-party actions by full commit SHA, lock dependencies, scan licenses/secrets, build a reproducible container, and verify hosted runs. | CI workflow updates; exact action SHAs with version comments; uv lock sync check; artifact digest and release notes. Depends on Phase 17 and existing tests. | CI uses immutable action refs; `uv.lock` is consistent; secret scanning and license inventory pass; hosted workflow run is recorded; rollback tag exists. | Build reproducibility, duration, dependency/license findings, test outcome. | Supply-chain drift or blocked builds. Pin last-known-good action revisions and retain a documented revert commit; do not weaken test gates to green a release. |
| **20 — Production architecture** | Planned. [Verified] [1] | Decide whether memory/context and offline/local mode belong in core gateway, opt-in adapter, or separate client/MCP service. Implement only the smallest approved deployment boundary. | Architecture decision; data retention/deletion plan; backup/restore; migration plan; feature flags; self-host quickstart. Depends on Phases 08, 14, 17–19. | Clean install and upgrade work from documented lockfile; backup/restore validated; privacy defaults are explicit; memory and queued work are off unless configured; rollback is rehearsed. | Install/upgrade time, restore success, process/resource use, measured local-model behavior on stated hardware. | Scope creep and local hardware variability. Keep core routing usable with feature disabled; roll back to the existing request path. |

**Data governance caution:** the README records Phase 13 aggregate integrity issues and says no model has been trained or deployed. That is the repository’s state at the inspected snapshot; re-audit before acting. [Verified; retrieved 2026-11-22] [1]

## Critical path

1. Reconcile current authorization and ADRs, then freeze the exact inspected base/working tree.
2. Establish capability evidence and local deterministic baselines (Phases 02, 11–12, 14).
3. Add controlled failure drills and explicit decision/cost provenance (05–07, 14).
4. Threat-model before any memory, persistent context, or tool-execution boundary (17); only then approve opt-in schema/API work (08, 20).
5. Add regression tests and immutable CI inputs (18–19), followed by a read-only admin surface (15) if it improves operator decisions.
6. Leave ML training and automatic quality claims gated behind Phase 13’s existing data-integrity criteria.

## Rendered diagrams and source files

The following standalone visuals accompany the proposal. The diagrams are Mermaid blocks (rendered by GitHub); their source files are in `reference/diagrams/`. The dependency graph and illustrative timeline below remain directly editable Mermaid blocks in this document.

### Architecture

```mermaid
flowchart TD
  C[Clients: chat apps, IDEs, CLI agents] -->|OpenAI-compatible request| G[SabiRoute API]
  G --> A[Authentication and input policy]
  A --> R[Rate and budget admission]
  R --> CL[Explicit request classification]
  CL --> CAP[Capability eligibility]
  CAP --> H[Passive health and cooldown filter]
  H --> SEL[Deterministic priority or measured scoring]
  SEL --> L[LiteLLM execution client]
  L --> P1[Provider A]
  L --> P2[Provider B]
  L --> P3[Provider gateway]
  P1 --> OUT[Response normalization and settlement]
  P2 --> OUT
  P3 --> OUT
  OUT --> TEL[(PostgreSQL usage and routing telemetry)]
  REDIS[(Redis rate buckets)] -.-> R
  SEL -. future opt-in memory retrieval .-> MEM[(Proposed SabiRoute-scoped memory store)]
  MEM -.-> NOTE[Proposal only; not implemented]
```

*Source file: `reference/diagrams/architecture.mmd`*

### Request pipeline

```mermaid
sequenceDiagram
  autonumber
  participant Client
  participant API as SabiRoute API
  participant Auth as Client-key auth
  participant Admission as Rate/budget admission
  participant Classify as Explicit classification
  participant Router as Capability/health/router
  participant LiteLLM
  participant Provider
  participant Store as Telemetry store
  Client->>API: POST /v1/chat/completions
  API->>Auth: authenticate and enforce body/credential policy
  Auth-->>API: authenticated identity
  API->>Admission: rate and budget checks/reservation
  Admission-->>API: admitted or reject
  API->>Classify: derive declared request type and required capabilities
  Classify-->>API: classification (no prompt-text intent guess)
  API->>Router: route policy + requirements + attempted set
  Router-->>API: eligible deployment and decision evidence
  API->>LiteLLM: one provider attempt
  LiteLLM->>Provider: provider API call
  Provider-->>LiteLLM: response or retryable failure
  alt retryable failure and attempts remain
    API->>Router: select next eligible deployment
    Router-->>API: next deployment or exhausted
  end
  LiteLLM-->>API: final response
  API->>Store: settle usage, budget, and telemetry
  API-->>Client: normalized response
  Note over API,Router: Free Pool allowlist is an additional pre-execution eligibility gate when enabled.
```

*Source file: `reference/diagrams/pipeline.mmd`*

### Roadmap visual

```mermaid
flowchart TD
  P02[Phase 02: provider evidence] --> P11[Phase 11: verified capability matrix]
  P05[Phase 05: fallback failure-injection evidence] --> P06[Phase 06: health and cooldown validation]
  P11 --> P14[Phase 14: reproducible benchmark baseline]
  P06 --> P14
  P14 --> P17[Phase 17: security hardening; redaction and memory threat model]
  P17 --> P18[Phase 18: regression tests for security and memory boundary]
  P14 --> P15[Phase 15: dashboard over verified telemetry]
  P19[Phase 19: CI/CD hardening; pin actions and verify hosted runs] --> P18
  P13[Phase 13: repair data-integrity gates; no ML training until authorized] --> P20[Phase 20: production architecture and operational gates]
  P16[Phase 16: private remote access] --> P20
  P18 --> P20
  P13 --> P20
  P20 --> MEM[Proposed memory/context workstream only after owner scope approval]
  classDef proposed fill:#fff7d6,stroke:#b58500,color:#222
  class MEM proposed
```

*Source file: `reference/diagrams/roadmap.mmd`*

## Mermaid dependency graph

```mermaid
flowchart LR
  A[Governance and ADR recheck] --> B[02 Provider evidence]
  A --> C[17 Threat model]
  B --> D[11 Capability registry]
  D --> E[14 Reproducible benchmark]
  F[05-06 Failure drills] --> E
  G[07 Cost and decision provenance] --> E
  C --> H[08 Opt-in memory schema]
  H --> I[20 Production boundary]
  C --> J[Tool / MCP adapter scope]
  J --> K[18 Security regression suite]
  E --> K
  K --> L[19 CI supply-chain and hosted run]
  G --> M[15 Read-only admin views]
  D --> M
  K --> I
  E -. gated, no training until criteria pass .-> N[13 ML training / evaluation]
```

## Mermaid timeline

```mermaid
gantt
  title Proposed solo-builder sequence (calendar windows are planning placeholders)
  dateFormat YYYY-MM-DD
  axisFormat %d %b
  section Baseline
  Governance and repo evidence freeze :a1, 2026-11-23, 3d
  Provider evidence and benchmark fixture :a2, after a1, 5d
  section Reliability and observability
  Failure drills and decision provenance :b1, after a2, 7d
  Publish synthetic baseline :b2, after b1, 3d
  section Security and optional memory
  Threat model and design review :c1, after b2, 5d
  Memory prototype only if approved :c2, after c1, 7d
  section Release readiness
  Regression and CI supply-chain gates :d1, after c1, 7d
  Admin surface / production decision :d2, after d1, 5d
```

The dates are illustrative sequencing, not a promised delivery schedule. The Mermaid Gantt durations are calendar-day placeholders, not ideal engineering-day commitments. A one-person, part-time schedule will stretch with study, provider access, and review; scope reductions should preserve security and test gates.

## First 30 days

- **Days 1–3:** confirm the canonical branch/commit, active ADR, owner authorization, and allowed scope. Capture current test/benchmark state without changing production data. Write down the demo workload and explicit “not measured” fields.
- **Days 4–8:** verify selected provider capabilities with a spend cap; mark all untested capabilities unknown. Freeze a synthetic request corpus and record the unchanged deterministic-v1 result.
- **Days 9–15:** implement isolated fallback/cooldown failure tests and route-decision trace checks. Keep all provider calls opt-in and separate from CI.
- **Days 16–21:** add cost provenance and budget attribution checks; verify that unknown prices remain unknown and forged client metadata cannot change the authenticated tenant.
- **Days 22–26:** write the memory/tool threat model and deletion/privacy decision log. Do not store real prompts or enable memory yet.
- **Days 27–30:** add SHA-pinned CI action revisions and lockfile/license checks; run hosted workflow; publish a small synthetic benchmark with fixture hash, config version, machine/runtime and limitations.

## Do not build yet

Do not build or claim a learned router, train on the current Phase 13 dataset, or infer quality from HTTP success. Do not automatically replay real prompts to another provider. Do not create a semantic cache for stateful/agent traffic without isolation and false-hit tests. Do not implement a universal tool-call firewall in the completions gateway: tool execution occurs in a client/runtime unless a separately controlled MCP proxy or plugin is in the path. Do not add a vector database, paid evaluator, multi-tenant hosted service, SSO, invoice reconciliation, reseller billing, A2A payments, or automatic “dreaming” until requirements, consent, threat model, and operating cost are approved. These are recommendations based on feasibility and source-backed prior art, not verified market absences. [Inference] [3] [4] [5]

## Decision log — open questions, not blockers for this proposal

| ID | Decision needed | Safe default until decided |
|---|---|---|
| D-01 | What is the canonical target user and demo workflow: one developer/local agent, a small team, or hosted multi-tenant service? | Single local developer; no enterprise claim. |
| D-02 | Does “memory” store only explicitly accepted facts, or raw chat/tool traces too? | No raw prompt/tool capture; explicit opt-in records only. |
| D-03 | Which identity is authoritative for tenant/project attribution and memory scope? | Authenticated SabiRoute key/admin-created project; reject user-supplied identity as authority. |
| D-04 | Is MCP/tool execution within intended scope, and which client/runtime can be controlled? | Do not claim tool enforcement until an actual controlled adapter is specified. |
| D-05 | Should the product remain MIT and self-hosted, or add hosted/enterprise components? | Avoid copying separately licensed material; keep dependencies pinned and run license review. |
| D-06 | What is the approved budget/hardware/provider set for live demos? | Synthetic tests by default; real provider calls require explicit caps and confirmation outside this document. |

## References

[1]: https://github.com/yourfavCHEFP/SabiRoute/blob/9f162dede9f1320ec52f6cc654e1269b2e1e7e10/README.md "SabiRoute README and numbered roadmap at inspected commit"
[2]: https://github.com/yourfavCHEFP/SabiRoute/blob/9f162dede9f1320ec52f6cc654e1269b2e1e7e10/.github/workflows/ci.yml "SabiRoute CI workflow at inspected commit"
[3]: https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html "OWASP AI agent security cheat sheet"
[4]: https://docs.litellm.ai/docs/proxy/caching "LiteLLM caching documentation"
[5]: https://docs.litellm.ai/docs/mcp "LiteLLM MCP gateway documentation"
