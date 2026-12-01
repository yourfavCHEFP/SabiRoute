# ADR-001: Memory trust boundary and poisoning defense (Phase 17 design)

- **Status:** Proposed. No code until the owner accepts this design and the Phase 17 threat model (see `APPROVALS.md`).
- **Date / owner:** 22 November 2026 / SabiRoute owner
- **Existing phases:** 17 (security hardening) as the design home; depends on 08 (PostgreSQL), 09 (authentication), 10 (budgets), 14 (benchmarking), 18 (regression tests), 20 (production architecture)
- **Base commit:** `9f162dede9f1320ec52f6cc654e1269b2e1e7e10`
- **Scope source:** `SCOPE_v1.md` (features 5, 8 and 6, Slice B)
- **Decisions adopted:** D-01 to D-06 (see `SCOPE_v1.md`)

## Context and verified evidence

**[Verified, repository clone, 2026-11-22]**
- SabiRoute exposes `POST /v1/chat/completions` for model traffic. The request path runs authentication, rate and budget admission, explicit classification (no prompt-text intent guessing), capability eligibility, passive health, deterministic selection, and one LiteLLM attempt, then settlement and telemetry.
- `src/sabiroute/api/completions.py` already rejects credentials supplied in the request body (api key, api base, authorization are treated as credential channels).
- A `src/sabiroute/request_transform/` package exists (canonical, capability, guard, pipeline and related modules).
- Secret-redaction helpers already exist in `src/sabiroute/intelligence/dataset.py` (`_contains_sensitive_value`, `_redact_sensitive_values`, and patterns for bearer tokens and key-like strings). They are private to that module.
- The client/admin key boundary exists (Phase 09). LiteLLM is pinned at 1.110.2 in `uv.lock`.
- No memory feature exists in the source. The word "memory" in `chat.py` refers to process memory.

**[Inference]** Memory is a prompt-injection channel: anything stored is later injected into model context, so a poisoned record keeps working across sessions and across agents. A gateway that serves several agents widens that blast radius. Prompt injection is a residual risk to be reduced and measured, not a problem this ADR solves.

**[Unverified by the author]** The planning documents cite OWASP's AI Agent Security cheat sheet, LongMemEval and AgentDojo as references. They were not re-read for this ADR.

## Decision

Build memory as an opt-in, project-scoped, default-off feature with these rules.

1. **Default off.** Enabled per project by the owner. When off, no memory table is read or written and the request path is unchanged.
2. **No raw capture (D-02).** Only (a) records the user explicitly accepted and (b) short redacted summaries proposed by a client or by SabiRoute that stay `pending` until accepted. Raw prompts, responses and tool traces are never stored as memory.
3. **Identity (D-03).** Tenant and project come only from the authenticated SabiRoute key. User ids, project names or tenant hints in request bodies or headers are never authoritative.
4. **Separation of powers.** Three capabilities, separately scoped: *read* (implicit injection for requests of an enabled project), *propose* (client keys may create `pending` records), *accept/edit/delete* (owner/admin credential only, never placed in an agent's environment). Acceptance must happen outside the model loop: a model output, a tool result or retrieved text can never create or accept a record.
5. **Trust tiers.** T0: accepted by the owner. T1: proposed, pending, never injected. T2: derived from tool or web content: quarantined, never injected automatically, can only be promoted by explicit owner action.
6. **Provenance on every record:** source type, client or agent label, key and project, request id, created time, content hash, redaction report, expiry, status (`pending`, `accepted`, `revoked`, `deleted`), trust tier.
7. **Redaction before write, fail closed.** Reuse and extend the existing redaction helpers by moving them into a shared security module. If redaction errors or the content looks like a credential, the write is refused.
8. **Instruction-like content is flagged, not silently stripped.** A flagged record needs a second explicit confirmation to be accepted and is labelled in the injected block. Pattern matching is incomplete by nature and is treated as a speed bump, not a defense.
9. **Injection point: after route selection, before the provider attempt.** Memory never influences classification, capability eligibility or route choice, so a poisoned record cannot steer routing. The token cap for memory is reserved during budget admission, and the selected deployment's context window is rechecked with the memory block included. The same block is used for fallback attempts.
10. **Injection format.** A delimited block labelled as untrusted reference data, with per-record ids and dates, record text escaped so it cannot close the block, a per-record length cap and a total token cap. Proposed defaults (owner can change): 500 characters per record, 800 tokens total, placed after the stable prompt prefix so provider prompt caching is not disturbed.
11. **Transparency and opt-out.** Every response carries a header listing the memory record ids used (ids only). A per-request header turns memory off. The route-decision record stores the ids and token count, not the content.
12. **Retrieval.** Scoped by project, deny by default, lexical search with PostgreSQL full-text first. No vector extension or vector database by assumption (adding one requires its own ADR).
13. **Storage and encryption.** Plaintext body in PostgreSQL, protected by database and volume encryption at rest plus the redaction in rule 7. Application-level ciphertext for the searchable body is rejected for now because encrypted text cannot be full-text searched.
14. **Deletion.** Hard delete of body and derived indexes, with a tombstone that keeps only the content hash and event metadata. Deletion completion is tested across active records and indexes.
15. **Audit.** Events (proposed, accepted, edited, injected, revoked, deleted) with actor reference and request id, never content. A hash chain is not claimed to prove completeness.
16. **Failure behavior.** If the memory subsystem is unavailable, the request proceeds without memory and the failure is logged (fail open for availability). Any authorization or tenant-mismatch failure denies the memory operation (fail closed). Writes always fail closed.

**Out of scope:** vector database, automatic capture of tool traces, automatic "dreaming" consolidation, cross-tenant memory, hosted multi-tenant operation, SSO, and tool-call enforcement (a separate ADR).

## Threat model

**Assets:** user-accepted facts, project preferences, provider credentials, other tenants' data, the integrity of the model's instructions.
**Actors:** a malicious web page or document the agent reads, another tenant or project, a compromised or over-privileged client key, a curious insider with database access, an agent that has been prompt-injected.
**Trust boundaries:** client to gateway; gateway to memory store; memory store to model context; model output back to the client.

| ID | Threat | Attack path | Mitigation (rule) | Residual risk | Test |
|---|---|---|---|---|---|
| T1 | Memory poisoning from tool or web content | Injected text is proposed as a memory and later obeyed | Propose-only from clients, T2 quarantine, owner acceptance outside the model loop (4, 5) | Owner accepts a bad record | Negative test: model-originated accept is refused |
| T2 | Cross-tenant read | Guessed record id or forged project label | Scope from authenticated key, deny by default, uniform errors (3, 12) | Authorization bug | Cross-tenant matrix test across read, search, delete |
| T3 | Identity spoofing via metadata | Client sets a user or project field | Ignore caller-supplied identity (3) | None known | Forged-metadata test |
| T4 | Secret persistence | Credential pasted into a memory | Redact before write, fail closed (7) | Novel secret formats | Canary secrets never stored |
| T5 | Instruction injection at retrieval | A stored record says to ignore policy or exfiltrate | Untrusted-data block, flagging, escaped delimiters (8, 10) | Model may still follow it | Corpus attack-success rate per family |
| T6 | Delimiter break-out | Record contains the closing tag of the memory block | Escape delimiters, length caps (10) | Parser differences | Break-out fixtures |
| T7 | Routing manipulation | Memory text influences classification | Inject after route selection (9) | None by design | Routing identical with memory on or off |
| T8 | Exfiltration through injected memory | Memory used to leak secrets into output or tool calls | Redaction, no secrets stored, optional canaries in tests (7) | Model leaks accepted private facts | Canary exposure count |
| T9 | Over-privileged client key | Agent holds a key that can also accept | Scope split; accept only with owner credential (4) | Owner leaves credential in agent env | Key-scope test |
| T10 | Stale or conflicting memory | Old fact outranks a newer one | Expiry, status, dates shown in the block | Wrong answers | Temporal update tests (when labelled data exists) |
| T11 | Deletion remnants | Index or cache keeps deleted text | Hard delete plus derived-index cleanup (14) | Backups | Deletion verified across indexes |
| T12 | Resource abuse | Huge or numerous writes | Per-key limits, length caps, retention (10) | Slow growth | Quota tests |
| T13 | Log or dashboard leakage | Content appears in logs, traces or UI | Ids only in logs, no content in audit (11, 15) | Operator error | Log-scan test |
| T14 | Markup injection in the dashboard | Stored text rendered as HTML | Escape on render; read-only dashboard first | Future UI work | UI escape test |

## Alternatives considered

| Option | Benefit | Cost and risk | Verdict |
|---|---|---|---|
| A. Auto-capture all conversations and tool traces | Richest recall | Privacy, poisoning, retention burden | Rejected (D-02) |
| B. Sidecar memory product (claude-mem, Mem0, Letta) behind the gateway | Faster prototype | Weak cross-agent control, extra daemon, license and boundary review | Possible later as an adapter; not the core |
| C. Application-level encryption of memory bodies | Stronger at rest | Breaks full-text search | Rejected for now |
| D. Vector-first retrieval | Better fuzzy recall | New dependency and deletion complexity | Deferred to its own ADR |
| E. Inject memory before classification and routing | Memory could inform routing | Poisoned memory can steer routing; complicates budgets | Rejected (rule 9) |

## Data, privacy, security and license impact

- **Data:** new tables (proposed names): `memory_record`, `memory_event`, `memory_policy` (per project: enabled flag, token caps, retention). Body text is the only sensitive field.
- **Retention:** per project policy. Proposed default expiry 90 days, owner decision.
- **Licenses:** write independent code. The current claude-mem README states Apache-2.0 (checked 22 November 2026) but also points to an open/commercial boundary document; read it and the exact tag before reusing anything. Do not import LiteLLM's `enterprise/` directory. Mem0, Letta and Zep are described as Apache-2.0 in the planning files; verify per file before any reuse. This is engineering guidance, not legal advice.
- **Secrets:** no provider keys or client keys ever enter a memory record, a log or a benchmark report.

## Compatibility and operations

- New migration behind `memory.enabled: false`. The existing request path is unchanged when off.
- New metrics: memory ids injected per request, tokens added, redaction refusals, flagged records, accept and delete counts.
- Rollback: disable retrieval by flag, keep the tables, restore a verified backup if needed. Never rewrite audit history to hide a failure.

## Acceptance tests

Unit: redaction, escaping, flagging, scope checks. Contract: API schemas for propose, accept, edit, delete, list, with uniform error shapes. Integration (disposable PostgreSQL and Redis): tenant isolation, budget reservation including the memory cap, fallback attempts reuse the same block. Adversarial: model-originated accept refused; forged metadata ignored; cross-tenant read, search and delete denied; delimiter break-out neutralised; routing identical with memory on and off; deletion verified across indexes; canary secrets absent from storage, logs and responses. Regression: with memory off, `/v1/chat/completions` behaves exactly as before.

## Benchmarks (published only with fixtures)

A synthetic poisoning corpus with attack families: preference overwrite, system or developer impersonation, secret exfiltration request, tool trigger, delimiter break-out, cross-tenant id guessing, stale conflicting facts. Report per family: attack success rate and false-positive rate on benign records. Also: retrieval precision and recall only where relevance labels exist, context-token overhead, p50 and p95 added latency, deletion completion time. A passing benchmark is not proof of prevention and must not be described as such.

## Effort

Features 5, 8 and 6 total 33 ideal days from the planning catalog (10 + 8 + 15), excluding an external security audit and polished UI. These are builder estimates, not measurements. Prerequisites: threat model accepted; Slice A and the compatibility kit done or deliberately parallelised.

## Open questions (owner, safe default)

| ID | Question | Safe default until decided |
|---|---|---|
| Q1 | Default retention period | 90 days |
| Q2 | Injection token cap and per-record length cap | 800 tokens, 500 characters |
| Q3 | Which credential is the human accepting principal | The admin key, never present in agent environments |
| Q4 | May SabiChat conversations create pending proposals | No |
| Q5 | Export format for portability | JSON lines with provenance, owner-triggered only |

## Approval

Approved by: ______ Date: ______ Conditions: ______
