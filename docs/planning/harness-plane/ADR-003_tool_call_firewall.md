# ADR-003: Tool-call firewall and controlled MCP proxy

- **Status:** Accepted (2026-12-08, owner) — see `docs/planning/APPROVALS.md`
- **Date:** 2026-12-08
- **Phase:** 40 (L-1)
- **Depends on:** phase 35 (cross-client memory), TBR-07 tool policy
  (`security/tool_policy.py`, `security/tool_firewall.py`), FS-008 seats
- **Precedent:** ADR-001 (memory), ADR-002 (harness plane)

## Context and evidence

TBR-07 already decides, on the projected response path, whether a tool call
reaches the client. That decision is made *after* translation and fallback
resolution and *before* the client sees the call. It is a filter on what the
gateway hands back; it is not a boundary around what a seat can do.

Three facts make that gap matter:

1. **A seat is a process we do not control.** FS-008 gives each seat an
   isolated home, a rendered config and an ephemeral key. The harness inside
   that home can call any MCP server the operator has configured, and the
   gateway never sees those calls. Filtering the response path does not stop
   them.
2. **MCP servers are the actual capability surface.** A filesystem server, a
   shell server or a database server grants more than any model choice does.
   Today that surface is configured per harness, outside SabiRoute's view.
3. **The audit trail is process-local and bounded.** `ToolAuditLog` is a
   `deque(maxlen=500)` in memory. It is right for a request-path filter and
   wrong for a security boundary, where "the evidence rolled off" is not an
   acceptable answer.

## Options

**A. Leave it as it is.** TBR-07 filters responses; MCP configuration stays
per harness. Cheapest, and honest about what it does not cover — but it means
the gateway's tool policy is advisory for seats, and a seat can reach any
server its harness config names.

**B. Deny MCP entirely for seats.** Seats get no MCP servers. Strongest
boundary, and unusable: most harnesses need at least a filesystem server, and
operators would work around it by editing the harness config directly, which
is worse than a proxy because it is invisible.

**C. A controlled MCP proxy.** SabiRoute runs one MCP proxy per seat. The
seat's rendered config points at the proxy, never at a real server. The proxy
holds the real server connections, applies the same policy vocabulary TBR-07
already uses, and writes a durable audit row per call. The seat cannot reach a
server the proxy does not hold, because its config names only the proxy.

**D. A full sandbox.** Kernel-level isolation of every seat. Correct in the
long run and out of scope here: it is an operating-system project, not a
gateway feature, and it would not replace the need for a policy layer anyway.

## Decision

**Option C**, with the boundaries stated plainly:

- The proxy is **opt-in per project** (`tool_firewall.enabled`, default
  false). While it is off, nothing changes: no proxy process, no new config
  key in a rendered file, no new table.
- The proxy is **the only MCP endpoint a seat's rendered config names**. A
  seat whose config names a server directly is a configuration the proxy
  cannot protect, and `seat up` reports it as a gate warning
  (`mcp_unproxied`) rather than silently proceeding.
- Policy is **the same vocabulary TBR-07 uses** — allow, deny, and the same
  stable reason words. One policy language, two enforcement points, so an
  operator does not learn two.
- Audit is **durable and content-free**: one row per call with the server
  name, the tool name, the decision and a reason word. Arguments are never
  stored. This is the deliberate difference from `ToolAuditLog`, which stays
  as the request-path ring it is.
- **Fail closed.** A proxy that cannot reach its policy, cannot write its
  audit row, or cannot resolve a server refuses the call. A tool call that
  cannot be recorded is a tool call that did not happen.

## Threat model

| Threat | Covered? | How |
|---|---|---|
| A seat calls a tool the policy denies | Yes | Proxy refuses before the server sees it |
| A seat reaches a server the proxy does not hold | Partly | Its config names only the proxy; a hand-edited config is reported as `mcp_unproxied`, not prevented |
| A seat exfiltrates data through an allowed tool | No | Policy decides *which* tools, not what they do with their arguments |
| A seat reads the proxy's own credentials | Partly | The proxy holds server credentials; the seat's config carries only the proxy endpoint and its seat key |
| Audit rows are lost | No | Durable rows, but a proxy crash between call and write loses that row; the call is refused first, so the window is a refusal, not a silent allow |
| A malicious MCP server | No | Out of scope: the proxy is a policy point, not a server sandbox |

The honest summary: this closes the "seat reaches an unapproved tool" gap and
does not close "an approved tool does something harmful". Saying so is part of
the decision.

## Data model (proposed names)

- `tool_firewall.enabled: bool = false`
- `tool_firewall.servers: list[{name, command, args, env_from}]` — the real
  servers the proxy holds. `env_from` names environment variables, never
  literal secrets.
- `tool_firewall.policy: {allow: [...], deny: [...]}` — the TBR-07 vocabulary.
- Table `tool_call_audit(project_id, seat_id, server, tool, decision, reason,
  at)` — content-free, append-only, retained 30 days like the seat journal.

## Acceptance tests

| # | Test | Expected |
|---|---|---|
| 1 | Flag off | no proxy process, no new config key, no table |
| 2 | Allowed call | reaches the server, one audit row |
| 3 | Denied call | refused before the server, one audit row with the reason |
| 4 | Policy unreadable | call refused, `policy_unavailable` |
| 5 | Audit write fails | call refused, never a silent allow |
| 6 | Seat config names a server directly | `seat up` warns `mcp_unproxied` |
| 7 | Audit row content | no arguments, no secrets, stable columns |
| 8 | Proxy crash mid-call | the call is refused, not retried blindly |
| 9 | Full suite | no regression |

## Benchmarks

Proxy overhead per call: p50 and p95 added latency at 1, 10 and 100 concurrent
seats, measured against a stub server. Target: p95 under 5 ms added.

## Licenses

No third-party code. The MCP wire format is implemented from its public
specification; no server implementation is vendored.

## Effort

5 days: proxy process and server connections (2), policy and audit (1.5),
rendered-config integration and the `mcp_unproxied` warning (1), tests and
benchmark (0.5).

## Open questions (owner, safe default)

1. **Should the proxy be on by default for new projects?** Safe default: off.
   Turning it on changes what a seat can reach, and that is the operator's
   call, not a default.
2. **Should a denied call fail the request or return a tool error to the
   model?** Safe default: return a tool error, so the model can adapt, and
   record the denial. Failing the whole request would make one denied tool
   break an otherwise fine turn.
3. **Retention for `tool_call_audit`?** Safe default: 30 days, matching the
   seat journal (FS-008 D-4).

## Approval

Accepted 2026-12-08 by the SabiRoute owner. The owner's verbatim reply:
"I ACCEPT phase 39/40 scope, append my signature and start working". Recorded in
`docs/planning/APPROVALS.md`; the three open questions are accepted at their
stated safe defaults and overturnable by the owner at any time.
