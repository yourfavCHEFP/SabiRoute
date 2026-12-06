# Signature page — Tier B slice-2 package (2026-12-06)

All six specs below are **Proposed**, not Accepted. Under `CLAUDE.md` §12 no code
may start until the owner checks the acceptance box here and the corresponding
block is added to `APPROVALS.md`. An unchecked decision box means the safe
default in the spec applies; it does not mean the spec is accepted.

Recommended build order: `TBR-06` → `TBR-07` → `TBR-08` → `TBR-09` → `TBR-10` → `TBR-11`.

| Spec | What it opens | Owner decision box | Accepted? |
|---|---|---|---|
| [TBR-06](TBR-06_persistence_slice2.md) | Durable job state, tenant-keyed | D-06-A…D-06-D | [ ] |
| [TBR-07](TBR-07_gateway_tool_filter_wiring.md) | Filter tool calls on the live response path | D-07-A…D-07-D | [ ] |
| [TBR-08](TBR-08_mcp_server_slice2.md) | One MCP HTTP surface; reverses D1 | D-08-A…D-08-D | [ ] |
| [TBR-09](TBR-09_batch_worker_slice2.md) | In-process worker; reverses D4 | D-09-A…D-09-D | [ ] |
| [TBR-10](TBR-10_memory_storage_slice2.md) | ADR-001 activation, in-memory | D-10-A…D-10-D | [ ] |
| [TBR-11](TBR-11_fleet_boundary_confirmation.md) | Fleet stays outside the gateway | D-11-A…D-11-C | [ ] |

## What signing does and does not do

Signing accepts **slice 2 as written**: tests, docs and the exact non-goals in
each spec. It does not accept a worker HTTP API, file uploads, A2A/ACP, durable
memory, a public bind, or a fleet control plane. Each of those needs another
spec and another signature.

## Owner signature

I accept the checked specs above, with the decision boxes as marked, and
authorise their implementation in the stated order.

- [ ] **Accept all six with the recommended defaults**
- Or mark individual rows above: ______________________________________

Owner: ______________________________  Date: ____________

*Agent note: entered 2026-12-06 at the owner's instruction "yes, draft it ! I
will sign". The owner has not yet signed; do not tick these boxes on their behalf.*
