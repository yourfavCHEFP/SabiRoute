# TBR-12: Response caching (slice 1) — **Proposed**

- **Status:** **Proposed.** Needs the owner's signature in
  `docs/planning/TBR-12-TBR-13-SIGNATURE.md` before any code (CLAUDE.md §12).
- **Depends on:** Accepted SCOPE_v1 (Tier B §3 row 8, declined 2026-12-05);
  FS-001 M5a prompt-cache passthrough (built, PR #59) — that is a different
  feature and is not touched here.
- **Reopens:** Tier B row 8 for this slice only. Media caching stays declined.

## Problem

Tier B row 8 was declined on 2026-12-05 because response caching carries a
correctness cost. The cost is real: a cached completion served to the wrong
tenant, or served after the upstream model changed, is a wrong answer that
looks like a right one. This spec exists to make the decision explicit rather
than to argue the cost away.

## Design

1. `src/sabiroute/cache/response_cache.py`: an in-memory, bounded LRU keyed by
   a hash of `(tenant, project, deployment, model, normalised request body)`.
   The tenant and project are part of the key, never part of the value.
2. **Off by default.** `ResponseCachePolicy` in config with `enabled: false`,
   `max_entries: 256`, `ttl_seconds: 300`. With `enabled: false` the gateway
   output is byte-identical to today.
3. **Only cacheable requests are cached.** A request is cacheable only when it
   is non-streaming, has no tools, has `temperature == 0` (or unset), and the
   deployment's price is known. Anything else bypasses the cache and is
   recorded as a bypass reason.
4. **Never cache a failure.** Only `status == ok` responses are stored.
5. **Invalidation.** Entries expire on TTL and are dropped when the deployment's
   config fingerprint changes at startup. No manual purge route in this slice.
6. **Read-only admin surface.** `GET /admin/cache/status` returns hit count,
   miss count, bypass count by reason, entry count and oldest entry age —
   counts only, never a cached body.
7. **Header.** A cache hit sets `x-sabiroute-cache: hit`; a miss sets `miss`;
   a bypass sets `bypass`. The header is the only observable difference.

## Non-goals

No media caching, no semantic/embedding cache, no cross-tenant sharing, no
persistence across restarts, no cache of streaming responses, no cache of
tool-call responses, no purge or write route, no change when disabled.

## Owner decisions (recommended defaults; NOT accepted until the owner says "APPROVED")

- [ ] **D-12-A:** response caching is **off by default**; enabling it is an
  explicit config change. Recommended: **yes**.
- [ ] **D-12-B:** the cache key includes tenant and project; no entry is ever
  served across tenants. Recommended: **yes**.
- [ ] **D-12-C:** only non-streaming, tool-free, `temperature == 0` requests
  with a known price are cacheable. Recommended: **yes**.
- [ ] **D-12-D:** the cache is in-memory only in this slice; no persistence.
  Recommended: **yes**.
- [ ] **D-12-E:** the admin route returns counts only, never a cached body.
  Recommended: **yes**.

## Acceptance tests

- With `enabled: false`, gateway output is byte-identical and no cache code runs.
- Two tenants sending the same body get two upstream calls, never one.
- A streaming request, a tool request and a `temperature > 0` request each
  bypass with the recorded reason.
- A failed upstream response is never stored.
- TTL expiry causes a fresh upstream call.
- The admin route returns no cached body text.
- Full suite, ruff and mypy clean; live provider prompt hit remains UNVERIFIED.

## Approval

Proposed 2026-12-07. Not buildable until signed in
`docs/planning/TBR-12-TBR-13-SIGNATURE.md`.
