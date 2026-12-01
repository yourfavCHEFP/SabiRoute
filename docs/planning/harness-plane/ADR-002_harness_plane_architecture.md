# ADR-002: Harness Plane architecture (seats, manifests, model plane)

- **Status:** Proposed (see `APPROVALS_ADDENDUM.md`). No code until accepted.
- **Date / owner:** 27 November 2026 / SabiRoute owner
- **Existing phases:** 01 (request path), 09 (keys and identity), 10 (budgets), 11 (capability derivation), 12 (routing), 14 (benchmarks), 15 (observability), 17 (security), 18 (tests), 20 (production architecture)
- **Base commit:** re-verify in R-0 (last verified `9f162dede9f1320ec52f6cc654e1269b2e1e7e10`, 2026-11-22; history since rewritten)
- **Scope source:** `HARNESS_PLANE_SCOPE.md` (items R-0 to R-6), decisions D-07 to D-12 (proposed)

## Context and evidence
**[Verified, SabiRoute clone 2026-11-22]** Model traffic enters at `POST /v1/chat/completions`; no `/v1/models`, `/v1/messages` or `/v1/responses` route; Bearer client keys with a client/admin boundary; budgets and rate limits; capability derivation for tools and streaming; LiteLLM pinned at 1.110.2; credentials in request bodies are rejected.
**[Verified, OpenRig clone 2026-11-27]** See `reference/OPENRIG_TEARDOWN.md`: no model plane, graded community-harness support, invasive global config writes without rollback guarantee, permissive defaults for the operator seat.
**[Verified, documentation]** Claude Code connects to a gateway through environment variables; Codex custom providers need the Responses protocol; OpenCode accepts an OpenAI-compatible custom provider (see `reference/HARNESS_COMPAT_MATRIX.md`).
**[Inference]** The most defensible value is the layer OpenRig lacks: one governed model plane for any harness. Harnesses are volatile; the manifest, the conformance tests and the compatibility matrix are what make that sustainable.

## Options
| Option | Description | Verdict |
|---|---|---|
| A. Depend on OpenRig | Ship SabiRoute as a provider for OpenRig and stop | Cheapest, but no product surface of our own, depends on an external roadmap, Node and tmux stack |
| B. Native full rebuild | Rebuild a rig orchestrator (daemon, TUI, queues, workflows) in Python | Rejected: OpenRig has 200 migrations and 2,268 test files of accumulated behavior; impossible for one part-time builder |
| **C. Phased native Harness Plane + interop** | Manifest + model plane + wire telemetry first; thin supervisor second; export OpenRig presets so OpenRig users can adopt SabiRoute | **Chosen** |

## Decision
1. **Seat.** A seat is a named, project-scoped binding of: harness manifest and version, virtual model, ephemeral seat key, budget and rate limits, permission profile, working directory and an isolated home directory.
2. **Model plane.** A harness never receives a provider key. It receives only a seat key valid against SabiRoute. All seat traffic passes the existing pipeline (authentication, budgets, capability, health, routing, telemetry). No bypass and no direct provider route.
3. **Seat keys.** Ephemeral per launch (D-12), hashed at rest, revoked on stop, scoped to the model plane only: never admin, never memory-accept (ADR-001), never another seat's data. Passed to the harness by environment variable, never in argv, never in a rendered file.
4. **Identity.** The seat is derived from the key. A seat id supplied in headers or bodies is never authoritative (extends D-03).
5. **Manifest.** Declarative data, never code: argv lists, no shell, unknown fields refused, secrets by reference only, file writes confined to the seat home with mode 0600, version-conditional templates, `verified_against` required, `tested` status only with a conformance pass. Normative spec: `HARNESS_MANIFEST_SPEC_v1.md`. Registry entries are checksummed.
6. **Capability gating.** Before launch the seat's virtual model is checked against the manifest's `requires` (tools, streaming, context, protocol). Unknown capability evidence blocks the launch with an explainable reason unless the owner passes an explicit override, which is recorded.
7. **Wire telemetry.** Seat state (`working`, `idle`, `blocked`, `degraded`, `unknown`), tokens, cost and latency are inferred from gateway traffic only. A harness doing local work without model calls reads `unknown` or `idle (no model traffic)`; the system never claims more than it can see.
8. **Configuration isolation.** Each seat gets its own home directory and environment variables that redirect the harness's config location (for example a config-directory variable). **No write to the user's global harness config by default.** Any global or project-file change needs an explicit flag, a diff preview, a backup, a journal entry with before and after hashes, and is reversible with `seat undo`.
9. **Permissions (D-11, D-04).** Manifest permission modes map to the harness's own flags (a client adapter). Default is the least-privilege mode. Full access needs `--allow-full-access --reason "..."`, stored in the seat record. SabiRoute does not filter tool calls on the wire (D-04).
10. **Supervisor (R-3).** Seats are OS processes owned by SabiRoute. tmux if present, otherwise a PTY; the choice is made in R-0 on evidence. Logs are redacted. No silent fallback to a provider if the gateway is down: the seat shows the error.
11. **Cost and budgets.** Per-seat ledger from gateway settlement with provenance (estimate, provider-reported, unknown). Budget caps are enforced by the gateway; each manifest declares what the harness does on a budget error so the UI can say so.
12. **Memory (ADR-001).** Accepted project memory reaches every seat through the gateway regardless of harness. Seats may only *propose*; never accept.
13. **Interop (R-5).** Export-only OpenRig community presets first; import of a subset of rig specs later. No OpenRig code or text copied (D-09).
14. **Naming (D-10).** No use of the OpenRig name or branding.
15. **Failure behavior.** Memory or telemetry failure never blocks seat traffic (fail open for availability, logged). Authentication, key-scope and budget failures deny (fail closed). Launch failures leave no seat key active.

**Out of scope here:** messaging and queues, TUI, sandbox execution platforms, remote hosts, wire-level tool-call filtering.

## Threat model
**Assets:** provider keys, seat keys, user's global configs, project files, other seats' data, budget.
**Actors:** malicious or buggy manifest, compromised harness, prompt-injected agent, another tenant, curious local user, supply-chain attacker on the registry.

| ID | Threat | Attack path | Mitigation (rule) | Residual risk | Test |
|---|---|---|---|---|---|
| T1 | Malicious manifest | Manifest runs arbitrary code | Data only, argv list, no shell wrappers, unknown fields refused (5) | Harness itself is powerful | Validator rejects shell wrappers and unknown fields |
| T2 | Seat key theft | Key read from process list, logs or files | Env only, never argv or files, short TTL, scope-limited, redacted logs (3) | Same-user process can read env | Key never present in argv, files or logs |
| T3 | Path traversal in rendered files | `../` or absolute targets or symlinks | Targets confined to seat home, reject symlinks, mode 0600 (5, 8) | Filesystem race | Traversal and symlink fixtures |
| T4 | Global config corruption | Connect edits user's real config | Isolation, journal, undo, hashes (8) | Opt-in global edits | Before/after hash test |
| T5 | Privilege escalation via harness flags | Manifest or user enables full access silently | Least-privilege default, explicit recorded flag (9) | User chooses full access | Default mode test; escalation record test |
| T6 | Budget runaway | Agent loop burns money | Per-seat budget and rate limits, kill on exhaustion (3, 11) | Spend up to the cap | Cap enforcement test |
| T7 | Cross-seat leakage | Shared cwd, shared keys | Per-seat home and key; memory scoping (3, 12) | Shared project directory by design | Key-scope matrix test |
| T8 | Telemetry spoofing | Seat reports a state it is not in | State inferred from gateway only (7) | Local-work blind spot | Inference test vs ground truth |
| T9 | Stale manifest | Harness updated, flags changed | `verified_against`, version probe, warning on mismatch (5) | Silent behavior change | Version-mismatch warning test |
| T10 | Secrets in logs or telemetry | Keys or prompts in output | Redaction, ids and counts only | Novel secret formats | Log-scan test with canary |
| T11 | Prompt injection through managed guidance blocks | Injected text in a managed file | Opt-in only, marked block, provenance recorded (8) | Model obeys it | Marker and provenance test |
| T12 | Seat sprawl | Many seats exhaust resources | Per-project seat cap, per-key limits | Local resource use | Cap test |

## Data model (proposed names)
`harness_manifest` (id, version, sha256, status, source), `seat` (id, project, name, manifest_id, virtual_model, status, permission_profile, reason, created), `seat_key` (seat_id, key_hash, expires_at, revoked_at), `seat_event` (seat_id, type, request_id, at, meta without content), `seat_change_journal` (seat_id, path, before_hash, after_hash, backup_ref, at). Migrations additive, reversible, behind `harness_plane.enabled: false`.

## Acceptance tests
Unit: manifest validation (all rules), template rendering, secret-by-reference, path confinement. Integration (disposable PostgreSQL and Redis, stub upstream): seat key lifecycle, scope and budget enforcement, capability gating, per-seat ledger, state inference. Security: the threat-model tests above. Regression: with the flag off, all existing routes behave exactly as before. Conformance: each tested manifest connects its real pinned harness binary to a stub upstream and completes one prompt.

## Benchmarks
See the proof gates in `HARNESS_PLANE_SCOPE.md`. No superiority claim without the published protocol.

## Licenses
Independent implementation. If OpenRig text or code is ever reused, keep Apache-2.0 headers, mark changes and add a `NOTICE` entry. Do not import LiteLLM's `enterprise/` directory. Engineering guidance, not legal advice.

## Effort
R-1 8-12, R-2 10-15, R-2b 3-5 (Harness Connect), R-3 12-18, R-4 6-10, R-5 4-6, R-6 4-6 ideal days; my estimates, unverified. Re-estimate after R-0.

## Open questions (owner, safe default)
| ID | Question | Safe default |
|---|---|---|
| Q1 | Seat key TTL | 12 hours |
| Q2 | tmux or PTY supervisor | Decide in R-0; default tmux when present |
| Q3 | Per-project seat cap | 8 |
| Q4 | May `seat connect` ever edit project files (`AGENTS.md`, `CLAUDE.md`) | Only with an explicit flag, managed block, journaled |
| Q5 | Which harness is the second reference after OpenCode, Claude Code and Codex | Pick after R-0 evidence |

## Approval
Approved by: ______ Date: ______ Conditions: ______
