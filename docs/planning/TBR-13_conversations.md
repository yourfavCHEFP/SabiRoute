# TBR-13: Conversations (slice 1) — **Proposed**

- **Status:** **Proposed.** Needs the owner's signature in
  `docs/planning/TBR-12-TBR-13-SIGNATURE.md` before any code (CLAUDE.md §12).
- **Depends on:** Accepted SCOPE_v1 (Tier B §3 row 9, declined 2026-12-05);
  TBR-06 persistence adapter (built) for storage.
- **Amends:** **D-02** for this slice only. D-02 says "no raw prompt or
  tool-trace capture". Conversations store message text by definition, so this
  spec cannot be built without the owner amending D-02. That amendment is
  D-13-A below and is the reason this spec exists.

## Problem

Tier B row 9 was declined on 2026-12-05 because it "requires durable message
storage — a privacy decision before an engineering one". This spec puts that
privacy decision in front of the owner as a set of explicit choices, and
defines the smallest slice that is useful without becoming a prompt archive.

## Design

1. `src/sabiroute/conversations/store.py`: tenant-keyed conversation store over
   the TBR-06 Postgres adapter. Each conversation has an id, a tenant, a
   project, a title, a created/updated time and an ordered list of turns.
2. **Opt-in per request.** A request is stored only when the caller sends
   `x-sabiroute-conversation: <id>` **and** the config has
   `conversations.enabled: true`. With either absent, nothing is stored and
   gateway output is byte-identical.
3. **Redaction before storage.** Every stored turn passes the existing
   `redact_canaries` and a secret-pattern scrubber. A turn that still matches a
   secret pattern after redaction is stored as `[redacted]` with a flag, never
   as raw text.
4. **Bounded.** `max_turns_per_conversation: 50`, `max_bytes_per_turn: 8192`,
   `retention_days: 30`. Exceeding a bound truncates oldest-first and records
   the truncation.
5. **Read-only admin surface.** `GET /admin/conversations` returns id, tenant,
   turn count, byte size, created/updated — never message text.
   `GET /admin/conversations/{id}` returns metadata only in this slice.
6. **Delete is real.** `DELETE /admin/conversations/{id}` removes the row and
   its turns in one transaction and returns 204. Deletion is verified by a
   follow-up read returning 404.
7. **No replay.** A stored conversation is never re-sent upstream automatically.
   The caller resends what it wants; the store is a record, not a memory.

## Non-goals

No automatic replay or context injection, no cross-client sharing, no
embedding search, no conversation UI in the console, no storage of tool traces,
no storage without the explicit header, no change when disabled.

## Owner decisions (recommended defaults; NOT accepted until the owner says "APPROVED")

- [ ] **D-13-A:** **amend D-02** for this slice: message text may be stored
  when the caller opts in per request, after redaction, bounded and with
  retention. Recommended: **yes** — without this the spec cannot be built.
- [ ] **D-13-B:** storage is **off by default**; both the config flag and the
  per-request header are required. Recommended: **yes**.
- [ ] **D-13-C:** every stored turn is redacted; a turn that still matches a
  secret pattern is stored as `[redacted]`. Recommended: **yes**.
- [ ] **D-13-D:** bounds are 50 turns, 8 KiB per turn, 30-day retention.
  Recommended: **yes**.
- [ ] **D-13-E:** admin routes return metadata only, never message text.
  Recommended: **yes**.
- [ ] **D-13-F:** delete is a hard delete in one transaction, verified by a
  follow-up 404. Recommended: **yes**.

## Acceptance tests

- With `conversations.enabled: false`, gateway output is byte-identical and
  nothing is written.
- With the flag on but no header, nothing is written.
- A canary and a secret-pattern value are absent from the stored row.
- Turn and byte bounds truncate oldest-first and record the truncation.
- Retention removes rows older than 30 days.
- Admin routes return no message text.
- Delete returns 204 and a follow-up read returns 404.
- Full suite, ruff and mypy clean; live provider prompt hit remains UNVERIFIED.

## Approval

Proposed 2026-12-07. Not buildable until signed in
`docs/planning/TBR-12-TBR-13-SIGNATURE.md`.
