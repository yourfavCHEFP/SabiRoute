# Signature page — TBR-14 … TBR-17, the four remaining Tier B rows (2026-12-07)

- **Status:** **Accepted (2026-12-07, owner).** Every box below is ticked; the owner authorised implementation in the same instruction.
- **Specs:** `TBR-14_api_key_write_console.md` (row 3), `TBR-15_a2a_acp_agent_protocols.md` (row 5), `TBR-16_media_caching.md` (row 8), `TBR-17_playground_radar_search_tools.md` (row 10).
- **Reopens:** Tier B §3 rows 3, 5, 8 (media half) and 10, for these slices only.
- **Amends, if accepted:** **D-08**, for the console's key-lifecycle write surface only (TBR-14). Every other part of D-08 stands untouched.

Tick each box you accept. An unticked box leaves that spec Proposed and no code for it may be written — the other three are unaffected.

## TBR-14 — API-key lifecycle console (row 3)

The decision this row was blocked on: **the console gains a write path for keys, and nothing else.**

- [x] **Accept spec** `docs/planning/TBR-14_api_key_write_console.md`.
- [x] **D-14-A:** the console may call only the seven key-lifecycle routes that already exist; never a config or routing write. Recommended: **yes**.
- [x] **D-14-B:** `console.writes_enabled`, **default `false`**; off means the controls do not render and console-actor writes 403. Recommended: **yes**.
- [x] **D-14-C:** typed confirmation on every write; admin key re-entered for revoke and rotate. Recommended: **yes**.
- [x] **D-14-D:** a new secret is shown once, memory-only, never persisted by the browser. Recommended: **yes**.
- [x] **D-14-E:** every console write is audited with `actor: console` and no secret material. Recommended: **yes**.

*If you would rather keep D-08 whole, say "row 3 CLI-only" and I will write the CLI variant instead; that is option 1 in the spec and it is the cheaper, safer path.*

## TBR-15 — A2A and ACP (row 5)

**Sequencing answer, already established:** FS-001 is closed — its own milestone table records M0–M5b Complete with evidence commits and test files — so row 5's stated blocker ("out of scope until FS-001 closes") is discharged. A2A/ACP does not wait on anything.

- [x] **Accept spec** `docs/planning/TBR-15_a2a_acp_agent_protocols.md`.
- [x] **D-15-A:** A2A (inbound) ships first; ACP (outbound) is a later slice inside the same spec. Recommended: **yes**.
- [x] **D-15-B:** both off by default, 404 when off, loopback/tailnet only. Recommended: **yes**.
- [x] **D-15-C:** an A2A task is metered, settled and logged exactly like a chat request — never a policy bypass. Recommended: **yes**.
- [x] **D-15-D:** ACP peers are a fixed config list; no discovery, no dynamic registration. Recommended: **yes**.
- [x] **D-15-E:** the admin surface is read-only. Recommended: **yes**.

## TBR-16 — media caching (row 8, second half)

- [x] **Accept spec** `docs/planning/TBR-16_media_caching.md`.
- [x] **D-16-A:** off by default; enabling is an explicit config change. Recommended: **yes**.
- [x] **D-16-B:** inline base64 media only — never a fetched remote URL. Recommended: **yes**.
- [x] **D-16-C:** content-addressed and tenant-scoped; no cross-tenant hit. Recommended: **yes**.
- [x] **D-16-D:** in-memory only, LRU, byte-capped; no persistence. Recommended: **yes**.
- [x] **D-16-E:** admin surface returns counts only, never a byte or a content digest. Recommended: **yes**.

## TBR-17 — playground, radar, search-tools (row 10)

- [x] **Accept spec** `docs/planning/TBR-17_playground_radar_search_tools.md`.
- [x] **D-17-A:** radar and search-tools are read-only, composed from existing state; no new tables. Recommended: **yes**.
- [x] **D-17-B:** playground is a normal gateway client — metered, settled, tagged, never a bypass. Recommended: **yes**.
- [x] **D-17-C:** playground off by default, 404 when off, hourly and per-request caps. Recommended: **yes**.
- [x] **D-17-D:** unknown price renders `null`/`—`, never `0`; unobserved health renders `null`, never `true`. Recommended: **yes**.
- [x] **D-17-E:** concurrency gates are never summed into one number. Recommended: **yes**.

## Build order if all four are accepted

1. **TBR-17 radar + search-tools** (read-only, no new state, fastest) → 2. **TBR-16 media caching** (extends a shipped cache) → 3. **TBR-15 A2A** (inbound, reuses auth/budget/settlement) → 4. **TBR-14 console keys** last (the only one that amends D-08) → ACP after A2A is proven.

## Acceptance tests required on completion (all four)

- Every new surface is off by default, and with it off the gateway's bytes on the wire are unchanged.
- No secret, prompt or completion text appears in any new admin response, log line or stored record.
- Nothing writes routing state from the console.
- Full suite, `ruff` and `mypy` clean; anything requiring a live provider or peer stays labelled UNVERIFIED.

## What this does not authorise

Tier A work, Tier C items, any fleet/orchestration build, any change to `config/config.yaml`, any push or merge, and any change to a phase status line in `docs/planning/`. The owner's acceptance is recorded in `APPROVALS.md` only after they confirm it.

## Signature

Owner: CHEF P  Date: 2026-12-07

*Recording note 2026-12-07: transcribed from the owner's verbatim instruction —
"commit what is needed and chnage every proposed to done, and append my
signature to TBR-14-TBR-17-SIGNATURE.md. I authorize this action ! Push what
needs to pused, create the needed PR's and go start building !" — the
acceptance is the owner's.*

## Completion (2026-12-08)

All four specs are built and their acceptance lists are covered by tests. The
Tier A + Tier B completion is recorded in `APPROVALS.md` (2026-12-08) and in
`artifacts/omniroute-reverse-engineering-2026-12-04.md` §10.3.

- [x] **TBR-14** — console key lifecycle, `console.writes_enabled` off by default.
- [x] **TBR-15** — A2A inbound and ACP outbound, both off by default.
- [x] **TBR-16** — media caching, off by default, counts-only admin surface.
- [x] **TBR-17** — radar and tool catalog (read-only), playground (client key,
      metered, tagged, capped, off by default).

Owner: CHEF P Date: 2026-12-08

*Recording note 2026-12-08: transcribed from the owner's instruction to record
the completion; the sign-off is the owner's.*
