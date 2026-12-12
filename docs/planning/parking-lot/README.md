# Parking lot specs (P-1, P-2, P-4..P-8)

Seven specs drafted 2026-12-11 for the parking-lot candidates in
[`../PHASE_MAP.md`](../PHASE_MAP.md). **All are Proposed.** None is authorised
to build until the owner signs its decision block in
[`../APPROVALS.md`](../APPROVALS.md).

| ID | Spec | Catalog score | Phase | Build now? |
|---|---|---:|---|---|
| P-1 | [Automatic model onboarding](P-1_automatic_model_onboarding.md) | 55 | TBD | Yes — read-only discovery, patch-only |
| P-2 | [Semantic caching](P-2_semantic_caching.md) | 50 | TBD | Yes — exact-match first, semantic off |
| P-4 | [Traffic distillation](P-4_traffic_distillation.md) | 47 | TBD | Capture only; training stays gated ([gate](P-4_gate.md)) |
| P-5 | [Hedged requests](P-5_hedged_requests.md) | 48 | TBD | Yes — off by default |
| P-6 | [Tenant RBAC, SSO](P-6_tenant_rbac_sso.md) | 44 | TBD | Yes — roles + OIDC + audit |
| P-7 | [Batch scheduler](P-7_batch_scheduler.md) | 42 | TBD | Only when an async workload exists |
| P-8 | [Credits, payments](P-8_credits_payments.md) | 28 | TBD | Ledger only; no payment processing |

## What each spec needs from the owner

Each spec ends with a decision block (`D-Pn-A`, `D-Pn-B`, ...). Signing the
block in `APPROVALS.md` is what authorises the build. The specs are written so
the safe default is the recommended answer; the owner can overturn any of them.

## Ordering

P-1 and P-2 are independent and can run in parallel. P-5 depends on the
fallback and health paths (already built). P-4 depends on FS-011 (built) and
the Phase 13 gate (closed). P-6 depends on phase 09 (built). P-7 depends on
FS-013 (built) and should wait for a real async workload. P-8 depends on
phase 24 (built) and the contracts/tax/fraud review (not started).

## Build status (2026-12-12)

All seven accepted specs are built, three slices each, one PR per slice. Every
feature is off by default or read-only; nothing here changes the client `/v1`
path, and the Phase 13 training gate stays closed.

| ID | Phase | Slices (PRs) | Default |
|---|---:|---|---|
| P-1 | 50 | #123, #136, #143 | read-only discovery; `--apply` needs `--yes` |
| P-2 | 51 | #127, #137, #144 | exact cache off; semantic layer off |
| P-4 | 52 | #132, #138, #150 | capture off; export read-only; training not authorized |
| P-5 | 53 | #129, #139, #145 | hedging off per route |
| P-6 | 54 | #131, #140, #148 | roles unchanged when unconfigured; OIDC off; audit off |
| P-7 | 55 | #134, #141, #154 | job API refuses unless `queue.enabled` |
| P-8 | 56 | #133, #142, #156 | ledger only; A2A hook off and review-gated |

P-3 (phase 49, FS-015 MCP/skills registry) is **not** in this list: its
acceptance is disputed and under owner review. Its code is built and stays off
by default; no further work happens on it until the owner decides.
