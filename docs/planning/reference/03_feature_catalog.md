> **Reference only. Look up sections on demand.** All 20 weighted scores were recomputed and match. Effort estimates are builder estimates, not measurements.

# 03 — Feature catalog, novelty checks, ranking, and engineering deep dives

**Research retrieved:** 2026-11-22. Repository facts refer to SabiRoute commit `9f162dede9f1320ec52f6cc654e1269b2e1e7e10`. This is engineering/product analysis, not legal advice. Every market comparison is bounded by the listed searches and inspected primary sources; “not found” is never a universal absence claim.

## Existing constraints and score method

SabiRoute already has deterministic routing, capability/health filtering, bounded fallback, API-key auth, budgets/rate limits, telemetry and a numbered Phase 00–20 roadmap. ML training is gated: the inspected README records unresolved data-integrity issues, no outcome variation, no valid chronological split, and no trained/deployed model. The feature ideas below are additions or refinements; none should bypass the current Phase 13 gate. [Verified; retrieved 2026-11-22] [1]

Each dimension is rated 1–5. A 5 means high user pain, strong differentiation, high strategic value, high solo feasibility, short time-to-demo, or (for the risk dimension) relatively low legal/implementation/security risk. One means the opposite. **Total = Σ(rating × weight ÷ 5)**. Weights total 100: user pain 25; differentiation vs OpenRouter/OmniRoute 20; investor/moat hypothesis 20; solo-builder feasibility 15; time-to-demo 10; legal/risk 10. These are subjective prioritization judgments, not user research, investor feedback, or competitor performance results. OmniRoute’s exact identity is unresolved pending primary-source verification, so differentiation scores against it are provisional and should be revisited once identified. [Inference]

## Candidate novelty checks and exact search strings

| # | Candidate | Novelty status in inspected sources | Searches run (exact query strings or search descriptions) |
|---:|---|---|---|
| 1 | Capability evidence and provider-contract registry | **Partially exists:** SabiRoute has Phase 11 capability filtering and a deployment evidence matrix; OpenRouter and routing projects expose routing/performance signals. A normalized, expiry-aware evidence registry was not established as unique. [Verified/Inference] | `LLM routing cascades hedged requests classification official documentation router`; `RouteLLM routing large language models cascade paper`; `LLM semantic router classification routing GitHub official`; `site:openrouter.ai/docs routing fallbacks privacy pricing keys`; inspected SabiRoute `docs/capabilities.md`/README, OpenRouter traffic-routing docs and LiteLLM routing docs. [1] [2] [3] |
| 2 | Fallback failure drills and circuit-breaker state | **Exists:** bounded retries, cooldowns and circuit-breaker mechanisms are established in SabiRoute, provider SDKs and Resilience4j. The opportunity is verified fault-injection and operational evidence, not the primitive. [Verified] | `official docs circuit breaker retries offline network AI agent SDK resilience`; `site:docs.anthropic.com API errors retries SDK timeout official`; `site:docs.couchdb.org replication offline first sync conflicts`; `scholarly paper resilient distributed systems circuit breaker offline networking`. [4] [5] |
| 3 | Cost provenance and budget reconciliation | **Partially exists:** LiteLLM, Helicone and Portkey document budgets, spend tracking and cost analytics. A conservative per-attempt ledger that preserves estimate/provider report/unknown as separate facts is a candidate refinement, not claimed market-first. [Verified/Inference] | `LLM gateway official pricing budgets caching batching FinOps LiteLLM Portkey Helicone`; `LLM API cost management official docs budgets caching batching observability`; `site:docs.litellm.ai budgets spend tracking caching batch official`; `site:portkey.ai/docs budgets cache batch cost official`; `site:docs.helicone.ai cache cost budget official`. [6] [7] |
| 4 | Explainable route-decision record | **Partially exists:** SabiRoute already stores decision records/score breakdown; some routers expose routing metadata. An immutable, policy-versioned explanation that links eligibility, cost and provider attempts is a strengthening, not a novelty assertion. [Verified/Inference] | `LLM routing cascades hedged requests classification official documentation router`; `LLM semantic router classification routing GitHub official`; `site:openrouter.ai/docs routing fallbacks privacy pricing keys`; `LLM gateway observability evaluations replay shadow evaluation leaderboard official docs`. [1] [2] [8] |
| 5 | Memory trust boundary and poisoning defense | **Partially exists:** OWASP guidance, PerMIT research, and memory/agent systems address portions of provenance and safety; no universal end-to-end defense is established. Treat as measurable risk reduction, not injection prevention. [Verified] | `AI agent security prompt injection tool firewall memory isolation audit secrets MCP gateway docs`; `official documentation AI gateway security prompt injection MCP secrets audit memory firewall`; `scholarly prompt injection defenses tool use agent security memory poisoning audit paper`; `site:docs.litellm.ai security virtual keys audit logs MCP gateway guardrails official`; arXiv search `memory poisoning LLM agents`. [9] [10] |
| 6 | Opt-in cross-client memory MVP | **Exists:** Mem0, Letta, LangGraph/LangChain and claude-mem provide persistent memory/context patterns; gateway-native integration with strict opt-in is not claimed unique. [Verified] | `agent memory context engineering official docs memory products`; `official docs Mem0 memory platform features pricing self hosted`; `official docs Letta memory agent memory pricing`; `official docs LangGraph memory persistence context engineering`; `LongMemEval benchmark long-term conversational memory paper`; `site:docs.mem0.ai memory API filters security pricing MCP`. [11] [12] [13] |
| 7 | Outcome capture API for future evaluation | **Partially exists:** SabiRoute already records attempt-level operational outcomes and Phase 13 data foundations; LangSmith/Langfuse document online/offline evaluation. A consented, typed client-quality signal is an extension, not a current model-training entitlement. [Verified/Inference] | `LLM gateway observability evaluations replay shadow evaluation leaderboard official docs`; `site:docs.langchain.com langsmith evaluation online evaluators playground datasets experiments tracing`; `site:langfuse.com/docs evaluation dataset experiments prompt replay tracing`; `LLM evaluation tracing replay scholarly paper benchmark leaderboard agents`. [1] [14] |
| 8 | Memory lifecycle controls: edit, opt-out, delete, retention | **Exists in components:** Mem0 documents memory CRUD; Letta documents inspectable/editable persistent memory. A verified deletion/retention contract across SabiRoute’s stores remains a design task. [Verified/Inference] | `site:docs.mem0.ai memory API filters security pricing MCP`; `site:docs.letta.com memory MCP security pricing self hosted`; `agent memory context engineering official docs memory products`. [11] [12] |
| 9 | Config-as-code policies and setup CLI | **Exists in components:** Azure AI Gateway, LiteLLM, Kong and Portkey document CLI/config/policy patterns. SabiRoute-specific local-to-prod parity and safe preview would need validation. [Verified/Inference] | `official docs AI gateway CLI IDE MCP config as code policies developer experience`; `site:ai.gateway.azure.com/docs quickstarts cli infra as code coding agent IDE Azure AI Gateway`; `site:docs.litellm.ai MCP Cursor config.yaml CLI policies GitHub official LiteLLM`; `site:developer.konghq.com AI Gateway kongctl declarative configuration GitOps pricing`. [15] [16] [17] |
| 10 | Tool-call firewall across controlled MCP/client execution | **Partially exists:** LiteLLM MCP permissions and GitHub Agentic Workflows’ isolation/approval controls are prior art. A chat gateway alone cannot universally intercept tool execution. [Verified] | `AI agent security prompt injection tool firewall memory isolation audit secrets MCP gateway docs`; `official documentation AI gateway security prompt injection MCP secrets audit memory firewall`; `site:docs.litellm.ai security virtual keys audit logs MCP gateway guardrails official`; `Model Context Protocol developer experience configuration policy infrastructure paper`. [9] [18] |
| 11 | Privacy-bounded shadow evaluation/replay | **Exists:** LiteLLM documents production-traffic shadow evaluation; LangSmith/Langfuse evals; Helicone replay; Portkey canary testing. Novelty must be in safe integration/workflow, not shadow testing itself. [Verified] | `LLM gateway observability evaluations replay shadow evaluation leaderboard official docs`; `AI gateway routing observability evaluations replay official documentation LiteLLM Portkey Helicone`; `site:docs.langchain.com langsmith evaluation online evaluators playground datasets experiments tracing`; `site:docs.helicone.ai sessions experiments evaluations leaderboard observability`; `site:docs.portkey.ai observability traces evaluations replay gateway`. [8] [19] |
| 12 | Offline/local-provider mode with durable queue | **Partially exists:** CouchDB/PouchDB and delay-tolerant networking provide durable sync/store-and-forward; provider SDK retries exist. Safe durable agent-request replay with idempotency and user-visible states was not found in the cited sources. [Verified, bounded] | `official docs circuit breaker retries offline network AI agent SDK resilience`; `site:docs.anthropic.com API errors retries SDK timeout official`; `site:docs.couchdb.org replication offline first sync conflicts`; `offline-first distributed systems intermittent connectivity scholarly study`. [4] [5] |
| 13 | Semantic caching for agent traffic | **Exists:** LiteLLM/Helicone document exact and semantic caching; agent-specific false-hit risk is explicit. Not prioritized until safe isolation and benchmark evidence exist. [Verified] | `LLM gateway official pricing budgets caching batching FinOps LiteLLM Portkey Helicone`; `site:docs.litellm.ai budgets spend tracking caching batch official`; `site:docs.helicone.ai cache cost budget official`. [3] [6] |
| 14 | Hedged/speculative parallel requests | **Partially exists:** generic gRPC request hedging is documented; OpenRouter/LiteLLM/Portkey sources reviewed show routing/fallback/retry, not confirmed model-level parallel hedging. “Not found” is bounded to those sources. [Verified, bounded] | `LLM gateway hedged requests official docs parallel requests hedge timeout`; `hedged requests LLM inference scholarly paper`; `LiteLLM hedged requests documentation`; `LLM routing cascades hedged requests classification official documentation router`. [2] [20] |
| 15 | Unified batch scheduler | **Exists in parts:** provider-native batches and Portkey managed batching are documented. Solo-builder priority is low until an async workload/customer exists. [Verified] | `LLM API cost management official docs budgets caching batching observability`; `LLM batch API 50% discount official pricing OpenAI prompt caching`; `site:portkey.ai/docs budgets cache batch cost official`. [6] [21] |
| 16 | MCP/skills registry | **Exists in parts:** Azure, LiteLLM, Microsoft MCP Gateway and Coder document MCP discovery/management. Avoid maintaining a registry/catalog before a bounded user workflow is known. [Verified] | `official docs AI gateway CLI IDE MCP config as code policies developer experience`; `official LLM proxy gateway MCP CLI config policies GitHub documentation`; `Model Context Protocol developer experience configuration policy infrastructure paper`. [15] [16] [18] |
| 17 | Tenant RBAC, SSO and compliance pack | **Exists:** LiteLLM Enterprise and Portkey document tenancy/RBAC/SSO/audit; Cloudflare documents account-level controls. These are not broad novelty claims. [Verified] | `official docs AI gateway multi tenancy RBAC SSO governance LiteLLM Portkey Helicone`; `official documentation enterprise SSO RBAC compliance multi tenant AI gateway self hosted`; `site:docs.portkey.ai/docs Portkey routing caching MCP observability BYOK pricing self hosted enterprise limits`; `site:docs.litellm.ai/docs proxy routing caching MCP observability BYOK SSO pricing self hosted limits`. [22] [23] |
| 18 | Automatic model onboarding/capability metadata | **Exists/partial:** providers publish catalogs and gateways have config/metadata; validating deployment-specific capability evidence is not inferred from a model name. Auto-discovery without verified probes can be unsafe. [Verified/Inference] | `official docs AI gateway CLI IDE MCP config as code policies developer experience`; `LLM routing cascades hedged requests classification official documentation router`; `official LLM proxy gateway MCP CLI config policies GitHub documentation`. [2] [15] |
| 19 | Traffic distillation into small/local models | **Exists as a research/product area; deferred:** not sufficiently validated for this user’s local compute, data governance and evaluation constraints. No “free savings” claim. [Inference] | `LLM inference prompt caching batching cost optimization scholarly paper`; `LLM inference batching cost optimization continuous batching paper vLLM PagedAttention`; `LLM routing large language models cascade paper`. [24] |
| 20 | Credits, reseller margins, A2A payments | **Exists as an ecosystem/business pattern in pieces; defer:** requires provider contracts, billing, fraud, tax, accounting and regulatory review; no monetization facts inferred. [Inference] | `site:openrouter.ai/docs pricing fees credits BYOK`; `official docs AI gateway multi tenancy RBAC SSO governance LiteLLM Portkey Helicone`; `Model Context Protocol developer experience configuration policy infrastructure paper`. [25] |

## Weighted ranking of all candidates

Scores are normalized to 100 using the formula above. Ratings are shown in this order: **pain / differentiation / investor-moat hypothesis / solo feasibility / demo speed / low risk**. Tie order is a planning choice, not statistical precision.

| Rank | Candidate | Ratings | Score /100 | Decision |
|---:|---|---|---:|---|
| 1 | Capability evidence and provider-contract registry | 4 / 3 / 4 / 5 / 4 / 5 | **81** | Top 12 |
| 2 | Fallback failure drills and circuit-breaker state | 5 / 3 / 4 / 4 / 4 / 4 | **81** | Top 12 |
| 3 | Cost provenance and budget reconciliation | 5 / 3 / 4 / 4 / 4 / 4 | **81** | Top 12 |
| 4 | Explainable route-decision record | 4 / 3 / 4 / 4 / 4 / 4 | **76** | Top 12 |
| 5 | Memory trust boundary and poisoning defense | 4 / 5 / 5 / 2 / 2 / 2 | **74** | Top 12, security-first prototype only |
| 6 | Opt-in cross-client memory MVP | 4 / 4 / 4 / 2 / 2 / 3 | **68** | Top 12, opt-in prototype only |
| 7 | Outcome capture API for future evaluation | 3 / 4 / 5 / 3 / 2 / 2 | **68** | Top 12, data integrity first |
| 8 | Memory lifecycle controls: edit, opt-out, delete, retention | 4 / 3 / 3 / 3 / 3 / 4 | **67** | Top 12 |
| 9 | Config-as-code policies and setup CLI | 3 / 3 / 3 / 4 / 4 / 4 | **67** | Top 12 |
| 10 | Tool-call firewall across controlled MCP/client execution | 4 / 4 / 5 / 1 / 1 / 1 | **63** | Top 12, only for a controlled executor |
| 11 | Privacy-bounded shadow evaluation/replay | 3 / 3 / 4 / 2 / 2 / 2 | **57** | Top 12, synthetic/local first |
| 12 | Offline/local-provider mode with durable queue | 3 / 4 / 3 / 2 / 2 / 2 | **57** | Top 12, narrow opt-in queue |
| 13 | Automatic model onboarding/capability metadata | 3 / 3 / 3 / 2 / 2 / 3 | **55** | Defer; evidence-first manual registry is safer |
| 14 | Semantic caching for agent traffic | 3 / 2 / 2 / 3 / 3 / 2 | **50** | Defer; correctness/privacy risk and prior art |
| 15 | MCP/skills registry | 3 / 2 / 3 / 2 / 2 / 2 | **49** | Defer; catalog maintenance and integration burden |
| 16 | Traffic distillation into small/local models | 2 / 4 / 4 / 1 / 1 / 1 | **49** | Defer; hardware/data/evaluation constraints |
| 17 | Hedged/speculative parallel requests | 3 / 3 / 3 / 1 / 1 / 2 | **48** | Defer; duplicates cost and complex streaming semantics |
| 18 | Tenant RBAC, SSO and compliance pack | 3 / 2 / 3 / 1 / 1 / 2 | **44** | Defer; mature competitors and substantial assurance burden |
| 19 | Unified batch scheduler | 2 / 2 / 2 / 2 / 2 / 3 | **42** | Defer; provider-native/managed alternatives exist |
| 20 | Credits, reseller margins, A2A payments | 1 / 2 / 2 / 1 / 1 / 1 | **28** | Reject for current build stage; legal/contract scope and no validated demand |

### Why the rejected ideas wait

The lower-ranked items have visible prior art or demand prerequisites that are not established for SabiRoute. Semantic caching risks wrong-answer reuse across tenants or stateful agent calls; prioritize an evidence ledger first. Hedging sends duplicate requests and complicates streaming, cancellation, budgets and side effects. Batching adds asynchronous job lifecycle and is less useful without a known batch workload. An MCP registry creates a continuing catalog/security-maintenance burden. SSO, compliance, and broad tenancy require product/support investment and cannot be earned by adding a login screen. Automatic onboarding must not equate provider metadata with verified capabilities. Distillation and A2A payments are research/market directions rather than near-term solo-builder work. These are prioritization inferences, not claims that the functions are universally absent or worthless. [Inference] [3] [6] [15] [22] [24]

## Deep dives: selected top 12

The estimates below are **ideal focused engineering days for one experienced Python builder**, including a small test/doc slice but excluding learning, school schedule, provider approval, external security review, investor polish, deployment support, and unexpected repository rework. Calendar duration will be longer. Dependencies listed below refer to an implementation proposal; they do not authorize execution.

### 1. Capability evidence and provider-contract registry — 81/100

**Problem.** Configured models are not necessarily reachable or verified for chat, streaming, tool use, context size, or structured output. SabiRoute’s README explicitly distinguishes configured from operational and says only a subset of deployments had runtime evidence at the inspected snapshot. [Verified; retrieved 2026-11-22] [1]

**Benefits and measurable metrics.** Users see why a route is eligible; investors see falsifiable deployment evidence rather than provider-name assumptions; operations can detect stale evidence. Measure capability-evidence coverage, expired-evidence count, false eligibility in tests, and added decision latency. Do not invent a target before the initial catalog baseline. [Inference]

**How / pipeline.** A read-only catalog joins capability claims with source, test artifact, verification timestamp, expiry, deployment identity and status. At request time, capability filtering consumes only verified, non-expired entries; unknown remains unknown. Plugs at Phase 11 capability filter after explicit classification and before health/selection.

**Data model.** `deployment_capability(deployment_id, capability, status, source_uri, evidence_id, verified_at, expires_at, runtime_version, test_id)`; index `(deployment_id, capability, status, expires_at)`. Store evidence hash and safe summary, not credentials or prompts.

**API/config.** Extend admin read endpoints and startup config validation; add an operator command for a controlled probe only if separately approved. Default probe calls off; require per-provider allowlist and spend cap.

**Dependencies/licenses.** Reuse existing PostgreSQL/config/Python stack and public provider metadata; no new runtime dependency needed. Preserve SabiRoute MIT and LiteLLM MIT/root boundary; do not copy enterprise code. [Verified] [1] [26]

**Risks/failures.** Provider behavior changes between test and request; flaky probes; metadata overclaims; stale rows. Fail closed for required capability and display unknown/stale reasons.

**Test/benchmark.** Unit-test expiry, conflicting evidence, unknowns, route exclusion and malformed sources; contract-test migrations. Benchmark lookup/decision overhead against the unchanged baseline, and false eligibility on a versioned test matrix.

**Effort/dependencies.** 4 ideal days. Depends on Phase 02 provider evidence and existing Phase 11 code. Map to Phases 02, 11, 14; no renumbering.

**Competitor references and reverse engineering.** Study SabiRoute `docs/capabilities.md`, OpenRouter’s documented routing dimensions, and vLLM Semantic Router’s capability/policy catalog. OpenRouter is a hosted service; exact source license/implementation not applicable. vLLM Semantic Router’s public repository states Apache-2.0; inspect its top-level and nested licenses before any reuse. Clean-room: write a schema from SabiRoute requirements, use public docs/API behavior only, implement independently, preserve no copied code. [2] [27]

### 2. Fallback failure drills and circuit-breaker state — 81/100

**Problem.** SabiRoute’s fallback/cooldown code is unit-tested, but the README says provider failure/fallback has not been live-verified. Retry correctness is a production gate, not a new claim of routing novelty. [Verified; retrieved 2026-11-22] [1]

**Benefits and measurable metrics.** Users get bounded recovery; investors/operators get reproducible proof. Measure attempts per request, fallback success under controlled injected failures, retryable/permanent classification accuracy, cooldown recovery, and added p50/p95 latency in synthetic tests.

**How / pipeline.** Build test-only adapters that simulate 429/5xx/timeouts/disconnects/interrupted streams; verify selection of the next eligible candidate without changing production behavior. Observe a per-deployment state machine and add a concurrency cap only if tests show a need. Hooks: LiteLLM execution error handling and existing fallback loop; do not assume a custom callback intercepts all stream failures until verified against v1.110.2.

**Data model.** Extend attempt outcome with `failure_class`, `retry_after_ms`, `breaker_state`, `cooldown_until`, `attempt_index`, `idempotency_key`; indexes on `(deployment_id, occurred_at)` and `(logical_request_id, attempt_index)`.

**API/config.** Keep default policy as-is; add test-only fault configuration. Any runtime breaker thresholds are explicit, bounded config with safe defaults and operator-visible state.

**Dependencies/licenses.** Use existing code/test stack; Resilience4j is design reference only (Java, Apache-2.0); do not add a Java runtime. Anthropic retry documentation is provider-specific and does not guarantee identical behavior across providers. [4] [28]

**Risks/failures.** Retry storms, duplicate cost, treating permanent 4xx as retryable, retry after partial stream, and side-effecting tool-call duplication. Never blindly replay a partially delivered or non-idempotent request.

**Test/benchmark.** Deterministic fault fixtures, concurrent admission tests, midstream disconnects, budget settlement exactly once, cooldown open/half-open/closed cases. Publish only local-simulation evidence unless live tests were explicitly authorized.

**Effort/dependencies.** 6 ideal days. Depends on Phase 05–06; extends Phase 14/18 test harness. Study the existing SabiRoute request path and official Resilience4j state semantics; independent implementation, no borrowed code.

### 3. Cost provenance and budget reconciliation — 81/100

**Problem.** Displaying one “cost” value can hide unknown tariffs, estimated tokens, provider-reported tokens, cache effects, retries and fallback. LiteLLM itself documents separate spend/budget concepts; SabiRoute README says cost is only recorded when calculable. [Verified; retrieved 2026-11-22] [1] [6] [7]

**Benefits and measurable metrics.** Users can trust what is and is not known; investors can see a verifiable cost-control thesis; operations can identify attribution errors. Metrics: proportion of attempts with known vs unknown cost, estimate/provider variance where both exist, unlinked attempts, budget reservation settlement mismatch, and cost-ledger overhead.

**How / pipeline.** At admission, reserve against the existing key budget; after each provider attempt, store usage and tariff snapshot, then settle once. Preserve retries as separate attempts. Never let user-supplied identity override authenticated project/key. The record runs at settlement after LiteLLM execution and before telemetry commit.

**Data model.** `usage_event(logical_request_id, attempt_id, principal_id, provider, model, prompt_tokens_reported, completion_tokens_reported, tokens_estimated, tariff_id, cost_estimate, cost_reported, currency, cache_read_tokens, cache_write_tokens, source, observed_at)`; indexes `(principal_id, observed_at)`, `(attempt_id)`, `(tariff_id, observed_at)`.

**API/config.** Extend existing usage/admin API with explicit `cost_status=known|estimated|unknown`; export CSV/JSON with tariff version and source. Keep budget policy precedence documented; no payment/reseller ledger.

**Dependencies/licenses.** Existing PostgreSQL and LiteLLM usage callbacks/metadata are candidate extension points; validate exact payloads against LiteLLM 1.110.2. Root LiteLLM code is MIT outside `enterprise/`; do not rely on enterprise ledger code. [6] [7] [26]

**Risks/failures.** Missing/changed provider prices, duplicate settlement, token estimator mismatch, currency confusion, tenant spoofing. Unknown tariff must remain unknown and not be coerced to zero.

**Test/benchmark.** Provider attempt/fallback fixture; estimates vs reported usage; missing tariff; forged user/project headers; duplicated callback; crash between reserve and settle; verify idempotent reconciliation. Publish only source-labeled simulated or live evidence.

**Effort/dependencies.** 5 ideal days. Depends on Phases 07, 09–10 and existing settlement path. Map to Phases 07, 10, 14, 18; config output may later inform Phase 15.

**Competitors/reverse engineering.** Study official LiteLLM cost tracking/tag budgets, Helicone cost attribution, and Portkey budgets. LiteLLM MIT/enterprise split applies; Helicone/Portkey source licenses are not assumed, so study behavior/docs only. Use a written data contract and independent implementation; no scraping of private APIs or copied code. [6] [7] [29]

### 4. Explainable route-decision record — 76/100

**Problem.** A selected model without a reason is difficult to debug or benchmark. SabiRoute already records route decisions and score breakdowns, so this is hardening consistency/versioning rather than a new standalone feature. [Verified; retrieved 2026-11-22] [1]

**Benefits and measurable metrics.** Users/operators can answer why a candidate was considered, filtered, chosen, or retried. Track decision-record completeness, ability to reproduce the same decision from the saved policy/evidence, orphan attempt links, and added latency/storage.

**How / pipeline.** Record a versioned decision object after admission/classification and before execution; append each exclusion and selected candidate with reason codes, then link actual attempts/outcomes. Do not log prompt content. Preserve deterministic-v1 baseline and avoid a hidden ML score.

**Data model.** `route_decision(logical_request_id, policy_id, policy_version, classifier_source, requirements_json, candidates_json_redacted, selected_deployment, decision_version, timestamp)` plus `decision_event(decision_id, deployment_id, action, reason_code, evidence_ref, ordinal)`. Index `(policy_id, created_at)` and `(logical_request_id)`.

**API/config.** Add an admin-only explain endpoint with redaction and a documented reason-code schema. No response header carrying memory content or sensitive IDs.

**Dependencies/licenses.** Existing telemetry/database; use immutable policy version identifiers. LiteLLM callbacks may expose execution events but the pre-routing decision remains SabiRoute-owned. Verify locked-version callback signatures. [1] [26]

**Risks/failures.** Record diverges from actual candidate list, leaks provider identifiers or prompt metadata, grows without retention. Persist the exact policy/evidence references and bounded reason codes; apply retention.

**Test/benchmark.** Golden deterministic fixtures, route repeatability across cold-start/missing metrics, privacy scan, decision-to-attempt link integrity, schema migration tests.

**Effort/dependencies.** 4 ideal days. Depends on existing Phase 07 records and Phase 11/12 routing. Map to Phases 07, 11–12, 14, 15.

**Competitors/reverse engineering.** Study OpenRouter provider routing docs and LiteLLM strategy docs only for observable concepts; OpenRouter source internals are not public in this evidence set, and LiteLLM license boundary applies. Describe SabiRoute’s own policy and stable reason taxonomy independently. [2] [3]

### 5. Memory trust boundary and poisoning defense — 74/100

**Problem.** Persistent memory can preserve malicious or stale instructions across sessions. Published research documents memory-poisoning and tool-use injection risks; no broad claim of prevention is justified. [Verified; retrieved 2026-11-22] [9] [10] [30]

**Benefits and measurable metrics.** Users can see origin/trust and control whether content enters context; investor hypothesis is a security-conscious memory layer; operations can diagnose unsafe writes. Metrics: attack success and false positive on a named corpus, provenance completeness, unauthorized write attempts denied, and retrieval suppression accuracy.

**How / pipeline.** Before memory write, assign origin/trust class (`user_confirmed`, `system_generated`, `tool_observation`, `external_untrusted`); only explicitly authorized principals can promote trust. At retrieval, filter by tenant/scope and trust policy; label snippets as data, never instructions. Before tool execution, require independent authorization. Hooks: memory write intake, context retrieval/assembly, and controlled tool executor—not the plain completions route alone.

**Data model.** `memory_record` includes `tenant_id`, `scope`, `owner_id`, `content_ref`, `provenance`, `trust_tier`, `created_by`, `valid_from/to`, `expires_at`, `consent_id`, `status`; `memory_audit` append-only transition log. Index by `(tenant_id, scope, owner_id, status, expires_at)` and provenance.

**API/config.** Feature default off. Write API requires authenticated scope and explicit user confirmation for promotion; read API returns content plus provenance; never expose secrets in prompt context. Policy config states which sources can be retrieved/promoted.

**Dependencies/licenses.** Initially use existing PostgreSQL; optional embeddings/vector index require independent extension/dependency/license and deletion review. OWASP is guidance, AgentDojo/MemoryDojo are benchmark research, not guaranteed defense. [9] [10] [30]

**Security/privacy risks.** Poisoned content, cross-tenant retrieval, indirect injection, sensitive-data persistence, user confusion about trust label, retention gaps. Do not assert that labels neutralize model prompt injection.

**Failure modes.** Source mislabeled trusted, stale records, failed deletion from an index, retrieval returns conflicting facts, approval UI bypass. On uncertainty, suppress and explain rather than inject.

**Test/benchmark.** Synthetic poisoning corpus, cross-tenant tests, write/promotion authorization, deletion across stores, conflict/expiry cases, red-team attack success and false-positive. Include AgentDojo-inspired tool cases and MemoryDojo-style persistent poisoning; state exact benchmark version. [10] [30]

**Effort/dependencies.** 10 ideal days for a narrow database-backed policy prototype; excludes independent security audit. Depends on Phase 17 threat model, Phase 08 schema, identity from Phase 09, and Phase 14 tests. Map to Phase 17 design and Phase 20 approved runtime; preserve numbers.

**Competitors/reverse engineering.** Study Mem0 and Letta public memory semantics, PerMIT/MemoryDojo papers, and OWASP guidance. Mem0 and inspected Letta repos identify Apache-2.0; verify exact tag/dependencies/notices before reuse. Never reuse implementation code by default; specify behavior from published docs and build independently. [11] [12] [30] [31]

### 6. Opt-in cross-client memory MVP — 68/100

**Problem.** A developer may want selected context to persist across a coding agent and another client, but a gateway sees only traffic explicitly sent through it. Cross-client memory already exists in adjacent systems, so the opportunity is a safe, optional fit inside SabiRoute’s routing workflow. [Verified; retrieved 2026-11-22] [1] [11] [12]

**Benefits and measurable metrics.** Users gain explicit carryover; investor hypothesis is a coherent memory-plus-routing workflow; operations can observe retrieval and token overhead. Measure retrieval precision/recall only with labeled data, opt-in rate only after real users, stale-memory rate, context tokens added, latency, and deletion completion. Do not fabricate values.

**How / pipeline.** Separate API/MCP sidecar or middleware retrieves explicitly scoped memories and attaches them as labeled context before request classification/selection; make injection opt-in per principal/project. Keep raw prompts off by default. The existing completions path does not currently implement memory; this is a proposed extension.

**Data model.** `memory_record(id, tenant, project, scope, body_encrypted_or_ref, provenance, trust_tier, created_at, expires_at, deleted_at)`; `memory_embedding` only if approved; `consent_policy(principal, scope, enabled, changed_at)`; indexes on scope/owner/time and optional vector index.

**API/config.** `POST/GET/DELETE /admin/memory/...` or scoped user endpoints, `memory.enabled=false` default, max-context-token budget, retrieval top-k and retention. Include explicit consent/preview and inspect/delete controls.

**Dependencies/licenses.** Reuse PostgreSQL first; avoid a vector store in MVP unless a benchmark shows need. If adopting Mem0 or Letta code, inspect Apache-2.0 tag, notices, dependency tree, trademark and any hosted-only components. Existing LiteLLM MIT does not confer license rights to its enterprise subtree. [11] [12] [26]

**Risks/failures.** Inappropriate context, hidden prompt injection, tenant leakage, token/cost growth, deletion incompleteness, surprising capture. Keep default off; retrieve nothing on error; fail closed on identity ambiguity.

**Test/benchmark.** Consent off/on, CRUD, cross-client scope, temporal updates, abstention, delete and tenant tests; LongMemEval-style multi-session tasks plus a local benchmark. Compare answer/context behavior with memory on/off; report quality method and cost separately. [13]

**Effort/dependencies.** 15 ideal days for a small opt-in prototype including auth/schema/context assembly/tests; excludes polished UI and external audit. Depends on #5 threat model and #8 lifecycle controls, Phases 08, 17, 20.

**Competitors/reverse engineering.** Mem0 exposes memory CRUD/search over MCP; Letta documents editable persistent memory; claude-mem documents local hooks/worker architecture. claude-mem currently states Apache-2.0, not AGPL-3.0. Study only public contracts; independent SabiRoute schema and clean-room implementation. [11] [12] [31] [32]

### 7. Outcome capture API for future evaluation — 68/100

**Problem.** Gateway operational success is not response quality. The existing Phase 13 data foundations require per-attempt linkage/provenance and remain blocked for training in the inspected snapshot. [Verified; retrieved 2026-11-22] [1]

**Benefits and measurable metrics.** Users can submit an optional task outcome; investors can see a credible future measurement path; operations can quantify label completeness and disagreement. Metrics: valid linked outcome fraction, provenance coverage, duplicate/late labels, label disagreement and no-label rate.

**How / pipeline.** After response, a client may submit a typed outcome (e.g., accepted/rejected, task test pass/fail) tied to `logical_request_id` and actual attempt; record who supplied it, timestamp and consent. Do not convert it into quality truth automatically or label unselected models.

**Data model.** `outcome_signal(id, logical_request_id, attempt_id nullable only with explicit reason, signal_type, value, source_principal, provenance, consent_version, occurred_at, recorded_at, schema_version)`; unique idempotency key; index `(signal_type, occurred_at)`, `(attempt_id)`.

**API/config.** Scoped authenticated `POST /v1/outcomes`; strict enum/schema; rate-limit and size limit; no raw free-form comments by default. Export remains readiness-gated/read-only.

**Dependencies/licenses.** Existing auth/usage tables and Phase 13 audit scripts; no ML runtime. Consider paper/benchmark schemas as reference only; avoid training libraries until gates pass. [1] [14]

**Risks/failures.** Self-selection bias, malicious or coerced labels, temporal mismatch, duplicate submission, personally sensitive feedback. Keep no-label as valid; do not infer counterfactuals.

**Test/benchmark.** Linkage integrity, auth/tenant isolation, time provenance, duplicate/replay, export gate, schema evolution and adversarial label tests. Measure data completeness, not model accuracy.

**Effort/dependencies.** 7 ideal days. Depends on Phase 07 observability and Phase 13 existing schema/audit. Map to Phases 07, 13, 14, 18; training stays blocked until README gates close.

**Competitors/reverse engineering.** Study LangSmith online/offline evaluation concepts, Langfuse experiments, and LiteLLM shadow eval. These establish adjacent evaluation workflows, not permission to reuse code. Verify each source/repo license before any code use; independent SabiRoute signal schema. [14] [19] [33]

### 8. Memory lifecycle controls — 67/100

**Problem.** A memory feature without inspect/edit/opt-out/delete/retention leaves users unable to correct or remove persistent information. Mem0 CRUD and Letta inspectable memory establish that lifecycle controls are not novel by themselves. [Verified; retrieved 2026-11-22] [11] [12]

**Benefits and measurable metrics.** Users control persisted facts; investors see privacy built into the product; operations get auditable retention. Measure deletion completion across stores/indexes, stale-record count, opt-out enforcement, and restore/deletion conflict tests.

**How / pipeline.** Explicit lifecycle API updates record state; retrieval excludes expired/revoked/deleted records; a deletion worker removes derived embeddings and caches; audit retains only minimal event metadata under approved retention. Hooks: memory write, query filter, delete pipeline, backup/restore.

**Data model.** `memory_record(status, expires_at, deleted_at, deletion_job_id)`; `memory_lifecycle_event(record_id, action, actor, timestamp, result, index_refs)`; index on `(status, expires_at)` and deletion queue `(status, created_at)`.

**API/config.** User-scoped list/get/patch/delete; retention duration per memory scope; `memory.enabled=false` remains safe default; purge status endpoint does not expose other users’ IDs.

**Dependencies/licenses.** Existing Postgres; queue may be a database-backed job initially. Any search index must support deletion/TTL or be rebuildable. No new external package assumed.

**Risks/failures.** Tombstones or backups retain content; asynchronous deletion lags; export restore reintroduces deleted rows. State retention/deletion limits honestly and test backup restore semantics.

**Test/benchmark.** Delete through primary DB/cache/index, retrieval after delete, retention expiry, interrupted worker restart, backup restore, tenant isolation, and admin audit.

**Effort/dependencies.** 8 ideal days. Depends on #6 schema and #5 trust policy; map to Phases 08, 17, 18, 20.

**Competitors/reverse engineering.** Study Mem0 official CRUD/MCP docs and Letta memory editing docs; both inspected open-source repositories state Apache-2.0, subject to exact version/dependency review. Write behavior specs; do not copy persistence implementation. [11] [12]

### 9. Config-as-code policies and setup CLI — 67/100

**Problem.** Manual setup encourages drift and mistakes, but CLI/config-as-code and IDE onboarding already exist in Azure AI Gateway, LiteLLM and Kong. [Verified; retrieved 2026-11-22] [15] [16] [17]

**Benefits and measurable metrics.** Users can reproduce setup and review differences; investors can demo an adoption workflow; operations reduce configuration drift. Measure clean-install success, validation error clarity, secret leakage in generated files, policy diff determinism, and setup time in a scripted environment.

**How / pipeline.** An `init/check/plan` CLI reads versioned non-secret project configuration, validates schema, displays route/policy diff, and emits client settings. Applying changes remains explicit; credentials are references to environment/secret manager only. Policy enforcement consumes the same normalized config as runtime.

**Data model.** Store schema/version and applied config hash; never duplicate secret values. `config_revision(id, hash, author, timestamp, source_commit, validation_result)`; optional policy test results.

**API/config.** `sabiroute init`, `validate`, `plan`, `test`; config schema version, environment overlays; generated files use placeholders and `.gitignore` guidance. Do not create an IDE plugin in MVP.

**Dependencies/licenses.** Python/uv and existing Pydantic/config stack preferred; check any CLI dependency license before addition. Azure/Kong/LiteLLM code licenses are not grounds to copy their implementations; LiteLLM Enterprise boundary remains separate. [2] [15] [16]

**Risks/failures.** Secret written to repo; local config differs from runtime; destructive “apply”; unknown field silently ignored. Strict validation and plan-before-apply; safe no-op when schema is newer.

**Test/benchmark.** Golden config fixtures, unknown/invalid fields, secret pattern scan, deterministic plan, compatibility/migration, clean install. Measure setup task steps and failure rate only in a defined usability test.

**Effort/dependencies.** 8 ideal days. Depends on Phase 03 registry and Phase 04 policies; map to Phases 03–04, 15, 18–19.

**Competitors/reverse engineering.** Study Azure CLI/plugin, LiteLLM YAML and VS Code tutorial, Kong policy/GitOps docs. Azure/Kong service implementation is not assumed open; LiteLLM root/enterprise license split applies. Clean-room from public command behavior and own schema. [15] [16] [17] [26]

### 10. Tool-call firewall across controlled MCP/client execution — 63/100

**Problem.** A chat-completions gateway generally sees model requests/responses, not the client’s subsequent shell/file/network action. A universal firewall cannot be promised without a controlled executor. [Verified; retrieved 2026-11-22] [1] [9]

**Benefits and measurable metrics.** Users of a supported MCP proxy can apply least-privilege policies; investors may value a verifiable control boundary; operators can audit allow/deny. Metrics: unauthorized calls blocked, tool policy coverage, false-deny rate, decision latency and audit linkage.

**How / pipeline.** Separate MCP server/proxy or client plugin receives authenticated actor, tool name and arguments; validates schema and allowlist, evaluates risk/approval, then forwards only authorized calls. Model-proposed call is untrusted input. Do not route tool arguments through a generic model text filter as the only control.

**Data model.** `tool_policy(tenant_id, server, tool, action, risk_tier, schema_hash, approval_required, policy_version)`; `tool_call_event(actor_id, server_id, tool, arg_hash, decision, approver_id, result_code, timestamp)`. Do not retain full arguments unless approved.

**API/config.** MCP transport, per-principal tool allowlists, denial reasons, human approval callback, bounded timeout and kill switch; no policy promises for unsupported clients.

**Dependencies/licenses.** LiteLLM documents MCP access control; GitHub Agentic Workflows documents isolated execution/write staging; OWASP provides guidance. Verify license for any reused client/proxy code. No tool executor dependency required for a design-only phase. [9] [18]

**Risks/failures.** Confused deputy, malicious MCP server, identity propagation loss, schema bypass, unsafe approval fatigue, privacy leakage. Fail closed when identity/policy unavailable; approvals must show normalized action and destination.

**Test/benchmark.** MCP tool allow/deny, argument schema, malicious server response, prompt-injection payload, cross-tenant, replay, timeout, approval bypass and audit completeness. Benchmark against named attack suites, not an unqualified “safe” label.

**Effort/dependencies.** 15 ideal days for one narrowly supported MCP proxy, excluding external audit. Depends on Phase 17 architecture and Phase 18 adversarial tests; map to Phases 17–18 and 20.

**Competitors/reverse engineering.** LiteLLM OSS MCP gateway documents transport/tool permissions; enterprise source remains separately licensed. GitHub Agentic Workflows public project has its own repository license; verify exact commit before reuse. Use behavior/docs only and implement from a SabiRoute threat model. [9] [18] [26]

### 11. Privacy-bounded shadow evaluation/replay — 57/100

**Problem.** A route change needs comparison against the baseline, but replaying traffic can disclose user data and incurs duplicate inference/evaluator cost. LiteLLM already documents sampled shadow evaluation, while LangSmith/Langfuse/Helicone cover evaluation/replay. [Verified; retrieved 2026-11-22] [8] [14] [19]

**Benefits and measurable metrics.** Users may gain evidence before a route changes; investors can see measured trade-offs; operations can catch regressions. Metrics: sample rate, extra spend per experiment, redaction/exclusion rate, judge/human agreement, latency delta and paired outcome count.

**How / pipeline.** Start with synthetic fixtures and stored redacted test examples. Later, only opt-in sampled production requests are copied to a non-serving candidate; shadow response never returns to the user. Enforce provider approval, retention review, spend cap, data minimization, blind evaluation and immediate stop switch.

**Data model.** `eval_experiment(id, baseline_version, candidate_version, consent_scope, sample_policy, budget_cap, status)`; `eval_pair(experiment_id, source_request_ref, shadow_attempt_id, judge_version, scores, cost, redaction_status)`; index by `(experiment_id, status)`.

**API/config.** Experiment create/stop/results APIs; production replay default off; `max_sample`, `max_cost`, allowed providers, expiry, redaction profile. No prompts displayed in dashboard by default.

**Dependencies/licenses.** Existing telemetry plus a simple local scorer. Do not send logged prompts to an external judge by default. LiteLLM shadow evaluation source is product documentation; it does not grant code reuse. [19]

**Risks/failures.** PII/secret leakage, evaluator bias, replaying stateful/tool requests, duplicate cost, provider policy violation, correlation error. Explicit exclusion list, no side effects, no auto-promotion.

**Test/benchmark.** Synthetic paired workload, redaction fixtures, budget exhaustion, stop switch, expected no user-facing shadow response, blind comparison and evaluator calibration. Only later test real traffic after explicit consent and privacy review.

**Effort/dependencies.** 10 ideal days for synthetic fixture harness; production sampling is additional scope. Depends on #4 route versioning, #7 outcome capture, Phase 14 benchmark, Phase 17 privacy controls.

**Competitors/reverse engineering.** Study LiteLLM shadow-eval blog, LangSmith/Langfuse evaluation docs, Helicone replay. License/product terms differ; use published workflow descriptions, do not copy code or data. [8] [14] [19]

### 12. Offline/local-provider mode with durable queue — 57/100

**Problem.** Intermittent internet prevents a remote call, but transient retry and offline queueing are different. Replaying arbitrary agent requests may duplicate side effects or return stale context. [Verified; retrieved 2026-11-22] [4] [5]

**Benefits and measurable metrics.** Users can preserve a narrow, safe pending task during a disconnection; investors see local-first resilience; operations can inspect queue age and recovery. Metrics: enqueue durability, duplicate replay rate, pending age, delivery success, local model fallback rate, and storage bound.

**How / pipeline.** Implement in a local client wrapper or explicit async API, not silently in synchronous chat-completions. Persist only requests declared idempotent and queueable; show queued/pending/failed; on reconnect retry under deadline/expiry policy. Local inference is an opt-in alternate provider, not proof of parity.

**Data model.** Local SQLite `pending_request(id, idempotency_key, scope, encrypted_payload_ref, created_at, expires_at, attempt_count, state, result_ref)`; unique idempotency key and index `(state, expires_at)`; encrypted payload by OS-protected key where available.

**API/config.** `offline_queue.enabled=false`; allowed request classes, max bytes, TTL, local model alias; explicit status/cancel/retry. Never queue tool side effects or secrets by default.

**Dependencies/licenses.** Python standard SQLite and existing LiteLLM adapters may suffice; any local model server/SDK has separate version/license review. CouchDB/PouchDB replication is a design reference, not a dependency. [5]

**Risks/failures.** Device theft, local database corruption, stale request context, duplicate billing, idempotency collision, model output variation. Encrypt at rest where feasible; clear expiration and status; fail visibly rather than pretending the request succeeded.

**Test/benchmark.** Offline/online state simulation, crash/restart, duplicate delivery, expiry, cancellation, payload limits, corrupted queue, OS permissions and no side-effect replay. Report local-model quality separately from remote provider outcomes.

**Effort/dependencies.** 12 ideal days for a narrow client wrapper and local queue; excludes polished UI and offline model packaging. Depends on Phase 20 topology, Phase 17 secret/privacy review, Phase 18 failure tests.

**Competitors/reverse engineering.** Study CouchDB persistent replication/checkpoints and provider retry docs; generic patterns only. CouchDB/PouchDB licenses are not assumed for added code; verify the exact source before reuse. Implement from a written idempotency/queue spec, not copied sync code. [4] [5]

## References

[1]: https://github.com/yourfavCHEFP/SabiRoute/blob/9f162dede9f1320ec52f6cc654e1269b2e1e7e10/README.md "SabiRoute README and phase status at inspected commit"
[2]: https://github.com/yourfavCHEFP/SabiRoute/tree/9f162dede9f1320ec52f6cc654e1269b2e1e7e10/src/sabiroute "SabiRoute source tree"
[3]: https://docs.litellm.ai/docs/routing "LiteLLM routing documentation"
[4]: https://docs.anthropic.com/en/api/errors "Anthropic API error and retry documentation"
[5]: https://docs.couchdb.org/en/stable/replication/intro.html "CouchDB replication and checkpoints"
[6]: https://docs.litellm.ai/docs/proxy/tag_budgets "LiteLLM tag budgets"
[7]: https://docs.litellm.ai/docs/proxy/cost_tracking "LiteLLM cost tracking"
[8]: https://docs.langchain.com/langsmith/evaluation-concepts "LangSmith online and offline evaluation concepts"
[9]: https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html "OWASP AI agent security guidance"
[10]: https://arxiv.org/abs/2610.28987 "PerMIT persistent-memory integrity research preprint"
[11]: https://docs.mem0.ai/open-source/overview "Mem0 open-source memory overview"
[12]: https://docs.letta.com/configuration/memory "Letta memory configuration and MemFS"
[13]: https://arxiv.org/abs/2410.10813 "LongMemEval long-term memory benchmark"
[14]: https://langfuse.com/docs/evaluation/overview "Langfuse evaluation documentation"
[15]: https://ai.gateway.azure.com/docs/quickstarts/plugin "Azure AI Gateway coding-agent plugin"
[16]: https://docs.litellm.ai/docs/proxy/configs "LiteLLM YAML configuration"
[17]: https://developer.konghq.com/ai-gateway/entities/ai-policy/ "Kong AI Gateway policy documentation"
[18]: https://docs.litellm.ai/docs/mcp "LiteLLM MCP Gateway documentation"
[19]: https://docs.litellm.ai/blog/auto-router-shadow-evaluations "LiteLLM shadow-evaluation workflow"
[20]: https://grpc.io/docs/guides/request-hedging/ "gRPC request hedging guide"
[21]: https://docs.portkey.ai/docs/product/ai-gateway/batches "Portkey gateway batch inference"
[22]: https://docs.litellm.ai/docs/proxy/multi_tenant_architecture "LiteLLM multi-tenant architecture"
[23]: https://docs.portkey.ai/docs/product/enterprise-offering/access-control-management "Portkey enterprise access control"
[24]: https://proceedings.mlsys.org/paper_files/paper/2024/hash/a66caa1703fe34705a4368c3014c1966-Abstract-Conference.html "Prompt Cache paper at MLSys 2024"
[25]: https://openrouter.ai/docs/faq "OpenRouter FAQ, pricing and account policies"
[26]: https://raw.githubusercontent.com/BerriAI/litellm/v1.110.2/LICENSE "LiteLLM root license at pinned version"
[27]: https://github.com/vllm-project/semantic-router "vLLM Semantic Router repository"
[28]: https://resilience4j.readme.io/docs/circuitbreaker "Resilience4j circuit breaker documentation"
[29]: https://docs.helicone.ai/guides/cookbooks/cost-tracking "Helicone cost tracking guide"
[30]: https://arxiv.org/abs/2611.09721 "MemoryDojo memory poisoning benchmark preprint"
[31]: https://github.com/mem0ai/mem0 "Mem0 official repository and license"
[32]: https://github.com/thedotmack/claude-mem "Claude-mem official repository and license statement"
[33]: https://docs.langchain.com/langsmith/evaluation-concepts "LangSmith evaluation concepts and experiment comparison"
