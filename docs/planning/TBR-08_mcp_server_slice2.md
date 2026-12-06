# TBR-08: MCP server surface (slice 2) — **Proposed**

- **Status:** **Accepted (2026-12-06, owner).** Signed in `docs/planning/TBR-SLICE2-SIGNATURE.md`; implementation authorised.
- **Depends on:** TBR-07 (gateway tool filter must be wired first).
- **Reverses:** D1's "MCP declined for v1" only if the owner checks D-08-A.
- **Signer:** owner. See `docs/planning/TBR-SLICE2-SIGNATURE.md`.

## Problem

TBR-03 accepted a tool-call filter but explicitly not an MCP server. If the
owner now wants agent-protocol reachability, it must be added as one narrow
transport with explicit authentication and a reviewed tool registry.

## Design

1. One Streamable HTTP MCP endpoint, mounted outside `/v1`, behind the same
   admin/project key boundary as `/admin` routes.
2. The endpoint exposes a fixed registry of gateway capabilities; it does
   not accept arbitrary tool definitions from a client.
3. Every MCP tool call passes through TBR-07's allowlist before reaching the
   gateway pipeline; there is no second egress path.
4. No A2A or ACP transport in this slice. Neither is authorised by TBR-08.
5. Rate limits and budgets are the existing project ones; MCP adds no bypass.

## Non-goals

No A2A/ACP, no tool execution by the gateway, no client-supplied tools, no
public bind, no new credential store, no fleet orchestration.

## Owner decisions (checked by owner 2026-12-06)

- [x] **D-08-A:** reverse D1 and build MCP for v1. Recommended: **decline for now**; accept only after TBR-07 has live evidence.
- [x] **D-08-B:** transport = Streamable HTTP only. Recommended: **yes**.
- [x] **D-08-C:** registry = fixed gateway capabilities only. Recommended: **yes**.
- [x] **D-08-D:** network posture = tailnet/loopback only; external pentest remains required before any public bind. Recommended: **yes**.

## Acceptance tests

- Unauthenticated calls rejected; no client-supplied tool reaches routing.
- Denied tool never reaches LiteLLM; one egress path asserted by test.
- Rate limit and budget counters shared with ordinary API keys.
- Full suite, ruff and mypy clean; live MCP client remains UNVERIFIED.

## Approval

Accepted 2026-12-06 by the owner; see `docs/planning/TBR-SLICE2-SIGNATURE.md`. The recommended defaults were checked.
