# TBR-05: CLI-agent fleet boundary (accepted, not absorbed)

- **Status:** **Accepted (2026-12-06, owner).**
- **Tier:** B — ledger row 6, "CLI-agent fleet (conductor, cli-agents, cloud-agents)".
- **Depends on:** none. This spec is a boundary decision, not a build authorization.
- **Owner instruction:** "okay, let's accept the specs then, bring it on !"

## Problem

Fleet orchestration is a product of its own. Absorbing it into the gateway would
add a second control plane, a second identity model and a second execution path,
contradicting "SabiRoute decides, LiteLLM executes" and the single egress rule.

## Decision

TBR-05 is accepted **as a boundary**: the gateway does not implement a seat
supervisor, conductor, fleet scheduler or cloud-agent control plane. That work
remains in the harness plane (`docs/planning/harness-plane/`) and outside 00–20.

The only permitted interface is the existing client-facing one: a CLI agent
talks to SabiRoute through a configured client template (`setup_cli.py`) and the
ordinary OpenAI-compatible routes. No fleet-specific auth, header, routing
marker or database table is added.

## Goals / non-goals for this build

Goal: record the boundary where both the ledger and the owner decisions can
read it, so a later slice cannot claim fleet work is authorised by Tier B.
Non-goals: any code, any new route, any config key, any harness-plane file.

## Acceptance

- A test asserts the gateway has no fleet supervisor or conductor symbol.
- No new route, config field or dependency is introduced.
- Ledger §10 and `APPROVALS.md` point at this document as row 6's terminal state.

## Approval

Accepted by the owner 2026-12-06: "okay, let's accept the specs then, bring it on !".
Open questions: none — the boundary above is accepted.
