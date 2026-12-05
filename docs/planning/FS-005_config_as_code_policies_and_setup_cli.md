# FS-005: Config-as-code policies and setup CLI

- **Status:** Accepted 2026-12-05 (see `APPROVALS.md`). Acceptance keys to this document path: the FS number family is unresolved, so no renumbering is implied.
- **Date / owner:** 5 December 2026 / SabiRoute owner
- **Phase:** 27 in docs/planning/PHASE_MAP.md (the map is Proposed and unsigned; the number is provisional). Existing phases touched: 03 (model registry), 04 (virtual models / policies), 15 (admin dashboard, read-only consumer), 18 (regression tests), 19 (CI).
- **Base commit:** 28348bd. Evidence below was read from that tree.
- **Scope source:** SCOPE_v1.md feature 9 ("Config-as-code policies and a setup CLI", 8 ideal days, verdict "Raise priority. Onboarding is where OmniRoute is strong"). PHASE_MAP.md phase 27: 8 days.
- **Dependencies:** phase 26 K-1 (agent-protocol compatibility) per PHASE_MAP.md.

## User and task

A self-hosting developer wants to configure SabiRoute from a reviewed file, validate it before restart, and see exactly what changed. Today the only way to change routing policy is to edit config/config.yaml and restart.

## Problem and verified evidence

| Claim | Evidence | Tag |
|---|---|---|
| Configuration is a single YAML file validated at startup | config/loader.py with pydantic models in config/models.py and validation.py; README.md:316 says config/config.yaml is the single catalog | [Verified] |
| Six route policies exist as config, versioned as deterministic-v1 | README.md:329; config/models.py:70 | [Verified] |
| There is no setup or config subcommand | pyproject.toml:62-63 exposes only sabiroute.main:main; main.py:193-206 runs uvicorn and rejects every argument except -h/--help | [Verified] |
| Policies are stored only in YAML, not in the database | No policy table found in security/store.py metadata (tables are api keys, key budgets, rate limits, request usage, usage events, SabiChat sessions) | [Verified] |
| Admin surface already exists for keys, budgets and usage | api/admin.py:118-503 | [Verified] |

## Goals and non-goals

**Goals**

1. A versioned, schema-checked policy file (channels, aliases, routing rules, budgets defaults) that is the source of truth for a deployment.
2. sabiroute config validate, sabiroute config diff, sabiroute config apply --check-only.
3. A setup command that writes a minimal working config and prints the next steps without starting traffic.
4. A read-only admin endpoint showing the effective policy version and a digest of the loaded file, for the phase 15 dashboard.

**Non-goals**

- No live reload of routing policy in this phase; apply prints the restart command.
- No remote control plane, no Git integration, no drift daemon.
- No change to phases 00-20 behaviour defaults.
- No secret values in the policy file; credential references only, matching the existing rule.

## Design

- Policy file: config/policies.yaml with schema_version, policy_name, routes (alias -> policy), caps and defaults. Validated by a pydantic model that reuses config/models.py types.
- Effective configuration keeps today's loading path. The new loader validates the policy file first, then merges it over config.yaml with an explicit precedence rule recorded in the file header.
- validate exits non-zero with a stable error code per failure (schema, unknown alias, duplicate route, missing deployment).
- diff prints a unified diff of the effective routing table and the digest change.
- apply writes only when --write is passed; default is check-only.

```text
$ sabiroute config validate --file config/policies.yaml
ok  policies@3  6 routes  0 warnings
$ sabiroute config diff --against HEAD
- route coding-agent  policy=balanced
+ route coding-agent  policy=cost-first
```

## Data model and API/config

| Item | Shape |
|---|---|
| Policy file | config/policies.yaml, schema_version: 1 |
| Digest | SHA-256 over the normalized policy document, stored in settings at load |
| Admin read | GET /admin/config/policy -> {policy_name, schema_version, digest, loaded_at} |
| CLI | sabiroute config validate|diff|apply; sabiroute setup |

No database migration. No new runtime dependency beyond the existing PyYAML and pydantic stack.

## Security, privacy, licenses

- Config files never carry credential values; only references that resolve through the existing environment loader.
- The admin read endpoint requires an admin key (security/auth.py:103) and returns no secrets.
- Write access stays on the filesystem and in Git review. No network write endpoint is added.
- Clean-room implementation; no copied code from competitors.

## Acceptance tests

| Layer | Test |
|---|---|
| Unit | Schema validation accepts the shipped example and rejects unknown alias, duplicate route, bad schema_version with stable codes |
| Unit | Diff output is deterministic and order-stable |
| Contract | Effective routing table equals today's when the policy file matches config.yaml |
| Integration | sabiroute config validate exits 0 on the repository's shipped config in CI |
| Negative | apply without --write changes nothing on disk |
| Security | Non-admin cannot read /admin/config/policy; response contains no credential-shaped strings |
| Regression | Existing config loading tests and the 1165-test suite stay green; deterministic-v1 selection unchanged |

## Benchmarks

Not applicable to runtime latency. Record validation wall time on the shipped config (target under 200 ms) and diff output size. Synthetic only.

## Failure modes and rollback

| Failure | Behaviour | Rollback |
|---|---|---|
| Invalid policy file | Server refuses to start with the same error path as today's invalid YAML | restore previous file |
| Precedence surprise | diff command makes the effective table visible before restart | revert file |
| Digest mismatch after hand edit | startup warning names the file and digest | none needed |

## Estimate

8 ideal days: 2 validation model, 2 CLI, 2 diff/effective-table view, 1 admin read endpoint, 1 docs and CI. Confidence medium.

## Open questions (owner, safe default)

| # | Question | Safe default |
|---:|---|---|
| Q1 | Does the policy file override config.yaml on conflict, or is conflict an error? | Error on conflict in v1; explicit override flag later |
| Q2 | Should the setup command write into config/ or a separate profiles/ directory? | config/policies.yaml |
| Q3 | Is policy approval via Git review enough, or is an admin signature required? | Git review in v1 |

## Approval

Proposed by: agent (lead, 2026-12-05). Accepted by: SabiRoute owner  Date: 2026-12-05

*Recording note 2026-12-05: entered by the agent on the owner's explicit phase 21–27
authorization (relayed by orch-lead@factory, 2026-12-05 09:49Z); the acceptance is the owner's.
Acceptance keys to this document path because the FS number family is still unresolved.*
