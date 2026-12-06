# TBR-02: Console insights — playground, radar, tools

- **Status:** **Accepted (2026-12-06, owner).**
- **Tier:** B — ledger row 10, the non-memory half of "playground / radar / search-tools / memory".
- **Depends on:** existing read-only `/admin/translate/scenarios`, `/admin/routing/health`, `/admin/api-endpoints`.
- **Owner instruction:** "okay, let's accept the specs then, bring it on !" — reopens D2's deferral.

## Problem

The console already has playground, health-radar and endpoint data, but only as
separate views. There is no single read-only surface that says which protocol
scenarios exist, how deployments stand, and which tool-related capability is
enabled. Operators must combine screens by hand.

## Goals / non-goals

Goals:
1. A pure aggregation function that takes existing snapshots and returns three
   named sections: `playground`, `radar`, `tools`.
2. `GET /admin/insights` returns that aggregation, declares freshness, and is
   covered by the existing admin key boundary.
3. No section upgrades "observed" to "healthy" or "declared" to "working".
4. Reads only; no mutating request, no new credential read, no new state store.

Non-goals: a new frontend, a new scenario corpus (reuse FS-001's), live provider
calls, tool execution, and any write endpoint. Memory stays under ADR-001.

## Slice 1 (this build)

`src/sabiroute/api/insights.py` with the pure builder, one admin route, tests.
`playground` reports scenario names and count from `run_scenarios()`; `radar`
reuses `/admin/routing/health`'s status vocabulary; `tools` reports protocol
flags and the tool-call firewall's declared enforcement state.

## Acceptance

- Response has exactly the three sections, each with a count and items.
- Unobserved deployments stay `unobserved`; no status is inferred.
- Route requires the admin key like every other `/admin` route.
- Console's read-only contract and full suite remain green.

## Approval

Accepted by the owner 2026-12-06: "okay, let's accept the specs then, bring it on !".
Open questions: none — the defaults above are accepted.
