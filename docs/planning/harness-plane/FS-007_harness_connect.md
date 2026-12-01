# FS-007: Harness Connect (manifest, seats, wire telemetry)

- **Status:** Proposed (see `APPROVALS_ADDENDUM.md`)
- **Date / owner:** 27 November 2026 / SabiRoute owner
- **Existing phases:** 01, 09 (keys), 10 (budgets), 11 (capability), 12 (routing), 14 (benchmarks), 15 (observability), 17, 18
- **Base commit:** re-verify in R-0 (last verified `9f162dede9f1320ec52f6cc654e1269b2e1e7e10`, 2026-11-22)
- **Scope source:** `HARNESS_PLANE_SCOPE.md` items R-1, R-2, R-2b; architecture in `ADR-002_harness_plane_architecture.md`; manifest format in `HARNESS_MANIFEST_SPEC_v1.md`
- **Effort (my estimates, unverified):** R-1 = H0 + H1 + H4 = 8-12 days; R-2 = H2 + H3 + H5 = 10-15; R-2b = H6 = 3-5. Re-estimate after R-0.
- **Depends on:** R-0; K-1 (`GET /v1/models`) for R-1; A-1 (capability evidence and route-decision record) and A-2 (cost provenance) for R-2; K-2 and K-3 (Anthropic and Responses routes) for R-2b

## User and task
A developer wants to run OpenCode, Claude Code, Codex or another harness against any model SabiRoute offers, with one command, a key that cannot do harm, a spending cap, and a clear view of what each harness is doing and costing.

## Problem and evidence
**[Verified]** SabiRoute has the model route, keys, budgets, capability derivation and telemetry (clone of 2026-11-22). It has no concept of a harness, a seat, a per-seat key or per-seat reporting. OpenRig lacks a model plane and grades community harness support; see `reference/OPENRIG_TEARDOWN.md`. Harness connection methods are documented in `reference/HARNESS_COMPAT_MATRIX.md`; none is tested yet.

## Goals and non-goals
**Goals**
1. A validated, versioned manifest format and a loader (`HARNESS_MANIFEST_SPEC_v1.md`).
2. `sabiroute seat connect <harness> --model <virtual-model>`: create a seat, issue an ephemeral seat key, check capability, render the harness config into an isolated seat home, and either print the launch command or run the harness in the foreground.
3. Per-seat budgets and rate limits enforced by the existing gateway pipeline.
4. Wire-level seat state, tokens, cost and latency, with provenance.
5. A conformance runner and a generated public compatibility matrix.
6. Reference manifests: OpenCode first (works today), Claude Code and Codex after FS-001.

**Non-goals:** a background supervisor (FS-008), messaging between seats, TUI, sandboxes, remote hosts, editing the user's global harness configs, wire-level tool-call filtering (D-04).

## Design
**Components** (new package, proposed name `sabiroute/harness/`):
- *Loader and validator:* parses manifests, enforces the spec, builds a registry from built-in and user directories; every manifest carries its sha256.
- *Renderer:* restricted templating (allowed variables only); writes files atomically into `<seat-home>/` with the declared mode; refuses symlinks and path escapes; journals each write (path, before hash, after hash).
- *Seat service:* creates the seat row, issues the seat key (hashed at rest, TTL), binds the virtual model, budget and limits, records the permission profile and any escalation reason.
- *Capability gate:* compares `requires` with capability evidence for the virtual model (A-1). Unknown evidence blocks the launch with an explainable message; `--allow-unverified` overrides and is recorded.
- *Telemetry:* adds `seat_id` (derived from the key, never client-supplied) to request records and builds per-seat views.
- *Conformance runner:* stub upstream plus real harness binary, as defined in the manifest spec.

**Seat state inference (proposed defaults, owner can tune).**
| State | Rule |
|---|---|
| `working` | A request is in flight, or one completed within the last 30 seconds |
| `idle` | No model traffic for more than 30 seconds (without a supervisor this means "no model traffic", not "the harness is waiting") |
| `blocked` | The last 3 requests ended in budget, rate-limit or authentication refusals |
| `degraded` | Error rate above a threshold over a 5-minute window |
| `unknown` | The seat has made no request yet, or telemetry is missing |
The report always shows `last_seen_at` and the evidence behind the state. It never claims "thinking" or "waiting for the user".

**Cost ledger.** Each request record joins `seat_id`, virtual model, resolved deployment, token counts and a cost value tagged `estimate`, `provider_reported` or `unknown` (A-2). Per-seat totals and a CSV export. Unknown is never summed as zero.

**CLI.** `sabiroute harness list | show <id> | validate <path> | verify <id>` and `sabiroute seat connect | ls | show | revoke | undo`. `connect` defaults to a dry run (`--print`): it shows files to be written and environment variable names with values redacted. `--exec` runs the harness in the foreground in the current terminal; when it exits, the seat key is revoked (and the TTL covers hard kills).

**Admin API (admin key only).** `GET /admin/harnesses`, `GET /admin/seats`, `GET /admin/seats/{id}` (state, ledger, events). Seat keys cannot call these.

## Data model, API and configuration
Tables: `harness_manifest`, `seat`, `seat_key`, `seat_event`, `seat_change_journal` (names from ADR-002). Additive, reversible migrations. Request records gain a nullable `seat_id`.
Configuration (proposed defaults): `harness_plane.enabled: false`, `harness_plane.seat_key_ttl_seconds: 43200`, `harness_plane.max_seats_per_project: 8`, `harness_plane.registry_paths: []`.

## Security and privacy
As in ADR-002: seat keys by environment only, never argv or files; no provider keys in seat environments; isolation and journal; redacted logs; least-privilege default; no memory-accept scope for seats. Telemetry and ledger carry ids and counts, never prompts.

## Milestones
| ID | Milestone | Ideal days (est.) | Done when |
|---|---|---|---|
| H0 | Spec, validator, loader, JSON Schema export | 2-3 | Reference validator tests pass in SabiRoute's test suite; built-in and user registries load; invalid manifests refused with clear errors |
| H1 | Renderer, seat home isolation, change journal, undo | 4-5 | Files written only inside the seat home with the right mode; before/after hash of the user's global configs unchanged; `seat undo` restores |
| H4 | Conformance runner and OpenCode manifest tested | 2-4 | A pinned real OpenCode completes one prompt through a stub upstream using the seat key |
| H2 | Seat service: keys, virtual-model binding, budgets, limits, capability gate | 4-6 | Key lifecycle, scope and budget enforcement tests pass; unknown capability blocks launch with a reason |
| H3 | Wire telemetry and per-seat ledger | 4-6 | State inference scored against scripted scenarios; ledger reconciles with upstream-reported usage on synthetic runs |
| H5 | CLI, docs, generated compatibility matrix | 2-3 | `seat connect` works end to end for OpenCode; matrix generated from manifests |
| H6 | Claude Code and Codex manifests tested | 3-5 | Both pass conformance against pinned versions (after FS-001 M2 and M3) |

## Acceptance tests
- **Manifest:** all validator rules; unknown fields refused; shell wrappers refused; secrets in files and argv refused.
- **Renderer:** confinement, symlink refusal, modes, atomic write, journal, undo; no global config touched.
- **Seat:** key issued hashed, expires, revoked on stop; key cannot reach admin or other seats; seat id never taken from client input; seat cap enforced.
- **Gate:** unknown capability blocks; override recorded; protocol mismatch (harness needs a route that is disabled) blocks with a clear reason.
- **Telemetry and ledger:** each state rule; `unknown` before first request; no prompt text stored; unknown costs stay unknown.
- **Regression:** with `harness_plane.enabled: false`, existing routes and tests behave exactly as before.
- **Conformance:** real harness at pinned version, stub upstream.

## Benchmarks (published with fixtures)
Compatibility matrix by harness and version; state-inference accuracy and unknown rate on scripted scenarios; cost reconciliation on synthetic runs; time to first prompt through `seat connect` versus manual configuration on a clean machine (N runs per harness); added request latency from seat attribution.

## Failure modes and rollback
Flag off disables everything. Migrations are additive. If a rendered config misbehaves, `seat undo` restores the journaled state and revokes the key. A failing manifest is quarantined by its sha256 without affecting others.

## Open questions (owner, safe default)
| ID | Question | Safe default |
|---|---|---|
| Q1 | Idle window and blocked threshold | 30 seconds, 3 refusals |
| Q2 | Does `--exec` stay foreground-only until FS-008 | Yes |
| Q3 | Allow user-authored manifests outside the registry | Yes, validated, marked `local` and untested |
| Q4 | Second reference harness after OpenCode, Claude Code and Codex | Choose from R-0 evidence |

## Approval
Approved by: ______ Date: ______ Conditions: ______
