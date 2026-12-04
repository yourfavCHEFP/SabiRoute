# Phase Audit Scorecard — phases 00–48

Recorded 2026-12-04 on trunk `origin/main` @ `968e0ab` with the promotion patch from
PR #35 (`feat/phase-status-promotion`) applied. Supersedes
`artifacts/phase-audit-scorecard-20261127.md`, which was measured on the now-abandoned
`feat/sabiroute-routing-foundation` at `80bb83c` — 212 commits behind, and missing
`scripts/phase16_remote_access_check.py` entirely. Do not quote the 2026-11-27 numbers.

**Scope.** Phases 00–48. Phases 00–20 are audited against run gates (§2–§4). Phases
21–48 are the proposed roadmap in `docs/planning/PHASE_MAP.md`, none of which has started,
so their rows carry dependencies and spec readiness rather than gate results (§5).

**Provenance:** every 00–20 status below is the README row as promoted in PR #35, where
that promotion was itself justified by desk re-runs recorded in
`artifacts/phase-status-collated-2026-12-03.md`. No seat report is quoted unchecked.

**Desk gates re-run on trunk bases:** W1 1636 passed / 15 skipped (1651 after replay),
W2 1628 / 15 without services and 1642 / 1 with PostgreSQL + Redis, W3 1641 / 15
(1656 after replay). Ruff and mypy clean (66 files). The 15 skips are the
`SABIROUTE_TEST_PG_URL` / `SABIROUTE_TEST_REDIS_URL` integration tests.

**Vocabulary:** Complete requires implemented + tested + live-verified + documented.
Implemented is not Complete.

---

## 1. Phases 00–20: scorecard

| Phase | Status | Evidence | Gap | Next action |
|---:|---|---|---|---|
| 00 | Complete | Typed config + validation, app factory; suite green | none | maintain |
| 01 | Complete | Non-streaming and streaming documented on the live path | fallback covered by tests only | maintain |
| 02 | In progress | 6 of 14 aliases returned a real completion on 2026-11-23 | 8 aliases account/provider blocked: openai 429, gemini 503, together 401, deepinfra/minimax/huggingface/cerebras 402, kimi 429 | owner funds or keys them; a set credential is not a working alias |
| 03 | Complete | Registry + aliases; `config/config.yaml` is the runtime catalog | none | maintain |
| 04 | Complete | Six route policies validated at startup; `research` live | one policy exercised live | maintain |
| 05 | Complete | Real OpenAI 429 drove deterministic fallback to NVIDIA NIM in 2.48s | shipped catalog gives every alias one deployment | accepted design; re-open if a second target is added |
| 06 | Complete | Cooldown trips at three failures, live over five requests | none (passive-only is deliberate, `docs/routing.md` amendment) | maintain |
| 07 | Complete | Live success and failure paths produce metrics, latency, usage | counters in-process by design | maintain |
| 08 | Complete | `PostgresApiKeyStore` live; tenant isolation passed on disposable PG | none | maintain |
| 09 | Complete | Client/admin boundary; key issued and revoked live | none | maintain |
| 10 | Complete | Budget and rate-limit admission/rejection; `Retry-After` asserted on 429 only | no real billing period exercised | maintain |
| 11 | Implemented | Capability matrix for 6 reachable aliases, 72 calls, `artifacts/phase11-capability-matrix-2026-12-03.md`; contract test fails on a false claim | breadth: 8 of 14 aliases stay unknown, so their other capabilities are UNVERIFIED | none to write; completes when Phase 02 breadth lands |
| 12 | Complete | `deterministic-v1` on measured signals, persisted to Redis, hydrated on restart, live-verified | none | maintain |
| 13 | In progress | 13.1 committed; 13.2 closed by its exclusion rule with scoped and unscoped audits | no dataset exists; `training_authorized` false | dataset first, then authorization (§3) |
| 14 | Implemented | Four strategies over one measured set of 72 calls, `artifacts/phase14-nondegenerate-2026-12-03.md` | first selection is degenerate: groq is first in order, fastest and 12/12 reliable; cost cannot rank, no price declared | §3 |
| 15 | Complete (owner-owned) | Browser-verified dashboard, 53 tests, accessibility-tree pass | excluded from this audit by owner instruction | owner |
| 16 | Complete | Loopback bind, tailnet-only serve, `AllowFunnel` empty, node tagged, ACL narrowed to one source; posture check 5/5 PASS exit 0 run by owner | only permitted peer is offline 129 days | bring a client online when access is actually wanted |
| 17 | Complete | F-01..F-13 closed, F-10/F-11/F-12 re-read by the desk; scans recorded | credential rotation for `openai`/`huggingface`; external pen test | owner: rotate, then commission the test |
| 18 | Complete | Compose e2e with PG + Redis; 101 new regression tests, 1642 passed / 1 skipped | hosted-CI PostgreSQL pin written but unapplied (`.github/**`, protected) | owner applies the pin |
| 19 | Complete | Hosted Actions green on `main` @ `117082f`, run 45214417046, all five checks | none | maintain |
| 20 | Complete | Local Compose e2e: five services, migrations `0001`–`0006`, one 200 completion in the usage ledger | public exposure unreviewed | owner's Phase 20 review before any public bind |

---

## 2. Summary of 00–20

**17 Complete** — 00, 01, 03, 04, 05, 06, 07, 08, 09, 10, 12, 15, 16, 17, 18, 19, 20.
**2 Implemented** — 11, 14.
**2 In progress** — 02, 13.

Every remaining non-Complete row in 00–20 is blocked on the same two things: provider
money and keys (02, and 11 through it) and owner authorization or decision (13.3, 14, plus
the Phase 17 and 20 follow-ups). **No phase in 00–20 has unwritten engineering left except
Phase 13's dataset — and §5 shows that dataset depends on roadmap work that does not exist
yet.**

---

## 3. The three open rows in 00–20, and exactly what closes each

### Phase 14 — Benchmarking (Implemented to Complete)

Three distinct paths, in order of cost:

1. **Declare prices** in config for each deployment. This makes the cost strategy rankable
   instead of `cost_undeclared`, and it is free. It does not fix first-selection agreement:
   groq still wins on order, latency and reliability.
2. **Make an alias ahead of groq in configured order reachable** (openai or gemini). Then
   priority and measured must diverge at position 1, which is what the row waits for. This
   is the Phase 02 money problem again.
3. **Amend the acceptance criterion** to accept first-selection agreement given that
   rankings already diverge at 2 of 6 positions. This is a written decision, not a run. The
   risk is that it becomes a definition change made to turn a red gate green.

Recommended: do 1 now, because it is free and improves the harness, and take 3 only if the
owner is willing to state why agreement at position 1 is acceptable. Otherwise 14 closes
with 02.

### Phase 11 — Capability routing (Implemented to Complete)

Nothing to write. The matrix exists for six aliases, and a contract test already fails when
config claims a capability the artifact does not list. The row cannot complete until more
aliases are reachable, because an unmeasured capability is UNVERIFIED by definition and the
design refuses to satisfy a requirement from an unknown.

Recommended: leave it Implemented and honest. It closes the day Phase 02 breadth lands.

### Phase 13 — ML-assisted routing (In progress, further)

13.1 and 13.2 are done. What is left is the only genuine engineering gap in 00–20:

1. **A dataset.** A fresh re-audit found none, and its diagnostic invocation failed before
   querying, so all five fresh checks are UNVERIFIED. Nothing trains without labelled
   outcomes. The observation-campaign design from 13.2
   (`artifacts/phase13-2-observation-campaign-2026-12-03.md`) is the starting point.
2. **Outcome capture.** Recording whether a route decision was good needs real served
   traffic and a feedback path. This is roadmap Phase 42 (§5), which is not built and
   depends on 35 → 34 → 33 → 26/23.
3. **Authorization.** `training_authorized` is false and enforced at
   `intelligence/dataset.py:657`, `:698`, `:1106`. This is the owner's switch and should stay
   off until 1 and 2 exist.

**Strategic consequence, stated plainly:** the roadmap's path to Phase 13's dataset runs
through Phase 42, which sits behind a chain of unstarted features. Phase 13 cannot close
on the current roadmap within any short horizon. The alternatives are to accept that, or to
authorize a narrower offline dataset with recorded provenance — which is a different claim
about evidence than "trained on real outcomes", and should be named as such if taken.

Recommended order as the roadmap stands: outcome capture, then a dataset with provenance,
then ask for authorization. Asking for authorization first produces no artifact.

---

## 4. What the owner must do

| # | Action | Unblocks |
|---|---|---|
| 1 | Merge PR #35 | README rows for 14, 16, 17, 18, 20 (applied, awaiting merge) |
| 2 | Rotate `openai` and `huggingface` credentials | Phase 17 follow-up; the leaked values are still valid |
| 3 | Commission the external penetration test | Phase 17 completeness |
| 4 | Declare per-deployment prices, or accept the amended 14 criterion | Phase 14 |
| 5 | Fund or key the eight blocked aliases | Phase 02 and 11 breadth |
| 6 | Authorise training, but only after a dataset exists | Phase 13.3 |
| 7 | Apply the hosted-CI PostgreSQL pin to `.github/**` | Phase 18 CI policy |
| 8 | Phase 20 public-exposure review before any public bind | Phase 20 |
| 9 | Approve a starting slice for the roadmap (§5) | Phases 21–48 |

---

## 5. Phases 21–48: proposed roadmap

Source: `docs/planning/PHASE_MAP.md`. **None of these has started**, so every row is
`Planned (proposed)` — the README already carries that status for all 28. What differs per
row is whether a specification exists, which is what makes a row startable.

`n/e` means the map records no estimate.

| Phase | Name | Type | Queue | Depends on | Spec | Est. days | Startable now? |
|---:|---|---|---|---|---|---|---|
| 21 | Supply-chain and CI hygiene | Hardening | S0 (A4) | none | `prompts/00_slice0_hygiene.md` (written) | 1-2 | **Yes — cheapest entry point** |
| 22 | Protocol discovery | Spike (read-only) | D1 | none | `prompts/01_fs001_discovery.md` (written) | n/e | **Yes — read-only** |
| 23 | Capability evidence + explainable route-decision record | Feature x2 | A-1 | 21 | FS-002 (to write) | 8 | Blocked on its spec; it is the hinge for 24, 25, 31, 33, 43 |
| 24 | Cost provenance and budget reconciliation | Feature | A-2 | 23 | FS-003 (to write) | 5 | No |
| 25 | Failure drills and circuit-breaker state | Feature | A-3 | 23 | FS-004 (to write) | 6 | No |
| 26 | Agent-protocol compatibility (`/v1/models`, Anthropic Messages, OpenAI Responses, streaming tool calls) | Feature | K-1..K-3 | 21, 22 | FS-001 (written) | 9+ | After 21 and 22 |
| 27 | Config-as-code policies and setup CLI | Feature | K-4 | 26 | FS-005 (to write) | 8 | No |
| 28 | Prompt-cache passthrough + OpenTelemetry export | Feature x2 | K-5 | 26 | FS-001 (M5) | 2-4 | After 26 |
| 29 | Harness discovery | Spike (read-only) | R-0 | 21, 22 | `harness-plane/prompts/21_*` | 2-3 | After 21 and 22 |
| 30 | SabiCrew: harness manifest v1 | Feature | R-1 | 26, 29 | FS-007 (H0, H1, H4) | 8-12 | No |
| 31 | SabiCrew: seats (keys, budgets, capability gate, telemetry, per-seat ledger) | Feature | R-2 | 30, 23, 24 | FS-007 (H2, H3, H5) | 10-15 | No |
| 32 | SabiCrew: Claude Code and Codex manifests | Feature | R-2b | 31, 26 | FS-007 (H6) | 3-5 | No |
| 33 | Memory trust boundary and poisoning defence | Feature | B-1 | 26, 23 | ADR-001 + FS-006 | 10 | No |
| 34 | Memory lifecycle controls | Feature | B-2 | 33 | FS-006 (to write) | 8 | No |
| 35 | Opt-in cross-client memory MVP | Feature | B-3 | 34 | FS-006 | 15 | No — **blocks 42 and therefore Phase 13** |
| 36 | SabiCrew: seat supervisor, isolated homes, journal and undo | Feature | R-3 | 32 | FS-008 (outline only) | 12-18 | No |
| 37 | SabiCrew: team spec, role guidance, shared memory | Feature | R-4 | 36, 33 | FS-008 (outline) | 6-10 | No |
| 38 | SabiCrew: OpenRig interop | Feature | R-5 | 36 | FS-008 (outline) | 4-6 | No |
| 39 | SabiCrew: community registry and conformance badges | Feature | R-6 | 30 | later FS | 4-6 | No |
| 40 | Tool-call firewall (controlled MCP proxy) | Feature | L-1 | 35 | later ADR | 15 | No |
| 41 | Local-model fallback | Feature | L-2 | 25 | later FS | n/e | No |
| 42 | Outcome capture API | Feature | L-3 | 35 | later FS | 7 | No — **this is what Phase 13.3 needs** |
| 43 | Shadow evaluation, synthetic harness only | Feature | L-4 | 23 | later FS | 10 | No |
| 44 | Durable offline queue | Feature | L-5 | 41 | later FS | 12 | No |
| 45 | SabiCrew: seat messaging and queues | Feature | L-6 | 37 | later ADR | n/e | No |
| 46 | SabiCrew: seat TUI or dashboard | Feature | L-7 | 36 | later | n/e | No |
| 47 | SabiCrew: sandboxed execution platforms | Feature | L-8 | 36 | later ADR | n/e | No |
| 48 | SabiCrew: remote hosts for seats | Feature | L-9 | 36 | later ADR | n/e | No |

### Reading of the roadmap

- **Only 21 and 22 are startable today.** Both have written specs and no dependencies.
  Phase 21 is 1-2 days and hardens what is already Complete (17, 19). Phase 22 is
  read-only discovery that Phase 26 needs.
- **23 is the hinge.** It feeds 24, 25, 31, 33 and 43. Seven phases cannot begin until
  FS-002 exists, so writing that spec is the highest-leverage non-code task on the board.
- **The SabiCrew cluster (30–32, 36–39, 45–48) is a chain**, 45-70 days end to end, and
  three of its specs are outlines or absent. It should not be started before 26.
- **Spec readiness is the real bottleneck, not effort.** FS-002, FS-003, FS-004, FS-005 and
  the FS-006 body are unwritten; phases depending on them are not estimable beyond the
  map's own figures.
- **Phase 13 is behind the roadmap, not in front of it.** Its dataset needs Phase 42, which
  needs 35, which needs 34, 33, 26 and 23. Anyone reading "Phase 13 in progress" as nearly
  done is reading it wrong.

---

## 6. Corrections to prior records

- The 2026-11-27 scorecard's "12 Complete" and "1123 passed" figures were measured on
  `feat/sabiroute-routing-foundation`, which is not trunk and lacks Phase 16 code.
- W3's closure note claimed base `968e0abc`; `git merge-base` returned `2072dbf`. The replay
  onto trunk is proven clean, but the original claim should not be quoted.
- Phase 16's earlier blocker (Tailscale stopped, client/daemon version skew) is resolved:
  both client and daemon are `1.104.1` and the backend is Running.
- `docs/planning/PHASE_MAP.md` contains an ID remapping table for phases 29-35; the rows
  above use the current numbering, not the superseded one.
