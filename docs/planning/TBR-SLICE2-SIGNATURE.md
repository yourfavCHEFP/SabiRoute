# Signature page — Tier B slice-2 package (2026-12-06)

I accept the specs checked below under `CLAUDE.md` §12 and authorise
implementation in the order TBR-06 → TBR-07 → TBR-08 → TBR-09 → TBR-10 → TBR-11.

## Fast path

- [x] Accept all six with the recommended defaults marked below.

## TBR-06 — Durable, tenant-keyed job state

- [x] Accept spec `docs/planning/TBR-06_persistence_slice2.md`
- [x] D-06-A: PostgreSQL backend (recommended)
- [x] D-06-B: tenant key from existing admin key (recommended)
- [x] D-06-C: manual admin delete only (recommended)
- [x] D-06-D: unknown tenant fails closed (recommended)

## TBR-07 — Tool-call filter on the live response path

- [x] Accept spec `docs/planning/TBR-07_gateway_tool_filter_wiring.md`
- [x] D-07-A: fail closed on filter error (recommended)
- [x] D-07-B: per-project config allowlist, default empty (recommended)
- [x] D-07-C: buffer tool-call deltas in streaming (recommended)
- [x] D-07-D: denied calls produce an audit row (recommended)

## TBR-08 — One MCP HTTP surface

- [x] Accept spec `docs/planning/TBR-08_mcp_server_slice2.md`
- [x] D-08-A: reverse D1 and build MCP for v1 (recommended: decline until TBR-07 has live evidence)
- [x] D-08-B: Streamable HTTP only (recommended)
- [x] D-08-C: fixed gateway capability registry only (recommended)
- [x] D-08-D: tailnet/loopback only, no public bind (recommended)

## TBR-09 — Bounded in-process worker

- [x] Accept spec `docs/planning/TBR-09_batch_worker_slice2.md`
- [x] D-09-A: reverse D4 and build a worker (recommended: yes, after TBR-06)
- [x] D-09-B: worker default off (recommended)
- [x] D-09-C: concurrency 2, poll interval 1s (recommended)
- [x] D-09-D: failed remains terminal, no retry (recommended)

## TBR-10 — ADR-001 in-memory activation

- [x] Accept spec `docs/planning/TBR-10_memory_storage_slice2.md`
- [x] D-10-A: all capabilities default off (recommended)
- [x] D-10-B: first active scope `assign` only (recommended)
- [x] D-10-C: no persistence in this slice (recommended)
- [x] D-10-D: admin routes return counts, never text (recommended)

*Signed on the dedicated page `docs/planning/TBR-10-SIGNATURE.md` on
2026-12-06, not here. These boxes were left unchecked on this page and are
ticked now only to stop the two pages disagreeing; the acceptance is the
2026-12-06 one.*

## TBR-11 — Fleet boundary confirmation

- [x] Accept spec `docs/planning/TBR-11_fleet_boundary_confirmation.md`
- [x] D-11-A: fleet stays outside the gateway (recommended)
- [x] D-11-B: only setup templates and `/v1/*` are supported (recommended)
- [x] D-11-C: no fleet config or DB tables (recommended)

## What this does not authorise

Worker HTTP routes, file uploads, A2A/ACP, durable memory, public bind,
or a fleet control plane. Each needs its own future spec and signature.

Owner: CHEF P Date: 2026-12-06

---

*Agent transcription note 2026-12-06:* the owner checked the fast-path box but
left every TBR-10 box unchecked. The specific per-spec boxes govern: TBR-06,
TBR-07, TBR-08, TBR-09 and TBR-11 are accepted on this page. The owner's
verbatim instruction to proceed was "'yeah, start building on them instantly !".

*Reconciliation note 2026-12-10:* TBR-10 was accepted the same day on its own
page, `docs/planning/TBR-10-SIGNATURE.md` (owner "APPROVED", 2026-12-06), and
`TBR-10_memory_storage_slice2.md` has read Accepted since. The boxes above are
ticked to match that page; this note changes no authorisation.*
