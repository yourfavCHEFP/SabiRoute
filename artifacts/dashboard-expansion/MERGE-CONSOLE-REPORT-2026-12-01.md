# Console merge reconciliation — 2026-12-01

Merge of `origin/main` (`dc5be41`) into `review/dashboard-expansion-20261201` (`fd78413`) on
branch `merge-consoles-20261201`. Merge base `b1447539`.

Two brief facts did not reproduce and are corrected here:

- The worktree HEAD was `dc5be41` (= `origin/main`), not `fd78413`. The merge branch was created
  from `fd78413` so it targets the review line the brief names.
- The dry `merge-tree` reported 89 conflicted files; the actual `git merge --no-ff` produced
  **29** unmerged paths.

## Tally

| Measure | Count |
|---|---:|
| Conflicted files | 29 |
| Resolved preferring `origin/main` | 26 |
| Resolved keeping the branch's unit of behaviour | 3 |
| Unresolved | 0 |
| Conflict markers remaining | 0 |

Per area: `src/`:9, `tests/`:10, `docs/`:3, `web/`:0, `tools/`:0, `config/`:1, `other/`:6.

## Kept from the branch (backend additions)

| Path | Branch unit preserved |
|---|---|
| `src/sabiroute/api/admin.py` | `GET /admin/usage/daily`, `GET /admin/requests/recent`, `MAX_USAGE_WINDOW_DAYS`, `USAGE_DEFINITIONS`, `usage_series` import — grafted onto main's store-executor refactor |
| `src/sabiroute/security/keys.py` | `ApiKeyStore` protocol declarations for `aggregate_daily_usage`, `first_usage_recorded_at`, `list_recent_usage` |
| `src/sabiroute/security/store.py` | `ix_sabiroute_request_usage_time` date-leading index + the three analytics methods |

Landed without conflict (branch-only): `src/sabiroute/monitoring/usage_series.py`,
`tests/test_usage_series.py`, `tests/test_admin_usage_analytics.py`, `tests/test_admin_refusal_paths.py`.

## Discarded branch hunks (`origin/main` won)

| Path | Branch content discarded |
|---|---|
| `.gitignore` | Branch lacked the local-agent/tooling ignores (`.claude/`, `.mcp.json`, `.playwright-cli/`, `brag-output/`, scan-outputs, review zips); main's kept |
| `README.md` | Branch phase-status table and script/limitations references (pre-2026-11-23 evidence) |
| `REPORTS-MANIFEST.sha256` | Branch digest manifest |
| `REPORTS-PROVENANCE.md` | Branch provenance note |
| `artifacts/phase-audit-scorecard-20261127.md` | Branch scorecard body |
| `config/config.yaml` | Branch model-alias set (`gpt-6-luna`, `kimi-k3.1-pro`, `MiniMax-M3`, `cerebras/gpt-oss-120b`) with 2026-11-27 verification comments and unverified capability flags |
| `docs/architecture-decision-record.md` | Branch ADR text |
| `docs/deployment.md` | Branch deployment guidance |
| `docs/routing.md` | Branch routing documentation |
| `reports/my_scorecard.md` | Branch scorecard |
| `src/sabiroute/api/completions.py` | Branch's older settlement/fallback body (main adds feature/outcome consistency and the request-transform path) |
| `src/sabiroute/api/health.py` | Branch's older readiness body (inline schema checks); main has `SchemaCheckCache` + bare verdict |
| `src/sabiroute/config/validation.py` | Branch had no `OptimizationPolicy` block; main adds it |
| `src/sabiroute/gateway.py` | Branch had no signals store, optimisation settings or store-executor wiring; main adds them |
| `src/sabiroute/main.py` | Branch had no dashboard mount, CSP/HSTS middleware or remote bind host |
| `src/sabiroute/security/redaction.py` | Branch had no `hf_`/`AIza`/JWT redaction |
| `tests/test_accounting_lineage.py` | Branch test body |
| `tests/test_admin.py` | Branch test body |
| `tests/test_admin_executor.py` | Branch test body |
| `tests/test_admin_lineage_http.py` | Branch test body |
| `tests/test_app_entrypoint_paths.py` | Branch test body |
| `tests/test_deployment.py` | Branch test body |
| `tests/test_deployment_migration_contract.py` | Branch test body |
| `tests/test_health_readiness.py` | Branch test body |
| `tests/test_r3_secret_leakage.py` | Branch test body |
| `tests/test_security_budgets_estimation.py` | Branch test body |

## Unresolved

None.

## For the owner

1. `config/config.yaml`: the branch carried a different alias set and 2026-11-27 verification
   comments; policy discarded them in favour of main's. Re-apply deliberately if still wanted.
2. The two new analytics endpoints call `state.store_executor.run` directly (branch code), not
   main's `_run_store` helper, so a store fault there surfaces as a raw 500 rather than the
   `key_store_unavailable` 503 envelope used elsewhere in `admin.py`.
3. `uv.lock` and `.github/**` were changed by the merge itself (no conflict; main's versions).
   They were not hand-edited.

## Auto-merge artefact (not a flagged conflict)

`tests/conftest.py` merged cleanly, but both sides had added the same helper, so the result
defined `enable_shared_inference` twice (`ruff` F811). The two definitions were byte-identical;
the duplicate was removed. No behaviour change, and because the file was never a flagged
conflict the tally above is unaffected.

## Verification

| Gate | Result |
|---|---|
| `ruff check src tests scripts config` | pass |
| `mypy src` | pass, 65 source files |
| `pytest tests -q` | 1566 passed, 15 skipped, 0 failed (63s) |

The 15 skips are environment-gated (Redis/PostgreSQL URLs unset), plus
`test_r6_registration_digest_conformance.py` "awaiting authorised ledger instantiation" —
all pre-existing and unrelated to this merge. Merge commit `aaae9dd`.
