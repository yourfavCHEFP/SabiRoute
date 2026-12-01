> **Owner only. Not for engineers or agents.** Correction: this draft says OmniRoute is unresolved; it is resolved. Canonical repository: `cheaper-inference/OmniRoute` (the `diegosouzapw/OmniRoute` URL redirects to it; verified 2026-11-22).

# 07 — Investor readiness: evidence before narrative

**Research snapshot:** 2026-11-22. Repository facts refer to SabiRoute commit `9f162dede9f1320ec52f6cc654e1269b2e1e7e10`. This is a positioning and diligence framework, not a claim that the company, market, traction, or investor interest has been validated.

## Positioning to test

**Current fact:** SabiRoute is an open-source, self-hosted, local-first AI gateway with one OpenAI-compatible chat-completions path, virtual routing policies, explicit capability/health eligibility, deterministic selection/fallback, API-key controls, usage budgets, and routing telemetry. Its README labels the project alpha (0.1.0); ML-assisted routing is a gated future layer, not a shipped product feature. [Verified; retrieved 2026-11-22] [1]

**Proposed wedge [Inference]:** “A local-first, explainable model gateway for developers who want routing decisions, failure behavior and spend evidence they can inspect and control.” The wedge should lead with measured deterministic routing and deployment-specific proof, not memory, autonomy, or ‘best model’ claims. OpenRouter’s public docs already describe hosted multi-provider routing, fallback, BYOK and privacy/billing controls; OmniRoute is not yet resolved to a canonical official project in this draft. Revisit this comparison before external use. [Verified/Unverified; retrieved 2026-11-22] [2] [3]

**Target-customer hypothesis [Inference]:** individual developers and small technical teams already using multiple provider accounts and coding-agent clients, who prefer local deployment or explicit control over model selection. This is a research hypothesis, not established demand. Validate through interviews and repeated usage, not repository stars or anecdotal praise alone.

## What is defensible—and what is not

| Statement | Status and evidence | How to improve the claim |
|---|---|---|
| “A gateway routes requests across configured model providers.” | **[Verified]** Present in SabiRoute’s README/source and widely available in commercial/open-source gateways. [1] [2] | Demonstrate exact route choice and compatibility across a named, tested provider set. |
| “SabiRoute has deterministic capability- and health-aware routing.” | **[Verified, bounded]** The code and tests exist; deployment capability coverage is incomplete and some live failure paths remain unverified. [1] | Publish a deployment-by-deployment evidence matrix and live-test protocol; keep unverified providers out of performance claims. |
| “The system learns which model is best.” | **[Wrong if stated today]** Phase 13 training is blocked in the inspected README; it records dataset integrity issues and no trained model. [1] | Only make this claim after the data-quality, chronological evaluation, baseline comparison, and guarded deployment gates pass. |
| “Memory is a moat.” | **[Unverified]** Persistent memory is established in adjacent products such as Mem0 and Letta; SabiRoute memory remains a proposal. [4] [5] | Demonstrate opt-in lifecycle, trust boundary, retrieval quality and cross-client utility that users prefer over a memory plugin. |
| “No competitor offers these features.” | **[Unverified / avoid]** Routing, fallback, budgets, caching, observability, MCP controls, memory and enterprise governance exist across products in varying forms. [2] [3] [6] [7] | State a narrowly scoped, source-backed comparison with retrieval date and product edition. |
| “The gateway is production-ready.” | **[Unverified]** Alpha status and gaps in live failure/provider/hosted-CI evidence remain in the inspected README. [1] | Publish install/restore/reliability/security evidence and identify limitations; avoid a blanket readiness label. |

**Moat hypothesis:** operational evidence and policy trust—not code alone—could compound if SabiRoute builds a reproducible record linking provider capabilities, route decisions, attempts, budgets and evaluations. This is only a hypothesis. Test whether that evidence improves adoption/retention and whether it is difficult for users to replicate with existing gateways. [Inference] [1] [2] [3]

## Moat hypotheses and falsification tests

| Hypothesis | Why it might matter | Test and evidence threshold to define before the test | Falsifier / response |
|---|---|---|---|
| H1 — Evidence-backed capability routing reduces avoidable route failures. | The repo already distinguishes configured aliases from verified capabilities; this could build trust if it changes operational outcomes. [Verified] [1] | Pre-register a workload, baseline and candidate set; run controlled failures and capability checks; publish eligible-route accuracy, fallback result, overhead and limitations. | If accuracy/operational outcomes do not improve over existing configuration or manual selection, simplify to a capability catalog rather than claim a routing moat. |
| H2 — Inspectable route decisions reduce debugging effort. | SabiRoute records route decisions; a versioned explanation could help developers diagnose fallback/cost behavior. [Verified/Inference] [1] | Run a small task-based usability study with agreed tasks; measure time-to-correctly-explain a route, task completion and errors. Publish sample and protocol, not a broad productivity claim. | If users do not use explanations or cannot act on them, keep internal diagnostics rather than investing in a large dashboard. |
| H3 — Privacy-bounded cost provenance is more trusted than one aggregated “cost” field. | Provider price, reported usage and gateway estimates can differ; SabiRoute already documents that missing cost is not observed cost. [Verified] [1] | Compare ledger entries against provider-reported invoices/usage only with authorized accounts and matched periods; report sample coverage and variance. | If cost fields cannot be reconciled reliably, label them “estimates” and do not offer chargeback or billing claims. |
| H4 — Opt-in memory integrated with routing is more useful than a separate memory product. | Mem0 and Letta already offer memory/context patterns; integration could remove manual context switching but adds risk and complexity. [Verified/Inference] [4] [5] | Prototype with explicit consent and delete controls; compare user task completion/context burden against no memory and one existing memory tool. Measure retrieval correctness, stale/poisoned injection, added tokens and opt-out/delete success. | If users do not prefer the integrated workflow or safety/quality regresses, do not ship memory as a core wedge. |
| H5 — Local-first deployment attracts users who reject hosted gateway control. | SabiRoute is self-hosted; hosted and self-hosted alternatives exist with different trade-offs. [Verified] [1] [2] | Conduct structured interviews and observe clean installation/continued use; distinguish privacy preference from actual deployment behavior. | If local installation burden dominates and users choose hosted service, reconsider distribution rather than overstate “privacy by self-hosting.” |
| H6 — A reproducible benchmark/report drives adoption. | Phase 14 is planned and Phase 12 benchmark evidence in README is synthetic only. [Verified] [1] | Publish fixture, config, command, environment and baseline; observe whether developers reuse it to choose providers/routes. | If benchmarks fail to predict users’ own workloads, narrow benchmarks and avoid universal ranking claims. |

## Metrics to track and publish

Start with measures that can be extracted without claiming market fit. Every public benchmark should include date, commit, config and fixture hashes, runtime/hardware, sample definition, provider/model versions, test mode (synthetic/disposable/live), exclusions, cost cap, and limitations.

| Area | Candidate metric | Guardrail against misrepresentation |
|---|---|---|
| Reliability | Request success by provider deployment; retryable vs permanent failure classification; fallback attempts; cooldown recovery | Separate stubs, disposable services and live-provider observations; never infer provider reliability from a tiny sample. |
| Routing | Eligibility violations, route-decision reproducibility, route overhead, candidate coverage | Keep deterministic-v1 baseline intact; do not compare different workloads/configs. |
| Cost | Provider-reported cost, gateway estimate, unknown-cost fraction, budget reservation mismatch, cost by authenticated project | Show estimates vs observed/reported figures separately; unknown is not zero. |
| Capability | Verified deployment/capability matrix, evidence age, expiry count | Model catalog metadata is not runtime proof. |
| Security | Cross-tenant denials, secret test-canary exposures, memory/tool attack success and false positives | State corpus, version, limitations; a passing benchmark is not proof of prevention. |
| Memory, if shipped | Labeled retrieval precision/recall, temporal update/abstention, context tokens, deletion completion | Separate research benchmark from user traffic; record opt-in and avoid retaining raw data by default. |
| Developer experience | Clean-install completion, config validation errors, time to first verified request | Define task and participant sample; do not report anecdotal setup time as universal. |
| Product validation | Interview count, activation/returning use, retention cohorts, conversion only when measured | Count methodology, time window and denominator; do not fabricate or imply market scale. |

## Five-minute demo script

**0:00–0:40 — State the honest scope.** “This is an alpha self-hosted gateway. It routes through a tested subset of configured deployments. I’ll show a deterministic policy, why a deployment is eligible, and how a controlled failure is handled. This is not a claim that an ML router is deployed.” [Verified; retrieved 2026-11-22] [1]

**0:40–1:30 — Show the route config and safe status.** Present a sanitized config and capability evidence table. Highlight one verified deployment and one unknown capability. Show that unknown does not become supported based on the model name.

**1:30–2:20 — Send a request.** Use a synthetic, non-sensitive prompt through the OpenAI-compatible endpoint. Show the authenticated project/key boundary, request ID, selected virtual route, and the versioned reason record. Do not display API keys.

**2:20–3:10 — Demonstrate controlled failure.** Use a local test double, not a deliberately broken external provider. Show a retryable error, next eligible target, bounded attempt count, and telemetry record. State “simulated fault injection” on screen.

**3:10–4:00 — Show cost provenance.** Show a separate provider-reported usage/estimate/unknown field, not a fabricated savings comparison. Explain budget checks and show a unit test proving denial occurs before provider execution.

**4:00–4:40 — Show benchmark limits.** Run or display the synthetic benchmark’s exact command/config/fixture hash. Say what it does not establish: live provider performance, answer quality, or market superiority.

**4:40–5:00 — Close with a falsifiable next step.** “The next gate is an authorized provider failure/stream test plus a publishable Phase 14 baseline. If that does not beat or improve on the unchanged baseline in our target workload, we will not call it a routing advantage.” [Inference]

Do not demo persistent memory, MCP enforcement, a local model, or a competitor comparison as implemented unless each is actually built and verified in the demonstrated commit.

## Likely competitor responses

OpenRouter can emphasize hosted breadth, adaptive provider routing, model fallback, BYOK, and managed convenience, already visible in its official docs. LiteLLM can emphasize its open-source/self-hosted routing, fallback, caching, virtual keys, budgets, MCP controls and callbacks. Portkey, Cloudflare, Helicone, Kong, and Azure AI Gateway can emphasize varying combinations of enterprise controls, analytics, policy, IDE/MCP integrations, or cloud distribution. These are published capability claims, not independent performance benchmarks. [Verified; retrieved 2026-11-22] [2] [3] [6] [7] [8]

The strategic response should not be to copy a longer feature checklist. Narrow the target workflow; make the existing product more reliable, explainable, privacy-conscious and reproducible for that workflow; publish transparent evidence; and keep a clear boundary between user-controlled local deployment and upstream-provider data handling. “Self-hosted” means deployment control, not that providers cannot process or retain a request. [Inference]

## Evidence a seed investor may reasonably request

Expect diligence to ask for: a working product in a fresh environment; exact code commit and active roadmap; live vs synthetic test distinction; target user and problem evidence; repeated usage or customer references if claimed; a source-backed competitor matrix with current editions/pricing; deployment and restore steps; unit economics with actual provider costs if monetization is claimed; safety/privacy architecture and data-retention policy; dependency/license review; security testing; release/incident process; founder time and execution plan; and the specific technical or distribution advantage that becomes harder to copy with use.

Do not present an interview, one test account, one provider run, GitHub stars, or an AI-generated feature catalog as proof of product-market fit. The reviewed repo contains technical implementation and status evidence, but this review does not establish customers, revenue, funding, market size, adoption, retention, or investor interest. [Unverified]

## What not to claim

Do not claim universal prompt-injection prevention, memory-poisoning immunity, or a gateway-wide tool firewall without controlling the tool executor. Do not claim SabiRoute has Anthropic `/v1/messages` compatibility based on the inspected source. Do not claim an ML router is trained or deployed. Do not claim OpenRouter or OmniRoute lacks a feature based only on search silence. Do not quote unverified competitor prices, resell margins, uptime or limits. Do not claim “best model,” fixed savings, benchmark wins, privacy guarantees or production readiness without a dated reproducible protocol and evidence. Do not state a total addressable market, funding, customers, usage or conversion figure without a dated, trustworthy source. [Verified/Unverified] [1] [2]

## References

[1]: https://github.com/yourfavCHEFP/SabiRoute/blob/9f162dede9f1320ec52f6cc654e1269b2e1e7e10/README.md "SabiRoute README and project status at inspected commit"
[2]: https://openrouter.ai/docs/guides/providers/traffic-routing "OpenRouter provider traffic routing"
[3]: https://openrouter.ai/docs/guides/routing/model-fallbacks "OpenRouter model fallback documentation"
[4]: https://docs.mem0.ai/open-source/overview "Mem0 open-source memory overview"
[5]: https://docs.letta.com/configuration/memory "Letta memory documentation"
[6]: https://docs.litellm.ai/docs/routing "LiteLLM routing documentation"
[7]: https://docs.portkey.ai/docs/product/ai-gateway "Portkey AI Gateway feature documentation"
[8]: https://ai.gateway.azure.com/docs/ "Azure AI Gateway official documentation"
