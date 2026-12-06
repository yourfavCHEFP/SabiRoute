# Signature page — TBR-10 memory storage and injection (slice 2)

- **Status:** **Proposed. Not signed. No code may start until the owner checks
  the boxes below.**
- **Spec:** `docs/planning/TBR-10_memory_storage_slice2.md`
- **Depends on:** Accepted ADR-001 and the built trust primitives. This page is
  separate from the slice-2 package page (`TBR-SLICE2-SIGNATURE.md`), where every
  TBR-10 box was left unchecked on 2026-12-06.

I accept the TBR-10 spec under `CLAUDE.md` §12 and authorise implementation
only if I check every box below. An unchecked box means TBR-10 stays Proposed
and no memory storage, injection or admin route may be built.

## Owner decisions (unchecked = not accepted)

- [ ] **Accept spec** `docs/planning/TBR-10_memory_storage_slice2.md`
- [ ] **D-10-A:** all capabilities default off; no scope becomes active without
  explicit config. Recommended: **yes**.
- [ ] **D-10-B:** first active scope = `assign` only; model blocks may never use
  `user` or `project` (ADR-001 §4.1). Recommended: **yes**.
- [ ] **D-10-C:** memory stays in-memory in this slice; no persistence, no
  TBR-06 coupling. Persistence needs a fresh acceptance. Recommended: **no**.
- [ ] **D-10-D:** the three admin routes return counts/status only, never block
  text. Recommended: **yes**.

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

Owner: ____________________  Date: ____________________

---

*Agent transcription note 2026-12-06:* page drafted unsigned at the owner's
instruction ("yes, draft it !"). The acceptance is the owner's alone: the
boxes and signature above stay empty until the owner fills them. Until then,
`APPROVALS.md` keeps TBR-10 as **Proposed, NOT Accepted**.