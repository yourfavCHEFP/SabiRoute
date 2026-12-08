# TBR-15: A2A and ACP agent protocols (row 5) — **Accepted**

- **Status:** **Accepted (2026-12-07, owner — signature page `TBR-14-TBR-17-SIGNATURE.md`).**
- **Depends on:** FS-001 (agent protocol compatibility) — **all milestones M0–M5b are recorded Complete** in FS-001 §Milestones (VERIFIED BY INSPECTION, `origin/main` @ `3bebd40`). Tier B §3 row 5 deferred A2A/ACP "until FS-001 closes"; **that blocker is discharged**, which is the sequencing answer.
- **Closes:** Tier B §3 row 5 (MCP half shipped as TBR-08; this is the A2A/ACP half).

## Sequencing answer (the row 5 question)

**Build now, not after FS-001 — because FS-001 is already closed.** FS-001's own milestone table marks M0, M1, M2, M3, M4, M5, M5a and M5b Complete with evidence commits and test files. The 2026-12-04 analysis's deferral condition ("Out of scope until FS-001 closes") is therefore satisfied. A2A/ACP is a **different axis** from FS-001 anyway (peer agents calling agents, not clients calling a gateway), so no FS-001 work is reopened.

Ordering inside this slice: **A2A server first, ACP second.** A2A is the inbound surface that reuses the gateway's auth, budget and settlement; ACP is an outbound client adapter and carries the larger trust question (it runs another agent's code).

## Design

### Slice 1 — A2A (Agent2Agent), inbound only

1. `src/sabiroute/agent_protocols/a2a.py`: an **Agent Card** at `GET /.well-known/agent.json` and a task surface at `POST /a2a/v1/tasks`, `GET /a2a/v1/tasks/{id}`.
2. **The agent is the gateway itself**, advertising only the virtual models the calling key may use (the same allowlist FS-003 already enforces). No external agent is proxied in this slice.
3. **Every task is a normal gateway request underneath**: it resolves through the existing selection path, is budget-metered, is settled, and appears in `/admin/requests` exactly like a chat call. A2A must never be a policy bypass.
4. **Off by default.** `agent_protocols.a2a.enabled: false`; a disabled protocol 404s (the FS-001 rule: a disabled protocol does not exist).
5. **Bind scope:** loopback and tailnet only, refused on any other interface, same rule as TBR-08's MCP surface.
6. **Bounded state:** task records are in-memory, `max_tasks: 256`, TTL 1 hour; no prompt or completion text in a task record beyond what TBR-13 conversations already governs (and only when that feature is on).

### Slice 2 — ACP (agent client protocol), outbound, behind its own flag

7. `src/sabiroute/agent_protocols/acp.py`: an ACP **client** that can hand a request to a configured external agent. Fixed registry written in config (`agent_protocols.acp.peers[]`), no discovery, no dynamic registration.
8. `agent_protocols.acp.enabled: false` **and** a per-peer `enabled: false`. Two keys to turn; one to turn off.
9. **No agent execution on our host.** ACP runs a *configured* peer process only; we never accept a command from a request body, and we never write a peer's files. That is the trust boundary this spec draws.
10. Outbound calls carry the same deadline, retry and budget accounting as a provider attempt, and their failures enter the existing CLAUDE.md §7 classification vocabulary — no new failure classes.

## Non-goals

No A2A federation, no remote agent discovery, no agent-card signing in slice 1, no A2A streaming push notifications, no skill registry, no multi-agent orchestration/planning, no write access to a peer's workspace, no hosted third-party agents, no UI beyond a read-only `/admin/agent-protocols` status view (counts and peer state only).

## Owner decisions

- **D-15-A:** A2A ships before ACP; ACP is a separate, later slice inside this spec. **Recommended: yes.**
- **D-15-B:** both protocols off by default, 404 when off, loopback/tailnet only. **Recommended: yes.**
- **D-15-C:** an A2A task is metered, settled and logged exactly like a chat request — never a bypass. **Recommended: yes.**
- **D-15-D:** ACP peers are a fixed config list; no discovery, no dynamic registration. **Recommended: yes.**
- **D-15-E:** the admin surface is read-only (counts and peer state), per D-08. **Recommended: yes.**

## Acceptance tests

- With the flags off: `/.well-known/agent.json` and `/a2a/v1/tasks` return 404; no ACP code path runs.
- An A2A task with no admin/auth key is rejected; with one, it settles and appears in `/admin/requests` with its true cost.
- A2A cannot select a model outside the calling key's allowlist (assert 403 `model_not_allowed`).
- An ACP peer that is not in the config cannot be reached by any request body.
- Task store is bounded: 257th task evicts the oldest; TTL expiry removes.
- Non-loopback/non-tailnet bind is refused at startup.
- Full suite, `ruff` and `mypy` clean; live peer interop remains UNVERIFIED (no peer available to test against).

## Live interop — VERIFIED 2026-12-08

The "no peer available" caveat above is now discharged. Two harnesses stand up
real servers on real loopback ports and speak to them over TCP, which
`TestClient` (in-process ASGI) never did:

- `scripts/a2a_live_interop.py` — 10/10. Agent card, task submit, task poll,
  unknown-task 404, unauthenticated 401, allowlist 403, extra-field 422.
- `scripts/acp_live_interop.py` — 6/6. Disabled client refuses, unknown peer
  refused, configured peer reached over TCP, non-JSON peer rejected,
  unreachable peer rejected, public peer refused at startup.

Two defects were found by doing this and are fixed in the same change:

1. **A2A tasks never settled.** `STATE_WORKING`, `STATE_COMPLETED` and
   `STATE_FAILED` were defined and exported but never assigned, so every task
   stayed `submitted` forever and acceptance line 46 was not met. `submit_task`
   now routes the task through the gateway's own `/v1/chat/completions`
   in-process with the caller's key, so policy, budgets and usage accounting
   apply unchanged, and records `completed`/`failed` before responding.
2. **ACP had no outbound call.** `AcpClient` resolved a peer name to a URL and
   stopped; nothing ever dialled a peer, so "live ACP interop" had nothing to
   test. `AcpClient.send(name, payload)` now POSTs to the configured peer and
   returns its answer, raising `AcpDisabledError`, `UnknownPeerError` or
   `AcpPeerError` as appropriate. The address still comes only from config
   (D-15-E), so the trust boundary is unchanged.

`tests/test_tbr15_agent_protocols.py::test_a2a_accepts_a_model_inside_the_allowlist`
was amended: it asserted the stub's `submitted` state, which encoded defect 1.
It now asserts the allowlist intent (200 with an id, not 403) and that the
task reaches a terminal state.

## Approval

Accepted 2026-12-07. Owner signed in `docs/planning/TBR-14-TBR-17-SIGNATURE.md`; recorded in `APPROVALS.md`.
