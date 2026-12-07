# Signature page — TBR-12 response caching and TBR-13 conversations (2026-12-07)

- **Status:** **Proposed — unsigned.** Nothing may be built until the owner
  checks every box and signs below (CLAUDE.md §12).
- **Specs:** `docs/planning/TBR-12_response_caching.md`,
  `docs/planning/TBR-13_conversations.md`
- **Reopens:** Tier B §3 rows 8 (caching) and 9 (conversations), declined
  2026-12-05, for these first slices only.

I accept the TBR-12 and TBR-13 specs under `CLAUDE.md` §12 and authorise
implementation only if I check every box below. An unchecked box means that
spec stays Proposed and no code for it may be written.

## TBR-12 — response caching

- [ ] **Accept spec** `docs/planning/TBR-12_response_caching.md`.
- [ ] **D-12-A:** off by default. Recommended: **yes**.
- [ ] **D-12-B:** cache key includes tenant and project; no cross-tenant hit. Recommended: **yes**.
- [ ] **D-12-C:** only non-streaming, tool-free, `temperature == 0`, known-price requests are cacheable. Recommended: **yes**.
- [ ] **D-12-D:** in-memory only; no persistence. Recommended: **yes**.
- [ ] **D-12-E:** admin route returns counts only. Recommended: **yes**.

## TBR-13 — conversations

- [ ] **Accept spec** `docs/planning/TBR-13_conversations.md`.
- [ ] **D-13-A:** **amend D-02** for this slice — message text may be stored on per-request opt-in, after redaction, bounded, with retention. Recommended: **yes**.
- [ ] **D-13-B:** off by default; config flag and per-request header both required. Recommended: **yes**.
- [ ] **D-13-C:** every stored turn redacted; residual secret stored as `[redacted]`. Recommended: **yes**.
- [ ] **D-13-D:** 50 turns, 8 KiB per turn, 30-day retention. Recommended: **yes**.
- [ ] **D-13-E:** admin routes return metadata only. Recommended: **yes**.
- [ ] **D-13-F:** hard delete in one transaction, verified by a follow-up 404. Recommended: **yes**.

## Acceptance tests required on completion

- With either feature disabled, gateway output is byte-identical.
- No cross-tenant cache hit; no conversation row without the explicit header.
- Canary and secret-pattern values absent from stored rows and admin responses.
- Full suite, ruff and mypy clean; live provider prompt hit remains UNVERIFIED.

## What this does not authorise

Media caching, semantic caching, cross-tenant sharing, conversation replay or
context injection, a conversation UI, tool-trace storage, or any behaviour
change when either feature is off. Each needs its own future spec and signature.

Owner: ____________________ Date: __________

---

*Agent note 2026-12-07:* drafted at the owner's request ("yes, do that !") after
the owner asked what would be needed to build the two declined Tier B rows.
Every box is unchecked; the owner's signature is the acceptance.
