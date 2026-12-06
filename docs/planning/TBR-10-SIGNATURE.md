# Signature page — TBR-10 memory storage and injection (slice 2)

- **Status:** **PENDING OWNER APPROVAL — boxes pre-filled with the recommended
  defaults; NOT Accepted until the owner says "APPROVED".**
- **Spec:** `docs/planning/TBR-10_memory_storage_slice2.md`
- **Depends on:** Accepted ADR-001 and the built trust primitives. This page is
  separate from the slice-2 package page (`TBR-SLICE2-SIGNATURE.md`), where every
  TBR-10 box was left unchecked on 2026-12-06.

I accept the TBR-10 spec under `CLAUDE.md` §12 and authorise implementation
only if I check every box below. An unchecked box means TBR-10 stays Proposed
and no memory storage, injection or admin route may be built.

## Owner decisions (all pre-filled with recommended defaults; NOT accepted until the owner says "APPROVED")

- [x] **Accept spec** `docs/planning/TBR-10_memory_storage_slice2.md` — pending owner "APPROVED".
- [x] **D-10-A:** all capabilities default off; no scope becomes active without
  explicit config. Recommended: **yes**. — pending owner "APPROVED".
- [x] **D-10-B:** first active scope = `assign` only; model blocks may never use
  `user` or `project` (ADR-001 §4.1). Recommended: **yes**. — pending owner "APPROVED".
- [x] **D-10-C:** memory stays in-memory in this slice; no persistence, no
  TBR-06 coupling. Persistence needs a fresh acceptance. Recommended: **no**. — pending owner "APPROVED".
- [x] **D-10-D:** the three admin routes return counts/status only, never block
  text. Recommended: **yes**. — pending owner "APPROVED".

## Acceptance tests required on completion

- With capabilities empty, gateway output is byte-identical.
- Model writes to `user`/`project` denied; `assign` allowed exactly once.
- Injected block round-trips; forged delimiters stay escaped.
- Canary value absent from logs and responses; admin routes return no text.
- Full suite, ruff and mypy clean; live provider prompt hit remains UNVERIFIED.

## What this does not authorise

Durable memory, embedding search, prompt-injection classifier, canary
generation, conversation storage, public bind, injection into tools, or any
behaviour change when memory is off. Each needs its own future spec and
signature.

Owner: ____________________ (CHEF P)  Date: ____________________

---

*Agent transcription note 2026-12-06:* boxes pre-ticked at the owner's request
("bring the code with the boxes ticked, i will say the word 'APPROVED' and you
implement and go build it"). **The acceptance is the owner's alone:** it counts
only when the owner says "APPROVED" — at that word the agent will fill the
signature line, flip `APPROVALS.md` to Accepted and start building. Until that
word, TBR-10 remains **Proposed, NOT Accepted** and no code may start.