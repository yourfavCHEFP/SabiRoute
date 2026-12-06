# TBR-07: Gateway tool-call filter wiring (slice 2) — **Proposed**

- **Status:** **Accepted (2026-12-06, owner).** Signed in `docs/planning/TBR-SLICE2-SIGNATURE.md`; implementation authorised.
- **Depends on:** TBR-03's `filter_tool_calls`, FS-001's protocol projection.
- **Signer:** owner. See `docs/planning/TBR-SLICE2-SIGNATURE.md`.

## Problem

TBR-03 proves the deny-by-default decision but does not run it. Until it is
wired, tool names proposed by a model reach the client with no SabiRoute
policy decision, and the console correctly reports `filter_unwired_first_slice`.

## Design

1. One engine helper, `src/sabiroute/security/tool_policy.py`, loads a project
   allowlist from config (`extra="forbid"`, default empty = deny all).
2. The filter runs **only on the final projected response**, after translation
   and fallback resolution, before the client sees tool calls.
3. One terminal rejection reason per denied call appears in the response's
   structured trace and in the existing `X-Sabiroute-*` header vocabulary.
4. Streaming: buffer only the tool-call delta until its arguments complete;
   never emit a partially admitted call.
5. Filter failure is a SabiRoute failure, not a provider failure, and is
   classified as `configuration_error` or `sabiroute_internal` respectively.

## Non-goals

No MCP/A2A/ACP server, no tool execution, no changes to provider requests,
no new response format outside the existing protocol contract.

## Owner decisions (checked by owner 2026-12-06)

- [x] **D-07-A:** failure policy = **fail closed** (deny all tool calls on filter error). Recommended: **fail closed**.
- [x] **D-07-B:** allowlist source = per-project config, default empty. Recommended: **yes**.
- [x] **D-07-C:** streaming behavior = buffer tool-call deltas. Recommended: **yes**.
- [x] **D-07-D:** denied calls also produce a rate-limit-safe audit row. Recommended: **yes**.

## Acceptance tests

- All four protocols: allowed calls pass, denied calls carry the stable reason.
- Empty allowlist denies; config error denies; streaming emits no partial call.
- Fallback and health behavior unchanged; no credential text in headers/logs.
- Full suite, ruff and mypy clean; live-provider behavior remains UNVERIFIED.

## Approval

Accepted 2026-12-06 by the owner; see `docs/planning/TBR-SLICE2-SIGNATURE.md`. The recommended defaults were checked.
