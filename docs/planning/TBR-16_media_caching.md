# TBR-16: Media caching (row 8, second slice) — **Accepted**

- **Status:** **Accepted (2026-12-07, owner — signature page `TBR-14-TBR-17-SIGNATURE.md`).**
- **Depends on:** TBR-12 response caching, Accepted 2026-12-07 (shipped: `src/sabiroute/cache/response_cache.py`, `GET /admin/cache/status`).
- **Closes:** Tier B §3 row 8's remaining half. TBR-12 explicitly left "media caching stays declined"; this spec is the decision to reopen it for one narrow slice.

## Problem

TBR-12 caches text completions keyed by `(tenant, project, deployment, model, normalised body)`. Media — base64 inline images, audio and video parts in a response — is **not** in that cache, so an identical image request pays the full upstream cost every time. Media is where the bytes (and the bill) actually are, so the absence is the expensive half of the feature.

Media caching also has a failure mode text caching does not: a cached image served after the upstream model or a rights state changed is a *silently wrong asset*, not a wrong sentence.

## Design

1. `src/sabiroute/cache/media_cache.py`: a **content-addressed** store — key is `sha256(media bytes)`, and the tenant/project is part of the lookup scope, never part of the stored value. Two tenants producing identical bytes get two entries; no cross-tenant read is expressible.
2. **Off by default.** `MediaCachePolicy` in config: `enabled: false`, `max_entries: 64`, `max_bytes_total: 256 MiB`, `max_bytes_per_entry: 16 MiB`, `ttl_seconds: 3600`. With `enabled: false` gateway output is byte-identical to today.
3. **Only cacheable media is cached.** Hosted bytes (`http(s)` URLs) are **not** fetched and not cached — this slice caches only inline base64 media already present in a response we produced. A request whose response is streamed, partial or failed is never stored.
4. **Cache on response settlement only**, at the same point TBR-12 stores a text entry, and only for `status == ok`.
5. **Every hit is verifiable**: a cache hit sets `x-sabiroute-media-cache: hit`, a miss `miss`, a bypass `bypass`, and a hit must return bytes whose digest equals the requested key — the digest is re-checked on read, not trusted.
6. **Bounded and evicting**: LRU over entries, hard byte cap; exceeding the cap evicts rather than grows. No unbounded growth is possible by construction.
7. **Read-only admin surface** per D-08: extend `GET /admin/cache/status` with a `media` block — entry count, total bytes, hit/miss/bypass counts by reason, oldest entry age. **Counts only, never a stored byte, never a digest of a tenant's content.** No purge route in this slice; expiry and config-fingerprint change are the only invalidators.

## Non-goals

No external URL fetching or rehosting; no cross-tenant or global media library; no persistence across restarts; no media streaming re-chunking; no CDN or S3 backend; no cache of failed or partial responses; no purge/write route; no change when disabled.

## Owner decisions

- **D-16-A:** media caching is **off by default**; enabling is an explicit config change. **Recommended: yes.**
- **D-16-B:** inline base64 only — bytes we produced — never a fetched remote URL. **Recommended: yes.**
- **D-16-C:** content-addressed by digest, scoped per tenant/project; no cross-tenant hit. **Recommended: yes.**
- **D-16-D:** in-memory only, LRU, byte-capped; no persistence. **Recommended: yes.**
- **D-16-E:** the admin surface returns counts only, never a byte or a content digest. **Recommended: yes.**

## Acceptance tests

- With `enabled: false`: gateway bytes identical, no media-cache code runs.
- Same tenant, same request twice → one upstream call; a second tenant with identical bytes → a second upstream call.
- A hit returns bytes whose `sha256` equals the key (tampered entry is a miss, never served).
- A streaming, failed or partial response is never stored.
- Byte cap and TTL both evict; entry count never exceeds `max_entries`.
- `/admin/cache/status` `media` block contains no byte content and no per-entry digest.
- Full suite, `ruff` and `mypy` clean; real provider media hit remains UNVERIFIED (no confirmed media deployment).

## Approval

Accepted 2026-12-07. Owner signed in `docs/planning/TBR-14-TBR-17-SIGNATURE.md`; recorded in `APPROVALS.md`.
