# SabiRoute planning docs

Read this first. These documents guide the build; they are not the product. Work in small, approved slices.

## Read order for agents
1. This README.
2. `SCOPE_v1.md` (what to build, in what order, decisions already made).
3. The ADR or FS document for the slice you were given (`ADR-001...`, `FS-001...`).
4. `BUILD_GUIDE.md` (working rules, templates, definition of done).
5. `BUILD_MAP.md` only for phase details.
Do not load `reference/` unless a task tells you to. It is background and contains time-sensitive facts.

## Precedence (when documents disagree)
`owner decisions > accepted ADR/FS documents > SCOPE_v1.md > BUILD_MAP.md > BUILD_GUIDE.md > reference/`

Owner decisions are D-01 to D-06 in `SCOPE_v1.md` plus anything the owner states later and records there. Follow the higher document, and report the conflict in your reply. Never pick silently.

## Index
| File | Job | Audience | Status |
|---|---|---|---|
| `SCOPE_v1.md` | What to build and in what order; adopted decisions; agreed deferrals | owner and agents | Proposed until signed in `APPROVALS.md` |
| `ADR-001_memory_trust_boundary.md` | How memory is built safely (rules, threat model, tests) | agents | Proposed |
| `FS-001_agent_protocol_compatibility.md` | Buildable spec for Anthropic/Responses endpoints, setup CLI, cache passthrough, OTel | agents | Proposed |
| `FS-002_event_webhooks.md` | Buildable spec for signed event webhooks (request failure, budget exhaustion, cooldown) — Tier B | agents | Accepted (2026-12-04) |
| `FS-003_api_key_lifecycle.md` | Buildable spec for key listing, per-key model allowlist, and `GET /v1/models` — Tier B | agents | Accepted (2026-12-04) |
| `FS-007_per_protocol_endpoints.md` | Per-protocol endpoint and alias management (Tier B §3 row) | owner and agents | Accepted (2026-12-05) |
| `TBR-01_free_tier_rankings.md` | Read-only free-tier ranking over probe evidence (Tier B §3 row 7) | agents | Accepted (2026-12-06) |
| `TBR-02_console_insights.md` | Read-only playground / radar / tools aggregation (Tier B §3 row 10) | agents | Accepted (2026-12-06) |
| `TBR-03_tool_call_firewall.md` | Deny-by-default tool-call filter, first slice (Tier B §3 row 5) | agents | Accepted (2026-12-06) |
| `TBR-04_batch_jobs.md` | Bounded in-memory batch state machine (Tier B §3 row 4) | agents | Accepted (2026-12-06) |
| `TBR-05_cli_agent_fleet_boundary.md` | Fleet boundary: accepted, not absorbed (Tier B §3 row 6) | owner and agents | Accepted (2026-12-06) |
| `TBR-SLICE2-SIGNATURE.md` | Owner's signed slice-2 acceptance | owner | **Signed 2026-12-06** |
| `TBR-06_persistence_slice2.md` | Durable job state, tenant-keyed | agents | Accepted (2026-12-06) |
| `TBR-07_gateway_tool_filter_wiring.md` | Tool-call filter on the response path | agents | Accepted (2026-12-06) |
| `TBR-08_mcp_server_slice2.md` | One MCP HTTP surface | agents | Accepted (2026-12-06) |
| `TBR-09_batch_worker_slice2.md` | Bounded in-process worker | agents | Accepted (2026-12-06) |
| `TBR-10_memory_storage_slice2.md` | ADR-001 in-memory activation | agents | Accepted (2026-12-06); signed `TBR-10-SIGNATURE.md` |
| `TBR-11_fleet_boundary_confirmation.md` | Fleet stays outside the gateway | owner and agents | Accepted (2026-12-06) |
| `TBR-12_response_caching.md` | Bounded, tenant-keyed, off-by-default response cache (Tier B §3 row 8) | agents | Accepted (2026-12-07) |
| `TBR-13_conversations.md` | Opt-in, redacted, bounded conversation store (Tier B §3 row 9) | agents | Accepted (2026-12-07) |
| `TBR-12-TBR-13-SIGNATURE.md` | Owner's acceptance page for TBR-12 and TBR-13 | owner | **Signed 2026-12-07** |
| `BUILD_GUIDE.md` | Working manual, templates, definition of done, status tracker | agents | Working document |
| `BUILD_MAP.md` | Phase-mapped plan (sequencing superseded by `SCOPE_v1.md`) | agents | Working document |
| `APPROVALS.md` | How and when the owner accepts a document | owner | Open |
| `prompts/` | Ready-to-paste prompts, including the Build Conductor (`10_conductor_paste_version.md`) | owner | Ready |
| `discovery/` | Output folder for read-only investigation reports | agents | Empty |
| `reference/` | Validation report, competitor matrix, feature catalog, diagrams, investor notes | owner (agents on request) | Background |

## How work is handed over
Give an agent one slice at a time, using the prompt for that slice. Order:
1. `prompts/00_slice0_hygiene.md` (Slice 0: CI, container and dependency hygiene).
2. `prompts/01_fs001_discovery.md` (read-only; produces the report that firms up FS-001 estimates).
3. Slice A: `prompts/02_sliceA_evidence.md` (specs first, then code after approval).
4. Kit (FS-001 milestones), then Slice B (ADR-001 memory), then Later items from `SCOPE_v1.md`.

Every slice follows spec, then owner approval, then code, then tests and benchmark, then a report with evidence.

## Stop conditions (the agent must stop and ask)
- The spec for the slice is not marked Accepted.
- The working tree has tracked changes. Use a separate worktree instead of stashing or resetting: `git worktree add ../SabiRoute-<slice> HEAD`.
- A change would alter a public API, a stored data format, or authentication behavior beyond the spec.
- Anything would print, log or store a secret.
- Estimates or assumptions in a document turn out to be wrong. Report the difference instead of forcing the plan.

## Evidence rules
Tag claims `[Verified]` (checked in code, docs or a run, with file and line or URL), `[Inference]`, or `[Unverified]`. No "better than a competitor", savings, prevention or "nobody has this" claim without a dated, reproducible measurement or a recorded search. Effort numbers are builder estimates, not measurements.

## Status board (update as work progresses; agents set only "In review")
Call the conductor anytime: `/sabi-build status`, `/sabi-build next` (or paste `prompts/10_conductor_paste_version.md`).

**Board updated 2026-12-11.** Statuses below verified against `origin/main` merge history and the reports in `reports/`. Phases 21-48 are built and merged; FS-001 to FS-015 are accepted per `APPROVALS.md`. The full suite on `main` at `31a4ffc` is 2889 passed / 17 skipped (environment-gated Redis and PostgreSQL only).

| ID | Item | Document | Depends on | Spec accepted | Branch | Status |
|---|---|---|---|---|---|---|
| S0 | Phase 0 hygiene (A4) — phase 21 | prompts/00 | none | n/a | feat/phase21-slice0 | Done — merged #62 (`baf86b9`); report `reports/SLICE0-2026-12-05.md` |
| D1 | FS-001 discovery (read-only) — phase 22 | prompts/01 | none | n/a | | Done — merged #62; report `reports/D1-PROTOCOL-DISCOVERY-2026-12-05.md` |
| A-1 | Capability evidence + route-decision record (features 1, 4) — phase 23 | FS-002_capability_evidence_and_route_decision_record.md | S0 | Yes | feat/phase23-capability-evidence | Done — merged #55, #62; report `reports/FS-002-2026-12-05.md` |
| A-2 | Cost provenance (feature 3) — phase 24 | FS-003_cost_provenance.md | A-1 | Yes | feat/phase24-cost-provenance | Done — merged #62; report `reports/PHASE24-2026-12-05.md` |
| A-3 | Failure drills (feature 2) — phase 25 | FS-004_failure_drills.md | A-1 | Yes | feat/phase25-failure-drills | Done — merged #62; report `reports/PHASE25-2026-12-05.md` |
| K-1 | `/v1/models` + Anthropic Messages, non-streaming (A1 M0, M1) — phase 26 | FS-001 | S0, D1 | Yes (FS-001) | feat/phase26-protocol-conformance | Done — merged #58, #62; report `reports/PHASE26-2026-12-05.md` |
| K-2 | Anthropic streaming + tool use (A1 M2) — phase 26 | FS-001 | K-1 | Yes (FS-001) | feat/phase26-protocol-conformance | Done — merged #58, #62 |
| K-3 | OpenAI Responses (A1 M3) — phase 26 | FS-001 | K-2 | Yes (FS-001) | feat/phase26-protocol-conformance | Done — merged #58, #62 |
| K-4 | Config-as-code policies + setup CLI (feature 9, FS-001 M4) — phase 27 | FS-005_config_as_code_policies_and_setup_cli.md | K-1 | Yes | feat/phase27-config-as-code | Done — merged #61, #62; report `reports/PHASE27-2026-12-05.md` |
| K-5 | Prompt-cache passthrough + OpenTelemetry (A2, A3) — phase 28 | FS-001 M5 | K-2 | Yes (FS-001 M5) | | Done — merged #59 (M5a), #60 (M5b) |
| R-0 | Harness discovery and verification (read-only) — phase 29 | harness-plane/prompts/21 | S0, D1 | n/a | | Done — merged #62; report `reports/R-0-HARNESS-DISCOVERY-2026-12-05.md` |
| R-1 | Harness manifest v1: spec, validator, renderer, conformance, OpenCode reference — phase 30 | harness-plane/FS-007 (H0, H1, H4) | R-0, K-1 | Yes (FS-007) | feat/fs007-h4-h5 | Done — H0/H1 merged #62 (`reports/PHASE29-2026-12-05.md`, `PHASE30-2026-12-05.md`); H4 conformance runner merged #70 |
| R-2 | Seats: keys, budgets, capability gate, wire telemetry, per-seat ledger, `seat connect` — phase 31 | harness-plane/FS-007 (H2, H3, H5) | R-1, A-1, A-2 | Yes (FS-007) | feat/fs007-h4-h5 | Done — H2/H3 merged #65; H5 `seat connect` merged #70 |
| R-2b | Claude Code and Codex manifests - phase 32 | harness-plane/FS-007 (H6) | R-2, K-2, K-3 | Yes (FS-007) | | Done - manifests in `src/sabiroute/harness/manifests/`; merged #62 |
| B-1 | Memory trust boundary (feature 5) - phase 33 | ADR-001 + FS-006 | K-3, A-1 | Yes (FS-006 accepted 2026-12-07) | | Done - ADR-001 primitives #63; TBR-10 #71; FS-006 lifecycle #77/#88 |
| B-2 | Memory lifecycle controls (feature 8) - phase 34 | FS-006 | B-1 | Yes (accepted 2026-12-07) | feat/phase34-memory-lifecycle | Done - merged #77; report `reports/PHASE34-2026-12-07.md` |
| B-3 | Opt-in cross-client memory MVP (feature 6) - phase 35 | FS-006 | B-2 | Yes (accepted 2026-12-07) | | Done - merged #88 |
| L-1 | Tool-call firewall via controlled MCP proxy (feature 10) | ADR-003 | B-3 | Yes (ADR-003) | | Done - merged #87; report `reports/PHASE40-2026-12-08.md` |
| L-2 | Local-model fallback (split from feature 12) | FS-010 (accepted) | A-3 | Yes | | Done - merged #96; streaming fallback fails closed (recorded gap) |
| L-3 | Outcome capture API (feature 7) | FS-011 (accepted) | B-3 | Yes | | Done - merged #94; report `reports/PHASE42-2026-12-09.md` |
| L-4 | Shadow evaluation, synthetic harness only (feature 11) | FS-012 (accepted) | A-1 | Yes | | Done - merged #95; report `reports/PHASE43-2026-12-09.md` |
| L-5 | Durable offline queue (feature 12) | FS-013 (accepted) | L-2 | Yes | | Done - merged #96; report `reports/PHASE44-2026-12-09.md` |

## Keeping these documents honest
Change a status line only through `APPROVALS.md`. When reality disagrees with a document, fix the document in its own commit and note why. Do not renumber existing roadmap phases.
