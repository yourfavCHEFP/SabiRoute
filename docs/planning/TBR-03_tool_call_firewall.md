# TBR-03: Tool-call firewall (first slice)

- **Status:** **Accepted (2026-12-06, owner).**
- **Tier:** B — ledger row 5, "MCP server + agent protocols"; supersedes D1's v1 decline at spec level.
- **Depends on:** SCOPE_v1 D-04 ("tool enforcement only through a controlled MCP proxy or client adapter").
- **Owner instruction:** "okay, let's accept the specs then, bring it on !"

## Problem

SabiRoute already forwards tool definitions and tool calls through the one LiteLLM
egress path, but there is no declared, testable boundary deciding which tool a
model may propose. A full MCP/A2A/ACP server is a different product axis; this
slice takes only D-04's narrow enforcement primitive.

## Goals / non-goals

Goals:
1. A pure deny-by-default filter over model-proposed tool calls, keyed by an
   explicit allowlist of tool names.
2. Stable denial reasons: `tool_not_allowed`, `malformed_tool_call`,
   `duplicate_tool_call_id`.
3. Deterministic ordering and no mutation of the input.
4. No text from the tool call in a log or exception.

Non-goals: an MCP server, A2A/ACP transports, tool execution, provider retries,
a new config section, and any change to `/v1/chat/completions` in slice 1.

## Slice 1 (this build)

`src/sabiroute/security/tool_firewall.py` plus tests. Callers in later slices
pass the parsed tool-call list from the response path; this slice only proves the
decision function. Not importing it anywhere keeps the gateway unchanged.

## Acceptance

- Empty allowlist denies every call; allowed names pass unchanged.
- Malformed entries are denied with the stable reason, never an exception.
- Duplicate ids are denied deterministically; input objects are unchanged.
- Full suite and mypy stay green; gateway does not import the module yet.

## Approval

Accepted by the owner 2026-12-06: "okay, let's accept the specs then, bring it on !".
Open questions: none — the defaults above are accepted.
