# TBR-10: Memory storage and injection (slice 2) — **Accepted**

- **Status:** **Accepted (2026-12-06, owner — signature page `TBR-10-SIGNATURE.md`).**
- **Depends on:** Accepted ADR-001 and the built trust primitives; TBR-06 for storage only if the owner chooses persistent memory.
- **Signer:** owner. See the dedicated `docs/planning/TBR-10-SIGNATURE.md`; the
  slice-2 package page left every TBR-10 box unchecked on 2026-12-06.

## Problem

ADR-001's trust primitives are proven, but no block can be stored, read or
injected today. Building that activation without a scope and redaction
decision would put model-originated text into the prompt under an implicit
trust level — the exact poisoning path the ADR exists to prevent.

## Design

1. `src/sabiroute/memory/store.py`: in-memory, tenant-keyed block store;
   writes call `can_add`, reads call `can_read`, search calls `can_search`.
2. `src/sabiroute/memory/injection.py`: injects only `encode_block` output,
   after `redact_canaries`, into the final system block; never into tools.
3. Requester blocks may use `user`, `project` or `assign`; model blocks only
   `assign`, as ADR-001 §4.1 requires.
4. Capabilities default off; no scope becomes active without explicit config.
5. Three read-only admin routes list counts/status; no block text is returned
   by an admin route.
6. Storage stays in memory in this slice. Persistence needs TBR-06 plus a
   fresh acceptance.

## Non-goals

No durable memory, no embedding search, no prompt-injection classifier, no
canary generation, no conversation storage, no change when memory is off.

## Owner decisions (all approved 2026-12-06)

- [x] **D-10-A:** default capabilities remain empty (all memory off). Recommended: **yes**.
- [x] **D-10-B:** first active scope = `assign` only. Recommended: **yes**.
- [x] **D-10-C:** memory persists in this slice = **no**. Recommended: **no**.
- [x] **D-10-D:** admin routes return counts only, never text. Recommended: **yes**.

## Acceptance tests

- With capabilities empty, gateway output is byte-identical.
- Model writes to `user`/`project` denied; `assign` allowed exactly once.
- Injected block round-trips; forged delimiters stay escaped.
- Canary value absent from logs and responses; admin routes return no text.
- Full suite, ruff and mypy clean; live provider prompt hit remains UNVERIFIED.

## Approval

Accepted 2026-12-06. Owner signed in `docs/planning/TBR-10-SIGNATURE.md`.
