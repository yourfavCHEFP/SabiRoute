# TBR-11: Fleet boundary confirmation (slice 2) — **Proposed**

- **Status:** **Accepted (2026-12-06, owner).** Signed in `docs/planning/TBR-SLICE2-SIGNATURE.md`; implementation authorised.
- **Depends on:** Accepted TBR-05 boundary, harness-plane planning docs.
- **Signer:** owner. See `docs/planning/TBR-SLICE2-SIGNATURE.md`.

## Problem

TBR-05 recorded that the CLI-agent fleet is not absorbed into the gateway, but
it did not record where fleet work may live or which gateway interfaces fleet
agents may use. Without that, a future seat supervisor can accidentally become
a second control plane.

## Design (a governance slice, not code)

1. Fleet work stays in `docs/planning/harness-plane/`, with its own specs and
   acceptance; no `sabiroute.*` module implements fleet orchestration.
2. A fleet agent may use only the client-facing surfaces: `sabiroute setup`
   templates, `/v1/*` routes and the ordinary admin key boundary.
3. No fleet-specific header, routing marker, credential type or DB table is
   added to the gateway.
4. The existing test that asserts the gateway has no conductor/fleet symbols
   remains; it is extended to cover the config schema.
5. If the owner later wants fleet inside the gateway, that is a new ADR-level
   decision, not an amendment to this spec.

## Non-goals

No supervisor, conductor, seat registry, tunnel, cloud-agent control plane or
harness-plane implementation. No code in this slice.

## Owner decisions (checked by owner 2026-12-06)

- [x] **D-11-A:** confirm fleet stays outside the gateway. Recommended: **yes**.
- [x] **D-11-B:** only setup templates and `/v1/*` are supported interfaces. Recommended: **yes**.
- [x] **D-11-C:** no fleet-specific config or DB table. Recommended: **yes**.

## Acceptance tests

- Test asserts no fleet/conductor symbols in gateway, config or routes.
- Documentation cross-links are present in both planes.
- No dependency, route or config change; full suite, ruff and mypy clean.

## Approval

Accepted 2026-12-06 by the owner; see `docs/planning/TBR-SLICE2-SIGNATURE.md`. The recommended defaults were checked.

## Cross-plane references

- Harness-plane scope: [HARNESS_PLANE_SCOPE.md](harness-plane/HARNESS_PLANE_SCOPE.md)
- Harness-plane index: [README.md](harness-plane/README.md)
