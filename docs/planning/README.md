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
| `TBR-10_memory_storage_slice2.md` | ADR-001 in-memory activation | agents | **Proposed — not accepted**; unsigned `TBR-10-SIGNATURE.md` awaiting owner |
| `TBR-11_fleet_boundary_confirmation.md` | Fleet stays outside the gateway | owner and agents | Accepted (2026-12-06) |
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

| ID | Item | Document | Depends on | Spec accepted | Branch | Status |
|---|---|---|---|---|---|---|
| S0 | Phase 0 hygiene (A4) | prompts/00 | none | n/a | | Not started |
| D1 | FS-001 discovery (read-only) | prompts/01 | none | n/a | | Not started |
| A-1 | Capability evidence + route-decision record (features 1, 4) | FS-002_capability_evidence_and_route_decision_record.md | S0 | Yes | feat/phase23-capability-evidence | In review |
| A-2 | Cost provenance (feature 3) | FS-003_cost_provenance.md | A-1 | Yes | feat/phase24-cost-provenance | In review |
| A-3 | Failure drills (feature 2) | FS-004_failure_drills.md | A-1 | Yes | feat/phase25-failure-drills | In review |
| K-1 | `/v1/models` + Anthropic Messages, non-streaming (A1 M0, M1) | FS-001 | S0, D1 | No | | Not started |
| K-2 | Anthropic streaming + tool use (A1 M2) | FS-001 | K-1 | No | | Not started |
| K-3 | OpenAI Responses (A1 M3) | FS-001 | K-2 | No | | Not started |
| K-4 | Config-as-code policies + setup CLI (feature 9, FS-001 M4) | FS-005_config_as_code_policies_and_setup_cli.md | K-1 | Yes | feat/phase27-config-as-code | In review |
| K-5 | Prompt-cache passthrough + OpenTelemetry (A2, A3) | FS-001 M5 | K-2 | No | | Not started |
| B-1 | Memory trust boundary (feature 5) | ADR-001 + FS-006 (to write) | K-3, A-1 | No | | Not started |
| B-2 | Memory lifecycle controls (feature 8) | FS-006 | B-1 | No | | Not started |
| B-3 | Opt-in cross-client memory MVP (feature 6) | FS-006 | B-2 | No | | Not started |
| L-1 | Tool-call firewall via controlled MCP proxy (feature 10) | later ADR | B-3 | No | | Deferred |
| L-2 | Local-model fallback (split from feature 12) | later FS | A-3 | No | | Deferred |
| L-3 | Outcome capture API (feature 7) | later FS | B-3 | No | | Deferred |
| L-4 | Shadow evaluation, synthetic harness only (feature 11) | later FS | A-1 | No | | Deferred |
| L-5 | Durable offline queue (feature 12) | later FS | L-2 | No | | Deferred |

## Keeping these documents honest
Change a status line only through `APPROVALS.md`. When reality disagrees with a document, fix the document in its own commit and note why. Do not renumber existing roadmap phases.
