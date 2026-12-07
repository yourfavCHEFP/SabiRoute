# FS-006: Memory lifecycle controls and opt-in cross-client memory

- **Status:** Accepted 2026-12-07 (see APPROVALS.md, FS-006 block). Phases 34 and 35 authorised.
- **Date / owner:** 5 December 2026 / SabiRoute owner
- **Phases:** 34 (memory lifecycle controls) and 35 (opt-in cross-client memory MVP) in docs/planning/PHASE_MAP.md (map Proposed and unsigned). Phase 33 (memory trust boundary) is governed by ADR-001 and consumes this spec's lifecycle section. Existing phases touched: 08 (PostgreSQL), 17 (security), 18 (tests), 20 (production architecture).
- **Base commit:** 28348bd. No memory code exists at this commit; every design statement below is prospective.
- **Scope source:** SCOPE_v1.md features 5 (trust boundary, 10 days), 6 (cross-client memory MVP, 15 days, "the wedge is provenance and trust"), 8 (lifecycle controls, 8 days). PHASE_MAP.md: 33 = 10, 34 = 8, 35 = 15.
- **Dependencies:** ADR-001 accepted (2026-12-02) and phase 33's trust boundary before 34; 34 before 35; phase 26 for the protocol surface memory attaches to.

## User and task

A developer using more than one coding client wants a small set of facts they explicitly approved to follow them between Claude Code, Codex and SabiChat, with the ability to see, edit, export and delete every stored fact.

## Problem and verified evidence

| Claim | Evidence | Tag |
|---|---|---|
| No memory implementation exists | No memory module under src/sabiroute; no memory table in security/store.py | [Verified at HEAD 28348bd] |
| ADR-001 fixes the trust posture | memory default-off, per-project opt-in, explicit acceptance only, no raw prompt capture (ADR-001) | [Verified] |
| Lifecycle defaults are decided | 90-day retention, 800 tokens injected, 500 characters per fact, admin key as accepting principal, JSON lines export (APPROVALS.md ADR-001 block) | [Verified] |
| Identity is key + project only | ApiKeyIdentity carries key_id, project_id, lineage_id (security/keys.py:34-39); there is no user identity | [Verified] |
| Usage already anchors per-key accounting | RequestUsageEvent keys every request by key_id and project_id (keys.py:105-125) | [Verified] |

## Goals and non-goals

**Goals**

1. Durable facts with provenance: who proposed, who accepted, source client, timestamp, content hash.
2. Lifecycle: list, edit, delete one, delete all for a project, retention expiry, export.
3. Opt-in cross-client retrieval: a fact accepted in one client is available to another client on the same project, and to nothing else.
4. A hard injection budget: at most 800 tokens of accepted facts per request, deterministic ordering.

**Non-goals**

- No automatic capture of prompts, tool traces or chat history.
- No vector database or semantic retrieval in this spec.
- No tool-call enforcement (ADR-002 scope).
- No user-level identity or multi-user sharing inside a project.
- No memory injection into SabiChat unless separately accepted (ADR-001 default: no).

## Design

- Table memory_facts (project_id, fact_id, content, content_hash, status accepted|deleted, source_client, proposed_by, accepted_by, accepted_at, expires_at, supersedes). Unique (project_id, content_hash) among non-deleted rows.
- Table memory_settings (project_id, enabled bool default false, retention_days default 90, max_injected_tokens default 800).
- Acceptance requires an admin key for that project (ADR-001 default). A client key can propose; it cannot accept.
- Retrieval assembles facts for a project, drops expired rows, orders by accepted_at ascending, truncates at the token budget, and records which fact ids were injected on the request usage row (new nullable JSON column memory_injected).
- Deletion is a status flip plus content purge on the next retention sweep; export is JSON lines of accepted facts with provenance.

## API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | /admin/memory/facts | admin | list facts incl. provenance and expiry |
| PUT | /admin/memory/facts/{id} | admin | edit content (writes a new hash, keeps history) |
| DELETE | /admin/memory/facts/{id} | admin | soft delete |
| DELETE | /admin/memory/projects/{id} | admin | delete all facts for a project |
| GET | /admin/memory/export | admin | JSON lines export |
| PUT | /admin/memory/settings | admin | enable/disable, retention, token cap |
| POST | /v1/memory/proposals | client | propose a fact; never auto-accepted |

Every mutation is project-scoped from the authenticated identity, never from client-supplied project ids.

## Security, privacy, licenses

- Memory is off by default. An absent settings row means disabled.
- Content is bounded at 500 characters per fact; no raw prompt fields exist.
- Facts are plain text rows in the existing PostgreSQL store; no external service.
- Attack surface: poisoning via proposals is the primary risk. Mitigations: proposal never becomes visible without admin acceptance, provenance is always shown, acceptance is logged with the principal's key id.
- The benchmark measures attack success rate against a fixed adversarial proposal set; it does not prove prevention. [Inference]

## Acceptance tests

| Layer | Test |
|---|---|
| Unit | Opt-in default off; disabled project injects zero tokens |
| Unit | Ordering and truncation at exactly 800 tokens; 501-character fact rejected |
| Unit | Edit creates a new hash and preserves the prior row for audit |
| Contract | Migration additive on empty and populated DB; no existing table altered |
| Integration | Propose in client A, accept as admin, retrieve in client B on the same project; cross-project retrieval returns nothing |
| Integration | Delete one, delete all, export round-trip (JSON lines parse back to the same fact set) |
| Security | Client key cannot accept or list; project id taken from identity only; expired fact never injected |
| Regression | Full suite green; no memory columns required for non-memory requests |

## Benchmarks

- Synthetic adversarial proposal set (poisoning attempts) scored on acceptance-block rate; published as attack success rate, not as a security guarantee.
- Injection latency overhead p50/p95 with 0, 100 and 800 tokens of facts.
- Cross-client retrieval correctness on a fixed fixture of 50 facts across 3 clients.

## Failure modes and rollback

| Failure | Behaviour | Rollback |
|---|---|---|
| Memory store unreachable | Request proceeds with zero facts; no error surfaced to the model | disable setting |
| Poisoned fact accepted | Visible via provenance list; delete and re-edit | delete fact |
| Retention sweep fails | Expired facts still filtered at read time | manual purge script |
| Budget overflow | Truncate by deterministic order; never exceed cap | lower cap |

## Estimate

Phase 34: 8 days (schema 1, lifecycle API 3, retention 1, export 1, tests 2). Phase 35: 15 days (retrieval assembly 4, client isolation 3, provenance UI contract 2, benchmark 3, tests 3). Confidence low-medium: no memory code exists, so all figures are greenfield.

## Open questions (owner, safe default)

| # | Question | Safe default |
|---:|---|---|
| Q1 | May a client key propose facts, or must proposals also come from admin? | Client proposes, admin accepts |
| Q2 | Is SabiChat in or out for the MVP? | Out |
| Q3 | Does editing a fact require re-acceptance? | Yes, edit resets status to proposed |

## Approval

Proposed by: agent (lead, 2026-12-05). Accepted by: SabiRoute owner Date: 2026-12-07 (recorded in APPROVALS.md).
