# FS-004: Fallback failure drills and circuit-breaker state

- **Status:** Accepted 2026-12-05 (see `APPROVALS.md`). Acceptance keys to this document path: the FS number family is unresolved, so no renumbering is implied.
- **Date / owner:** 2 December 2026 / SabiRoute owner
- **Phase:** 25 in `PHASE_MAP.md`. Phase number is provisional and not renumbered here. Existing phases touched: 05 (fallback engine), 06 (health monitoring), 07 (observability), 14 (benchmark harness), 18 (regression tests). Phases 00–20 are not renumbered.
- **Base commit:** `fd78413cdf58f9f0b64765a3b1c4c904b895d727`. Working tree has tracked edits from other work (`docs/capabilities.md`, `docs/planning/APPROVALS.md`); evidence below is read from the committed tree. Part 2 preflight requires a clean tracked tree (`prompts/02_sliceA_evidence.md:41`).
- **Scope source:** `SCOPE_v1.md` feature 2 (failure drills and circuit-breaker state), catalog effort 6 ideal days; `PHASE_MAP.md` phase 25: 6. Scope table verdict: "Agree. Keep small; the value is published evidence, not the retry mechanism."
- **Dependencies:** phase 23 (FS-002), whose decision record supplies per-attempt linkage for drill evidence.

## User and task

An operator needs to know, before a bad night, that fallback and the breaker behave as documented under each failure class — and needs the result in a form they can re-run. Today the retry path, the failure threshold and the cooldown are implemented and unit-tested, but there is no published, repeatable drill that shows the state machine's behaviour across 429, 5xx, timeouts, disconnects and interrupted streams. The task is to build the drill harness, run it on synthetic fixtures, and publish the evidence — not to add a new retry mechanism.

## Problem and verified evidence

**[Verified, repository at `fd78413`, read 2026-12-02]**

- Breaker state is per-deployment and in-memory: `src/sabiroute/routing/health.py:12-32` `DeploymentHealth` holds `healthy`, `consecutive_failures`, `total_successes`, `total_failures`, `last_success`, `last_failure`, `cooldown_until` and `scoring_events`; `health.py:35-40` `HealthRegistry` keeps a plain dict with `failure_threshold: int = 3`, `cooldown_seconds: int = 30`, and a random `state_scope_id`. **State does not survive a process restart** `[Verified by reading the class]`.
- Trip and recover rules: `health.py:61-74` `mark_failure` increments counters, trips at the threshold and sets `cooldown_until = now + cooldown_seconds`; `health.py:48-59` `mark_success` clears cooldown; `health.py:76-91` `available()` grants a half-open retry when the cooldown has expired and **resets the failure budget** (`consecutive_failures = 0`) rather than re-tripping on the next error.
- Scoring can replay observations up to a timestamp: `health.py:93-109` `scoring_observation(as_of)`; the admin-visible state is `health.py:111-124` `snapshot()`.
- The router consumes exactly this state: `src/sabiroute/routing/router.py:212-222` splits capable candidates into `unhealthy` and `available`; `router.py:69-70` `NoRemainingDeploymentError` fires when every capable candidate has already been attempted.
- Retry classification in the request path: `src/sabiroute/api/completions.py:1645` `retryable = status is None or status >= 500 or status in RETRYABLE_STATUS_CODES`, with `completions.py:59` `RETRYABLE_STATUS_CODES = {401, 403, 429}`. A non-retryable outcome, or a reserved-budget request with unknown provider usage, stops the loop (`completions.py:1650`). Attempts are appended to the attempted set (`completions.py:1547`), so a deployment is not retried within one logical request.
- Failure categorization exists (`completions.py:196` `_error_category`), is recorded per attempt (`:1605`), and deadline expiry has its own label (`completions.py:1386` `last_error_category = "deadline_exceeded"`). Health is marked on failure (`completions.py:1597` `state.health.mark_failure`).
- An injection seam already exists for tests and embedders: `src/sabiroute/gateway.py:101-104` can be constructed with a custom LiteLLM boundary `client`, key store and rate limiter; `tests/test_fallback_injection.py:1` states its own scope: "Fallback failure-injection tests using in-process mocks (no live providers)."
- Existing tests that constrain this work: `tests/test_fallback_injection.py`, `tests/test_health.py`, `tests/test_health_readiness.py`, `tests/test_router_and_health_guards.py` `[Verified by file presence; not run for this document]`.
- A drill directory exists at the repository root, `sprint13-429-drill/`, containing a `drill-config-base.yaml` entry; its contents were not read `[Unverified]`. This spec does not assume it is a working harness.

**Open conflict found while reading:** `RETRYABLE_STATUS_CODES` includes **401 and 403** (`completions.py:59`). Retrying an authentication failure is only meaningful when per-deployment credentials can differ. The drill matrix below includes auth failures so the behaviour is measured and published rather than assumed; changing the set is an owner decision (Q1), not part of this phase.

**Per the planning catalog, not re-verified:** the README statement that provider failure/fallback has not been live-verified comes from the 2026-11-22 snapshot `[Unverified]`. No live calls are planned here (D-06), so the drill evidence is synthetic by design and is labelled as such.

## Goals and non-goals

**Goals**

1. One drill harness that runs the request path in-process against injected failure classes: 429, 500/502/503, request timeout, connection reset, stream interrupted mid-body, slow first token, malformed provider body, and 401/403.
2. Each scenario produces a machine-readable result and a human summary: attempts per logical request, whether fallback selected the next eligible deployment, breaker transitions (closed → open → half-open → closed), cooldown duration observed, terminal error class.
3. The report is reproducible: fixture hash, config, commit, machine, seed and limitations published; re-running produces the same verdicts.
4. Every verdict is one of pass / fail / unknown. An unmeasured property is `unknown`, never a pass.
5. No production behaviour changes and no live provider calls.

**Non-goals (explicit)**

- No new retry, hedging or circuit-breaker mechanism. If a drill exposes a defect, it is reported; fixing it is a separate row.
- No persistence of breaker state across restarts (Q2 default: unchanged).
- No chaos testing against a live gateway or real providers; no spend (D-06).
- No change to `RETRYABLE_STATUS_CODES` in this phase.
- No memory or protocol work.

## Novelty and prior art

Drill harnesses are ordinary engineering practice; no novelty is claimed. The claim this phase can support is narrow and checkable: "for these fixtures, at this commit, fallback and the breaker behaved as follows, and here is the run." No prevention or reliability-superiority claim is made from synthetic results.

## Design

**Harness shape.** A drill runner (test-level entry point, e.g. `tests/drills/` with a CLI wrapper under `scripts/`) builds a `GatewayState` with an injected fake LiteLLM client through the existing seam (`gateway.py:101-104`). It never touches a live provider and is not reachable from the HTTP server: there is no env flag that converts production into a drill target.

**Scenario matrix.** Each scenario is a fixture: ordered scripted responses per deployment.

| Scenario | Injection | Expected observable |
|---|---|---|
| Rate limited | 429 with `Retry-After` where present | Next eligible deployment attempted; retryable class recorded |
| Server error | 500 / 502 / 503 variants | Next eligible attempted; breaker counter increments |
| Timeout | client raises timeout | Bounded attempts; `deadline_exceeded` or timeout category; no hung request |
| Disconnect | connection reset before headers | Retryable; no partial body leaked to the client |
| Interrupted stream | stream ends mid-frame | Client sees a terminated stream, not a clean finish; failure recorded |
| Slow first token | delay before first byte | Deadline behaviour measured; category recorded |
| Malformed body | invalid JSON | Classified failure; no crash |
| Auth failure | 401 / 403 | **Measured, not judged**: whether the next deployment is attempted, per today's `RETRYABLE_STATUS_CODES` |
| Exhaustion | every deployment fails | `NoRemainingDeploymentError` path reached; terminal error class recorded |
| Breaker trip | N consecutive failures on one deployment | Open at `failure_threshold` (3), `cooldown_until` set |
| Half-open recovery | cooldown expires, then one failure | Fresh budget granted (`consecutive_failures` reset), not immediate re-trip |
| Budget stop | reserved budget + unknown provider usage | Loop stops as coded (`completions.py:1650`) |

Drills shorten `cooldown_seconds` via constructor injection rather than sleeping 30 real seconds; the report states the value used, so the published observation is honest about the substitution.

**Observation points.** Attempts and outcomes from the decision record (FS-002) when it exists; breaker state from `HealthRegistry.snapshot()` (`health.py:111-124`); latency from the existing tracker. The runner reads state, it does not modify production code paths.

**Result format.** JSON per scenario (`scenario`, `injected`, `attempts_per_request`, `deployments_attempted`, `breaker_transitions`, `cooldown_observed_s`, `terminal_class`, `verdict`) plus a Markdown summary generated from it. Stored as an artifact with the fixture hash; not in the database.

## Data model and API/config

- **No schema change.** No new tables, no new columns, no migration. Drill results are artifacts under the repository's reports convention.
- **No new API.** Breaker state is read from the existing `/admin/health` payload shape (`health.py:111-124`).
- **Config:** drill-only fields (scenario file path, shortened cooldown, artificial delays) live in the drill runner's own fixture config, never in `config/` deployment files.

## Security, privacy, licenses

- Synthetic only; no provider keys, no network. A drill that would need a real key is out of scope and must not be improvised.
- Fixtures contain no prompts from real users; any prompt used is synthetic and named.
- No secrets in artifacts; the report includes config with redacted credentials (none expected).
- No new dependency; the harness reuses the test stack and the injected-client seam.

## Acceptance tests

| Layer | Test |
|---|---|
| Unit | Breaker state machine: trip at 3, cooldown expiry, half-open fresh budget, success clears cooldown |
| Unit | Retry classification matrix incl. 401/403 documented as today's behaviour |
| Integration | Each scenario in the matrix runs in-process through the real request path with an injected client and terminates |
| Integration | Exhaustion path reaches `NoRemainingDeploymentError` and maps to the documented client error |
| Negative | Stream interruption does not present a truncated body as a complete answer |
| Regression | `test_fallback_injection.py`, `test_health*.py`, `test_router_and_health_guards.py` green; production paths untouched |
| Reproducibility | Same fixture set and seed → identical verdicts on a second run |

## Benchmarks

- **Fixtures:** the scenario matrix above, versioned and hashed.
- **Baseline:** current behavior at `fd78413`, no code change expected from this phase.
- **Metrics:** attempts per logical request per scenario, fallback success rate under injection, breaker trip/recovery timing (with the shortened cooldown disclosed), added latency of the drill path (harness only), and the number of `unknown` verdicts (a quality signal, not a success metric).
- **Environment:** in-process, no network, one named machine; report includes commit, config, fixture hash, seed, Python version.
- **Claim boundary:** results are labelled "synthetic drill, not live-provider evidence". No prevention or reliability claim.

## Failure modes and rollback

| Failure | Behaviour | Rollback |
|---|---|---|
| Drill harness can't reach the injected seam | Scenario reports `unknown` with the reason; never a pass | Fix harness; no product change |
| Scenario is flaky | Reported with its run count; verdict is `unknown` until stable | Excluded from the summary, listed as unproven |
| Shortened cooldown hides a real-duration problem | Report states the substitution; a separate long-cooldown run is optional (Q3) | Run full-duration variant |
| Drill reveals a product defect | Recorded as a finding with the failing fixture; **not** fixed in this phase | Separate row |
| Accidental live path | Runner constructs its own gateway; no env flag toggles production into drill mode | — |

## Dependencies and sequencing

Phase 23 (decision record) for per-attempt linkage; existing Phases 05–07, 14, 18. Lands after FS-002. FS-003's reconciliation report is not required, but drill reports quote cost fields when present.

## Estimate

**6 ideal builder-days** (catalog; `PHASE_MAP.md` phase 25), planning figure only.

Assumptions: the injected-client seam is sufficient for all scenarios (it is documented for tests and embedders, `gateway.py:101-104`); no live calls; one engineer; the existing drill directory requires no archaeology beyond a read. If interrupted-stream fidelity cannot be reproduced through the current seam, add 1–2 days and report the gap instead of faking it.

## Open questions (owner, safe default)

| ID | Question | Safe default |
|---|---|---|
| Q1 | Should 401/403 remain in `RETRYABLE_STATUS_CODES` (`completions.py:59`)? | Leave unchanged; drill measures and publishes current behaviour |
| Q2 | Should breaker state survive a restart? | No change in this phase; reported as a limitation |
| Q3 | Is a full-duration cooldown run (30s) required in addition to the shortened one? | Optional; disclose substitution in every report |
| Q4 | Where do drill artifacts live? | `artifacts/` with fixture hash and commit in the name |
| Q5 | May drills run in CI on every push? | Yes, synthetic and fast; full matrix on demand |

## Approval

Approved by: SabiRoute owner  Date: 2026-12-05  Conditions: none

*Recording note 2026-12-05: entered by the agent on the owner's explicit phase 21–27
authorization (relayed by orch-lead@factory, 2026-12-05 07:25Z); the acceptance is the owner's.
Acceptance keys to this document path because the FS number family is still unresolved.*
