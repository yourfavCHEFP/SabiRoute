# Test-coverage map: phases 21-48 (27 features)

Target repo: /Users/airm2/My ML Hub/SabiRoute. Date: 2026-12-05. Method: collect-only pytest (1174 tests) plus source grep over tests/. No test runs with network or paid APIs.

## Scope counts

- 28 phase rows (21-48) = 3 non-feature (21 hardening, 22 and 29 read-only spikes) + 25 feature phases holding 27 features.
- 27 features = 16 core + 11 SabiCrew. Phase 23 and phase 28 hold two features each.

## Per-phase map

| Phase | Feature(s) | Existing tests that touch it | Gap |
| 21 Supply-chain/CI hygiene | none (hardening) | test_r3_secret_leakage, test_r3_db_isolation, test_r3_off_loop_boundary (supply-chain-adjacent guards) | Partial: hygiene prompt exists, no dedicated S0 tests |
| 22 Protocol discovery | none (read-only spike) | none in tests/; discovery doc exists at docs/planning/reports/D1-PROTOCOL-DISCOVERY-2026-12-05.md | Zero spike tests, by design |
| 23 Capability evidence + route-decision record (#1, #4) | NONE: no admin-decisions endpoint, no evidence registry in tests/ or src | ZERO COVERAGE |
| 24 Cost provenance + budget reconciliation (#3) | Partial: test_usage_source, test_usage_series, test_quota_summary, test_user_quotas, test_admin_usage_analytics cover usage and quotas; no provenance or reconciliation tests | Gap: provenance and reconciliation untested |
| 25 Failure drills + circuit-breaker state (#2) | Partial: test_health, test_r5_deterministic_reliability cover health gates and half-open; test_shared_inference mentions incident drill strings only | Gap: no drill harness or breaker-state API tests |
| 26 Agent-protocol compatibility (A1) | NONE in this repo: no messages/responses route tests (worktree has test_fs001_* but main repo has zero hits for protocol keywords) | ZERO COVERAGE |
| 27 Config-as-code policies + setup CLI (#9) | Covered: test_fs005_policy_cli (29 tests) covers `config validate/diff/apply`, `setup`, the admin policy-identity endpoint, and the policy file's effect on resolution; test_policies, test_policies_validation, test_config_* remain for existing YAML validation | Gap: none for the v1 scope; deployments stay in config.yaml, which the file cannot extend |
| 28 Prompt-cache passthrough + OTel export (A2, A3) | NONE: zero hits for prompt-cache, otel, opentelemetry in tests/ and src | ZERO COVERAGE |
| 29 Harness discovery | NONE in tests/; discovery doc exists at docs/planning/reports/R-0-HARNESS-DISCOVERY-2026-12-05.md | Zero spike tests, by design |
| 30 Harness manifest v1 | NONE: zero manifest hits in tests/ | ZERO COVERAGE |
| 31 Seats (keys, budgets, capability gate, wire telemetry, per-seat ledger) | NONE: zero seat/manifest/gate hits in tests/ | ZERO COVERAGE |
| 32 Claude Code + Codex manifests | NONE | ZERO COVERAGE |
| 33 Memory trust boundary + poisoning defense | NONE: only unrelated poison-drill strings in test_completions and test_r5 | ZERO COVERAGE |
| 34 Memory lifecycle controls | NONE | ZERO COVERAGE |
| 35 Opt-in cross-client memory MVP | NONE: one cross-client executor test exists but is executor usability, not memory | ZERO COVERAGE |
| 36 Seat supervisor, isolated homes, journal + undo | NONE | ZERO COVERAGE |
| 37 Team spec, role guidance, shared memory | NONE | ZERO COVERAGE |
| 38 OpenRig interop | NONE | ZERO COVERAGE |
| 39 Community registry + conformance badges | NONE | ZERO COVERAGE |
| 40 Tool-call firewall (MCP proxy) | NONE: zero firewall/proxy hits in tests/ | ZERO COVERAGE |
| 41 Local-model fallback | NONE | ZERO COVERAGE |
| 42 Outcome capture API | NONE as a dedicated API; only incidental outcome strings in unrelated tests | ZERO COVERAGE |
| 43 Shadow evaluation | NONE: zero shadow hits in tests/ | ZERO COVERAGE |
| 44 Durable offline queue | NONE: queue tests are in-memory admission, not durable offline | ZERO COVERAGE |
| 45 Seat messaging + queues | NONE | ZERO COVERAGE |
| 46 Seat TUI or dashboard | NONE | ZERO COVERAGE |
| 47 Sandboxed execution platforms | NONE | ZERO COVERAGE |
| 48 Remote hosts for seats | NONE | ZERO COVERAGE |

## Zero-coverage list

Phases with zero coverage: 23, 26, 28, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48. Read-only spikes 22 and 29 hold no tests by design. Phase 21 has adjacent guards only.

Method note: main repo collect-only count is 1174 tests. The 1617/1797 figures from the stateOf row belong to the console-merge worktree and must not be cited for this repo.
