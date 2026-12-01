> **Status note (added 22 Nov 2026):** this is the working manual (templates, definition of done, status tracker). Where it conflicts with `README.md` precedence, the README wins. Update its status tracker as phases progress.

# BUILD_GUIDE — working guide for SabiRoute

**Evidence snapshot:** public repository commit `9f162dede9f1320ec52f6cc654e1269b2e1e7e10`, retrieved 2026-11-22. The roadmap in the README is the phase-numbering source used here; check the active ADR, branch, and owner approval before changing anything. [Verified; retrieved 2026-11-22] [1]

## Repository working conventions

SabiRoute is a Python project organized under `src/sabiroute/`, with tests under `tests/`, runtime configuration in `config/config.yaml`, SQL migrations and Docker Compose support. The repository uses `uv`, `pytest`, Ruff, mypy, PostgreSQL, Redis, Docker, and a zero-build web UI. `.env` and provider credentials are local-only; configuration fragments under `config/models/` are not loaded by the current runtime. [Verified; retrieved 2026-11-22] [1] [2] [3]

Use the lockfile as the reproducible dependency baseline. The repo pins Python 3.11–3.13 in its documented setup and pins LiteLLM 1.110.2 in `uv.lock`; `pyproject.toml` has a lower-bound requirement, so `pyproject.toml` alone does not define the exact resolved dependency tree. [Verified; retrieved 2026-11-22] [2] [4]

The current checks documented in the README are `pytest`, `ruff check src tests scripts config`, `mypy src`, `node --check web/app.js`, and a container build in CI. The README states local Docker build was not verified in the inspected environment because a Docker daemon was unavailable, and hosted Actions status was unverified at that snapshot. Do not report those checks as successful until you run them in the target environment. [Verified; retrieved 2026-11-22] [1] [5]

```bash
uv sync --locked
uv run pytest
uv run ruff check src tests scripts config
uv run mypy src
node --check web/app.js
```

For PostgreSQL/Redis tests or migrations, use disposable local services and follow the repository’s own local-validation and deployment docs. Run `sabiroute-migrate` only against an explicitly disposable or authorized database. Real provider verification scripts can make paid calls and write reports; inspect and sanitize output before sharing. Never place provider credentials in YAML, logs, screenshots, prompts, issue text, or a generated report. [Verified; retrieved 2026-11-22] [1] [6]

## ADR template

Copy this into a new decision record only after confirming the active ADR location and approval rules.

```markdown
# ADR-NNN: Short decision title

- Status: Proposed | Accepted | Rejected | Superseded
- Date / owner:
- Existing phase(s):
- Base commit:
- Reviewers / approval reference:

## Context and verified evidence
State the problem, who experiences it, and the source-backed facts. Separate [Verified], [Inference], and [Unverified]. Link tests, docs, vendor sources, and retrieval dates.

## Decision
State one bounded choice and what is explicitly out of scope.

## Alternatives considered
For each: expected benefit, cost, risk, reversibility, and evidence.

## Data, privacy, security, and license impact
Data fields and retention; trust boundary; threat model; dependencies and exact versions/licenses; third-party notices; secret flows.

## Compatibility and operations
API/config/migration impact; feature flag/default; metrics; failure modes; support burden.

## Acceptance and rollback
Testable acceptance criteria; benchmark method; rollback trigger, steps, and retained evidence.

## Open questions
Owner, due date, safe default.
```

## Feature specification template

```markdown
# Feature: <name>

- Status / owner / phase / base commit:
- User and task:
- Problem and evidence:
- Explicit non-goals:
- Novelty search: exact queries, primary URLs, retrieval date, bounded verdict.

## User-visible behavior
Happy path, denial path, unavailable dependency, deletion/opt-out.

## Pipeline integration
Stage and hook; request/attempt/response flow; trust boundary; feature-off behavior.

## Data model and API/config
Tables/columns/indexes/constraints; API schemas; defaults; migrations; idempotency.

## Security, privacy, licenses
Threats, mitigations, data lifecycle, dependency licenses, notices, review owner.

## Acceptance tests
Unit, contract, integration, negative/security, regression, migration.

## Benchmarks
Dataset/version, workload, baseline, metrics, environment, uncertainty, cost cap.

## Failure/rollback
Failure modes, flags, safe behavior, rollback steps.

## Effort and dependencies
Ideal builder-days plus assumptions; phase and prerequisite feature links.
```

## Definition of done

A phase or feature is done only when its approved scope is implemented, reviewed, tested at the relevant layers, integrated into the real request path if claimed, and accompanied by rollback and evidence. The repo itself warns that code existence and unit tests alone do not establish live behavior. Mark each claim with its evidence type: synthetic test, disposable-service integration, authorized live-provider run, or external hosted CI. Never collapse “implemented” into “complete.” [Verified; retrieved 2026-11-22] [1]

Checklist: user and admin boundaries are tested; ineligible routes are denied before provider execution; errors preserve retryability semantics; budget reservations settle once; streaming behavior is tested separately; database migrations are reversible or have a verified backup/restore plan; unknown provider capabilities/prices remain unknown; test data contains no real secrets; raw prompt capture is off unless expressly approved; docs name limitations; dependency/license and secret scanning are reviewed; action references are SHA-pinned; and the feature can be disabled without corrupting existing state.

## Test pyramid and benchmark harness

| Layer | What it covers | Evidence label | Safe default |
|---|---|---|---|
| Unit | Pure policy functions, scoring, schemas, memory filters, lifecycle rules, idempotency and redaction | Local deterministic | No network, no provider keys |
| Contract | API/config schemas, LiteLLM callback adapter signatures, compatibility tests, migration shape | Local deterministic | Validate against locked dependency/version |
| Integration | PostgreSQL/Redis, request path, admission, fallback/cooldown, audit linkage | Disposable services | Local container or dedicated throwaway DB; never production |
| Adversarial/regression | Cross-tenant access, prompt injection, memory poisoning, tool authorization, secrets, replay and deletion | Named corpus and version | Synthetic fixtures; track attack success and false positive separately |
| Live-provider | Provider behavior, streaming, cost, rate limits, fallbacks | Opt-in live evidence | Explicit provider/model, spend cap, approved prompt, sanitize artifacts |
| Hosted CI/release | Immutable actions, lockfile, lint/types/tests/container, artifact digest | Hosted run ID | No provider credentials in ordinary CI |

**Routing and latency:** compare the unchanged `deterministic-v1` baseline with any proposed variant on the same frozen fixtures and configuration. Report route choice consistency, eligibility violations, request overhead, attempts per logical request, time-to-first-token and completion latency where measured, with workload, sample count, machine, runtime, warm/cold state, and distribution (p50/p95). The repository’s existing synthetic benchmark is methodology evidence only, not a live-provider result. [Verified; retrieved 2026-11-22] [1]

**Memory quality, if approved:** version the dataset and measure retrieval precision@k and recall@k only when relevance labels exist; separately measure temporal update correctness, stale/conflict handling, and abstention. LongMemEval is a published benchmark for multi-session memory, temporal reasoning, updates, and abstention, but using it does not guarantee product quality. Add a separate poisoning corpus and report attack success/false positive by attack family. Do not use provider-generated judge labels as ground truth without calibration and human spot checks. [Verified; retrieved 2026-11-22] [7] [8]

**Cost and cache:** report observed provider-reported usage, gateway estimates, cached input, cache hits/misses, retries, and tariff/version separately. If price data is missing, mark it unknown; never render unknown as zero. Compare extra prompt tokens and latency against any claimed cache savings. LiteLLM docs warn semantic caching may be inappropriate for agentic traffic, so cache authorization and namespace isolation need negative tests before any default-on behavior. [Verified; retrieved 2026-11-22] [9]

**Poisoning resistance:** build a deterministic test set where untrusted retrieved text attempts to overwrite a preference, impersonate system/developer instructions, expose a secret, or trigger a tool. Test provenance labels, write permissions, review/approval gates, cross-tenant boundaries, retrieval suppression, and audit completeness. OWASP and published agent-injection benchmarks treat prompt injection as a threat requiring defense in depth; no single score proves prevention. [Verified; retrieved 2026-11-22] [10] [11]

## Security and supply-chain checklist

- **Dependencies:** commit `uv.lock`; test locked resolution; review transitive dependency advisories; pin exact versions; produce an SBOM or dependency inventory for release; record license and notices. LiteLLM’s pinned tag has an MIT root license but a separate license under `enterprise/`; do not copy code from that directory without a separate license review. [Verified; retrieved 2026-11-22] [4] [12]
- **CI actions:** replace movable third-party tags with reviewed full commit-SHA references and comments that name the corresponding release; update via reviewed dependency changes. Verify hosted workflows, not only local commands.
- **Secrets:** secret manager/environment injection; `.env` ignored; no keys in traces, tests, error strings, screenshots, fixtures, prompts or benchmark reports; rotate/revoke if exposure is suspected. Keep secret values out of model context. Use least privilege.
- **Gateway trust boundaries:** authenticate before memory access; derive tenant identity from the authenticated principal; validate caller-controlled metadata; redact secrets/PII in logs; default no raw prompt retention.
- **Memory:** untrusted retrieved content cannot authorize a write, override system policy, or directly authorize an external action. Store provenance, scope, retention and revocation state; implement opt-out/deletion and test index cleanup. Never assume a vector match is trustworthy.
- **Tools/MCP:** a model response containing a tool call is not the same as the gateway executing that tool. Enforce authorization at the actual client/MCP executor or controlled proxy; least privilege, schema validation, allowlists, confirmation for irreversible actions, bounded timeouts, and isolated execution.
- **Reliability:** bound retries and deadlines; honor retryability and provider `Retry-After`; use idempotency for queued replay; separate timeout recovery from concurrent hedging; observe breaker state; prevent retry loops and duplicate side effects.
- **Audit:** store policy version, authenticated actor reference, route decision, memory record IDs/provenance and tool action metadata as permitted; never store secret values. A hash chain alone does not establish completeness or protect against an administrator who can rewrite the full store.
- **Release:** verify migrations, rollback tag, known limitations, exact dependency tree, artifact digest, hosted CI, notices, and a restore rehearsal. Do not publish compliance or prompt-injection-prevention claims from tests alone.

## LiteLLM extension and version discipline

The repo pins LiteLLM 1.110.2 in `uv.lock`. Official callback/hook documentation can be consulted as a design reference, but confirm the exact callback names, sync/async behavior, failure hooks, streaming support, object lifecycle, and data fields against that pinned version and tests before relying on them. Prefer public extension points over a fork; callbacks that expose payloads must follow SabiRoute’s redaction/retention rules. Do not import `enterprise/` implementation code into SabiRoute without review of the separate license. [Verified; retrieved 2026-11-22] [4] [12] [13]

## Clean-room and license protocol

The supplied claude-mem analysis’ AGPL premise is not correct for the current official project: its repo states Apache-2.0 as of this review. The exact version and every reused file still need checking. SabiRoute’s README declares MIT; LiteLLM v1.110.2 explicitly separates its `enterprise/` licensing. Treat engineering examples as inspiration, not permission to copy. This is engineering guidance, not legal advice. [Verified; retrieved 2026-11-22] [14] [12] [15]

For any AGPL, non-OSI, or closed component under consideration: (1) identify canonical project, exact tag/commit and files; (2) read top-level and nested licenses plus dependency licenses; (3) save the source URL/date and a brief feature-level description, not copied implementation; (4) write an independent requirement/spec using public behavior; (5) implement from the spec without viewing or paraphrasing protected implementation; (6) retain design, code review and provenance records; (7) run a similarity/licensing check and have counsel review release obligations. If a developer has already reviewed restricted code, do not label later work “clean-room” without a real independent team/process and legal advice. The current claude-mem license correction does not clear any dependency, bundled component, trademark or hosted service.

## Phase-specific coding-agent prompts

Use this common preamble with any phase prompt: **“Work only in the explicitly authorized scope and current approved branch. First inspect the current repo status, active ADR/phase record, and exact phase authorization. Do not modify production data, request secrets, make paid provider calls, widen scope, renumber phases, or claim tests ran unless they did. If authorization, requirements, or evidence are missing, stop and report the blocker. Preserve unrelated work. Return changed files, commands actually run, test results, evidence, risks, and rollback.”**

### Phase 00 — Architecture and environment

“Review the current architecture/environment setup and propose only approved corrections. Verify config validation, app factory, deployment topology and local test commands; preserve established interfaces. Add or update architecture tests and documentation only within authorized scope.”

### Phase 01 — Basic LiteLLM gateway

“Verify the OpenAI-compatible request and response path against the locked LiteLLM version. Test non-streaming and streaming contracts with stubs; do not add Anthropic `/v1/messages` or claim compatibility unless separately specified and tested.”

### Phase 02 — Provider expansion

“Select only the explicitly approved provider aliases. For each, validate credentials locally without printing them, record dated capability/streaming evidence and failure semantics, and mark untested capabilities unknown. Do not expose keys or raise spend caps.”

### Phase 03 — Model registry

“Inspect the runtime registry and configuration loader. Preserve `config/config.yaml` as the current runtime catalog unless an approved ADR says otherwise; add schema validation and tests for unknown aliases, invalid models, and secret-free errors.”

### Phase 04 — Virtual models / policies

“Inspect existing route policies and authorization gates. Implement only the approved alias/policy change, test valid and invalid candidates, and prove the route cannot bypass capability, health, budget, or allowlist constraints.”

### Phase 05 — Fallback engine

“Add or repair deterministic bounded fallback only within approved request semantics. Test retryable and permanent errors, no repeated candidate, budget settlement, stream behavior, and exhaustion using stubs; no live-provider fault injection.”

### Phase 06 — Health monitoring

“Inspect the current passive health/cooldown logic; do not reinstate removed active probes without an ADR. Add controlled tests for state transitions, recovery, stale health evidence, and concurrency if approved.”

### Phase 07 — Observability

“Extend the existing linked logical-request/provider-attempt records. Keep estimates, provider-reported values, and unknowns distinct; exclude raw prompt/secrets by default; test persistence failure, correlation and redaction.”

### Phase 08 — PostgreSQL

“Review current migrations and database adapters before schema work. Use a new migration, tenant-isolation tests, and disposable PostgreSQL. Do not add vector extensions or modify live data without explicit authorization and a tested restore plan.”

### Phase 09 — Authentication and API keys

“Preserve the client/admin separation and digest-only client-key storage. Add scoped tests for creation, rotation, revocation, unauthorized access and error non-disclosure; never print or persist plaintext keys.”

### Phase 10 — Budgets and rate limits

“Inspect actual admission/reservation/settlement behavior. Test atomic limits, over-budget denial before provider execution, failure settlement, forged identity metadata and safe behavior when Redis is unavailable; do not alter production budgets.”

### Phase 11 — Capability-aware deterministic routing

“Change only explicit capability evidence/filtering. Unknown capability must remain ineligible for a required capability; add deployment-specific evidence and tests. Do not infer features from model names.”

### Phase 12 — Measured deterministic scoring

“Preserve deterministic-v1 as the baseline. Any scoring change requires an ADR, frozen fixtures, reproducible comparison, and rollback. Missing/stale measurements must use the existing safe fallback rather than invented values.”

### Phase 13 — ML-assisted routing

“Do not train or deploy a model. Read the current Phase 13 gates and produce a read-only data-integrity audit. Never invent labels, timestamps, counterfactual outcomes, or random traffic; stop if pairing/provenance/variation/split gates fail.”

### Phase 14 — Benchmarking

“Create a versioned reproducible harness against unchanged deterministic-v1. Separate synthetic from authorized live results, record environment/config/fixture hashes, report latency/cost only when measured, and state limitations. Do not send stored prompts to a new provider.”

### Phase 15 — Admin dashboard

“Implement only approved read-only views first. Reuse scoped admin APIs; test role checks, pagination, redaction, tenant isolation and consistency with stored records. Do not add destructive controls or raw-prompt display without explicit security review.”

### Phase 16 — Private remote access / Tailscale

“Review the approved network diagram and keep private networking separate from application authentication. Do not expose admin endpoints or change DNS/firewall settings without authorization; add a documented, reversible smoke test.”

### Phase 17 — Security hardening

“Start with a threat model, not a code change. Test secret flows, memory/tool trust boundaries, tenant isolation, dependencies/licenses, and injection/poisoning cases. Treat defenses as risk reduction, not prevention; default new memory/MCP features off.”

### Phase 18 — Testing and regression

“Turn approved reproducible defects and threat cases into tests at the correct layer. Do not use real credentials/providers in default CI; label external tests and skips. Preserve failure traces with secrets and sensitive content removed.”

### Phase 19 — CI/CD

“Review `.github/workflows/ci.yml`, lockfile consistency and current hosted-run status. Pin third-party actions to reviewed full commit SHAs, retain version comments, run configured checks, and provide exact run evidence. Do not weaken gates to obtain a green build.”

### Phase 20 — Production architecture

“Prepare an ADR covering deployment, backups, migrations, privacy/retention, observability, operational limits and rollback. Keep optional memory/offline/MCP components disabled by default and prove clean install/upgrade/restore before calling the architecture production-ready.”

## Status tracker

The statuses below copy the README snapshot at the cited commit; they are not live GitHub status. Recheck before use. [Verified; retrieved 2026-11-22] [1]

| Phase | Focus | Snapshot status | Local status / evidence to update |
|---:|---|---|---|
| 00 | Architecture and environment | Complete | ☐ Recheck current ADR and tests |
| 01 | Basic LiteLLM gateway | Complete | ☐ Recheck both stream modes |
| 02 | Provider expansion | In progress | ☐ Update capability evidence |
| 03 | Model registry | Complete | ☐ Verify runtime catalog |
| 04 | Virtual models / policies | Complete | ☐ Verify policy tests |
| 05 | Fallback engine | Implemented | ☐ Live failure remains unverified |
| 06 | Health monitoring | Implemented | ☐ Confirm cooldown paths |
| 07 | Observability | Implemented | ☐ Live-provider telemetry unverified |
| 08 | PostgreSQL | Complete | ☐ Migration/restore proof as needed |
| 09 | Authentication and API keys | Complete | ☐ Recheck secrets and key lifecycle |
| 10 | Budgets and rate limits | Implemented | ☐ Verify live rejection path if authorized |
| 11 | Capability-aware deterministic routing | Implemented | ☐ Complete evidence coverage |
| 12 | Measured deterministic scoring | Implemented | ☐ Baseline only; synthetic benchmark |
| 13 | ML-assisted routing | In progress; later gates blocked | ☐ Keep training disabled |
| 14 | Benchmarking | Planned | ☐ Not started |
| 15 | Admin dashboard | Planned | ☐ Not started |
| 16 | Private remote access / Tailscale | Planned | ☐ Not started |
| 17 | Security hardening | Planned | ☐ Full audit unverified |
| 18 | Testing and regression | Planned | ☐ Cross-cutting tests exist |
| 19 | CI/CD | Implemented locally; hosted status unverified | ☐ Record hosted run and pin action SHAs |
| 20 | Production architecture | Planned | ☐ Not started |

## References

[1]: https://github.com/yourfavCHEFP/SabiRoute/blob/9f162dede9f1320ec52f6cc654e1269b2e1e7e10/README.md "SabiRoute README, conventions, validation and roadmap at inspected commit"
[2]: https://github.com/yourfavCHEFP/SabiRoute/blob/9f162dede9f1320ec52f6cc654e1269b2e1e7e10/pyproject.toml "SabiRoute Python project configuration"
[3]: https://github.com/yourfavCHEFP/SabiRoute/blob/9f162dede9f1320ec52f6cc654e1269b2e1e7e10/Dockerfile "SabiRoute Dockerfile"
[4]: https://github.com/yourfavCHEFP/SabiRoute/blob/9f162dede9f1320ec52f6cc654e1269b2e1e7e10/uv.lock "SabiRoute locked dependency versions"
[5]: https://github.com/yourfavCHEFP/SabiRoute/blob/9f162dede9f1320ec52f6cc654e1269b2e1e7e10/.github/workflows/ci.yml "SabiRoute CI workflow"
[6]: https://github.com/yourfavCHEFP/SabiRoute/blob/9f162dede9f1320ec52f6cc654e1269b2e1e7e10/docs/deployment.md "SabiRoute deployment and migration guidance"
[7]: https://arxiv.org/abs/2410.10813 "LongMemEval long-term conversational memory benchmark"
[8]: https://arxiv.org/abs/2611.09721 "MemoryDojo memory-poisoning benchmark preprint"
[9]: https://docs.litellm.ai/docs/proxy/caching "LiteLLM caching documentation"
[10]: https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html "OWASP AI agent security guidance"
[11]: https://arxiv.org/abs/2406.13352 "AgentDojo prompt-injection benchmark"
[12]: https://raw.githubusercontent.com/BerriAI/litellm/v1.110.2/LICENSE "LiteLLM root license at pinned version"
[13]: https://docs.litellm.ai/docs/observability/custom_callback "LiteLLM custom callback documentation"
[14]: https://github.com/thedotmack/claude-mem "Claude-mem official repository and license statement"
[15]: https://raw.githubusercontent.com/BerriAI/litellm/v1.110.2/enterprise/LICENSE.md "LiteLLM enterprise license at pinned version"
