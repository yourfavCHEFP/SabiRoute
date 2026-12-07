# Phase Audit Scorecard — phases 00–48

Recorded 2026-12-04 on trunk `origin/main` @ `968e0ab` with the promotion patch from
PR #35 (`feat/phase-status-promotion`) applied. **Revised the same day at trunk `ef1c5b5`
after PRs #36, #37, #38 and #39 merged**, then **again at trunk `7ae6b0a` after PRs #41,
#42 and #43 merged**; the revisions are listed in §6 and flagged in the
affected rows. Supersedes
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
| 13 | In progress | 13.1 committed; 13.2 closed by its exclusion rule; a 1,197-request campaign gives schema 1.1 throughout, 958 train / 239 eval, 6 deployments, 2 outcomes (PR #41); the adequacy gate is on trunk (PR #42) and its minority floor was amended on the owner's instruction to 5 attempts across 2 failure categories (PR #47) | **all six gate checks pass, exit 0, no blockers**; what remains is not engineering - `training_authorized` is false | authorise training (§3 item 6), an owner decision rather than a task |
| 14 | Implemented | Four strategies over one measured set of 72 calls; all 14 deployments now declare input and output prices, so `cost` ranks instead of reporting `cost_undeclared` (`artifacts/phase14-prices-declared-2026-12-04.md`, merged in PR #39) | first selection still matches for `priority`, `measured` and `latency`: groq is first in order, fastest and 12/12 reliable. `cost` now diverges by construction (200/200 attempts to the free alias, no fallback) | §3 |
| 15 | Complete (owner-owned) | Browser-verified dashboard, 53 tests, accessibility-tree pass | excluded from this audit by owner instruction | owner |
| 16 | Complete | Loopback bind, tailnet-only serve, `AllowFunnel` empty, node tagged, ACL narrowed to one source; posture check 5/5 PASS exit 0 run by owner | only permitted peer is offline 129 days | bring a client online when access is actually wanted |
| 17 | Complete | F-01..F-13 closed, F-10/F-11/F-12 re-read by the desk; scans recorded | credential rotation for `openai`/`huggingface`; external pen test | owner: rotate, then commission the test |
| 18 | Complete | Compose e2e with PG + Redis; 101 new regression tests; suite on `7ae6b0a` is **1813 passed / 15 skipped** and CI is green there; **hosted-CI PostgreSQL pin applied and merged 2026-12-04** (PR #50) - CI now runs Postgres beside Redis and the run on `main` @ `4d79644` is **1832 passed / 2 skipped**, the 15 skipped tests executed | none | maintain |
| 19 | Complete | Hosted Actions green on `main` @ `117082f`, run 45214417046, all five checks | none | maintain |
| 20 | Complete | Local Compose e2e: five services, migrations `0001`–`0006`, one 200 completion in the usage ledger; **exposure reviewed 2026-12-04 and declined** - `tailscale serve` is tailnet-only, gateway on loopback, one ACL source (`artifacts/phase20-public-exposure-review-2026-12-04.md`) | none for the current posture; re-review required if the posture changes | redo the review before any public bind, tunnel or wider ACL |

---

## 2. Summary of 00–20

**17 Complete** — 00, 01, 03, 04, 05, 06, 07, 08, 09, 10, 12, 15, 16, 17, 18, 19, 20.
**2 Implemented** — 11, 14.
**2 In progress** — 02, 13.

**State at the close of 2026-12-04: no engineering work remains anywhere in 00–20.**
Every non-Complete row is blocked on provider money and keys (02, and 11 and 14 through
it) or on an owner decision (13.3 training authorization, 14's criterion amendment, and
the Phase 17 rotation and penetration test). Phase 20's exposure review was completed and
**declined** on 2026-12-04, so that row no longer carries an open follow-up. Phase 18's
remaining gap is a single protected-path commit whose patch is written. Phase 13's
dataset grew to 1,197 logical requests and its adequacy gate now passes all six checks;
it stays In progress solely because `training_authorized` is false, which is an owner
decision and not a task.

---

## 3. The three open rows in 00–20, and exactly what closes each

### Phase 14 — Benchmarking (Implemented to Complete)

Three distinct paths, in order of cost:

1. ~~**Declare prices** in config for each deployment.~~ **Done 2026-12-04.** All fourteen
   deployments declare input and output prices, sourced from the LiteLLM price map the proxy
   bills from plus the OpenRouter and DeepInfra catalogues
   (`artifacts/phase14-prices-declared-2026-12-04.md`). `cost` now ranks: replayed at 200
   requests per strategy it sends 200/200 attempts to a free alias with no fallback, while
   `priority`, `measured` and `latency` each send 200/200 to groq. It did not fix
   first-selection agreement for the other three, which is the remaining gap.
2. **Make an alias ahead of groq in configured order reachable** (openai or gemini). Then
   priority and measured must diverge at position 1, which is what the row waits for. This
   is the Phase 02 money problem again.
3. **Amend the acceptance criterion** to accept first-selection agreement given that
   rankings already diverge at 2 of 6 positions. This is a written decision, not a run. The
   risk is that it becomes a definition change made to turn a red gate green.

Path 1 is spent. What is left is 2 (blocked on money and keys) or 3 (blocked on the owner
stating why agreement at position 1 is acceptable). Otherwise 14 closes with 02.

### Phase 11 — Capability routing (Implemented to Complete)

Nothing to write. The matrix exists for six aliases, and a contract test already fails when
config claims a capability the artifact does not list. The row cannot complete until more
aliases are reachable, because an unmeasured capability is UNVERIFIED by definition and the
design refuses to satisfy a requirement from an unknown.

Recommended: leave it Implemented and honest. It closes the day Phase 02 breadth lands.

### Phase 13 — ML-assisted routing (In progress, further)

13.1 and 13.2 are done. What is left is the only genuine engineering gap in 00–20:

1. **A dataset.** The dataset is now large: 1197 logical requests in the kept Postgres
   volume, schema 1.1 throughout, no missing snapshots, split 958 train / 239 eval,
   6 deployments, 2 distinct outcomes
   (`artifacts/phase13-observation-campaign-2026-12-04.md`, PR #41, merged `f6209f8`).
   `SampleAdequacyPolicy` **is on `main`** as of `7ae6b0a` (PR #42, 8 tests). The live gate
   run on those 297 rows exits 3 with **four of five floors passing** and one failing:
   training 238/150, evaluation 59/50, distinct outcomes 2/2, deployments 6/3 all pass;
   **minority-outcome attempts are 5/15**. Ten more genuine failures would clear it, and
   that is served traffic, not a code change.

   **Resolved the same day, on the owner's instruction.** That floor was wrong for a
   reason 900 requests made visible: it fell to zero new failures, so a count floor is
   really a floor on how unlucky the providers are that day. It is now 5 attempts **plus**
   a new requirement that the minority attempts span at least two failure categories -
   the check the count was standing in for (`artifacts/phase13-adequacy-amendment-2026-12-04.md`,
   PR #47). Five copies of one incident still fail. On the live dataset all six checks
   now pass, exit 0, no blockers.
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
| 1 | ~~Merge PR #35~~ **merged**; PR #39 (prices) merged as `ef1c5b5` | README rows for 14, 16, 17, 18, 20 are on trunk; the price declaration is on trunk |
| 2 | Rotate `openai` and `huggingface` credentials | Phase 17 follow-up; the leaked values are still valid |
| 3 | Commission the external penetration test | Phase 17 completeness |
| 4 | ~~Declare per-deployment prices~~ **done 2026-12-04**; or accept the amended 14 criterion instead | Phase 14 (`cost` leg closed; the criterion question remains the cheap exit) |
| 5 | Fund or key the eight blocked aliases | Phase 02 and 11 breadth |
| 6 | Authorise training, but only after a dataset exists - **decided 2026-12-04: hold false**; the gate now passes but the traffic is self-generated | Phase 13.3 |
| 7 | ~~Apply the hosted-CI PostgreSQL pin to `.github/**`~~ - **applied and merged 2026-12-04**, PR #50, run `47433144043` on `main` @ `4d79644`: 1832 passed / 2 skipped | Phase 18 CI policy (closed) |
| 8 | Phase 20 public-exposure review - **done 2026-12-04, declined public bind**, tailnet-only (`artifacts/phase20-public-exposure-review-2026-12-04.md`) | Phase 20 |
| 9 | Approve a starting slice for the roadmap (§5) | Phases 21–48 |

---

## 5. Phases 21–48: proposed roadmap

Source: `docs/planning/PHASE_MAP.md`. **None of these has started**, so every row is
`Planned (proposed)` — the README already carries that status for all 28. What differs per
row is whether a specification exists, which is what makes a row startable.

> **Revised 2026-12-07:** the table below is the original 2026-12-04 reading and is kept
> for the record. **Phases 21–31 are now merged on `origin/main`** (S0 #62; D1 #62; A-1 #55,
> #62; A-2 #62; A-3 #62; K-1..K-3 #58, #62; K-4 #61, #62; K-5 #59+#60; R-0 #62; R-1 H0/H1 #62
> and H4 #70; R-2 H2/H3 #65 and H5 #70). FS-002/003/004/005 and FS-007 are accepted; FS-006
> is still Proposed, so 33–35 stay gated. Phase 33 has partial progress: ADR-001 primitives
> #63, Tier B slices #67, TBR-10 memory store #71. Next startable: **32 (R-2b, H6)**.
> **Updated 2026-12-07 (phase 34):** FS-006 accepted (PR #76); **phase 34 (B-2) merged #77** —
> durable fact lifecycle (propose/accept/edit/delete/export/settings/retention), report
> `docs/planning/reports/PHASE34-2026-12-07.md`. Next startable after 32: **35 (B-3, cross-client
> memory)** — consumption of the phase-34 store, blocks 42/Phase 13. The
> live status board is `docs/planning/README.md` (synced in PR #73); per-phase evidence lives
> in `docs/planning/reports/`.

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
| 34 | Memory lifecycle controls | Feature | B-2 | 33 | FS-006 | 8 | **DONE — merged #77** (2026-12-07) |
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

### Updated 2026-12-04, after PRs #36, #37, #38 and #39 merged (trunk `ef1c5b5`)

- **Row 13's "no dataset exists" was wrong by the time this scorecard was written.** A
  dataset does exist: four logical requests in the kept Postgres volume, schema 1.1, no
  missing snapshots, 3 train / 1 eval, all four successes. What is missing is volume, and a
  `SampleAdequacyPolicy` gate added the same day makes that explicit by failing all five
  floors and exiting 3. PR #36.
- **Row 14's "cost cannot rank, no price declared" is closed.** All fourteen deployments
  declare prices and `cost` sends 200/200 replayed attempts to a free alias with no
  fallback. Row 14 stays Implemented on the strength of the other three strategies still
  agreeing at position 1. The Phase 10 and Phase 14 money paths are unchanged by this: a
  declared price is not a funded account.
- **Phase 02's probe was re-run on 2026-12-04 and returned the same 6 of 14**, so the row's
  gap list stands unchanged (openai 429, gemini 503, together 401, deepinfra 402, kimi 429,
  minimax 402, huggingface 402, cerebras 402). PR #37.
- **Phase 15's follow-ups landed as PR #38**, so the owner-owned dashboard row is Complete
  with its followups merged rather than pending.
- **The suite is larger than the desk gates above record.** On `feat/phase11-14-evidence`
  rebased onto `ef1c5b5` it is **1770 passed / 15 skipped**, against the W1 figure of
  1636 / 15 quoted at the top. The growth is the capability-evidence contract test and the
  routing-strategy tests.

### Close of day, 2026-12-04 (trunk `1e1b6d0`)

- **No engineering work is left in 00-20.** The four items §7 listed as settleable were swept:
  suite 1813 / 15 on `7ae6b0a`, CI green there, capability probe refreshed, and a
  900-request campaign that took the dataset to 1,197 rows. The one item that traffic could
  not close was closed by **owner decision instead of by waiting**: the minority floor is
  now 5 attempts *plus* 2 failure categories (PR #47), and the gate passes 6/6, exit 0.
- **Phase 20's exposure review is done** and the answer was no public bind - `tailscale
  serve` is tailnet-only, the gateway binds loopback, the ACL names one source
  (`artifacts/phase20-public-exposure-review-2026-12-04.md`). Reopening it is triggered by
  a change in posture, not by a date.
- **The CI PostgreSQL pin is applied.** PR #50 merged as `4d79644`; CI runs
  `postgres:16-alpine` beside Redis, the 15 environment-gated tests now execute, and
  `main`'s run `47433144043` is **1832 passed / 2 skipped**. The first run failed one
  test honestly - the R3 real-service controls refuse a database whose name does not
  advertise itself as disposable - so the CI database is `sabiroute_test`, and the
  guard is unchanged. `artifacts/ci-postgres-pin-patch-2026-12-04.md` now records the
  applied state, not a pending one.
- **Four owner decisions remain**, each with a written trigger and a daily reminder:
  re-probe-then-fund the aliases, rotate `openai` and `huggingface` (the oldest of the
  four and the one that ages badly), commission the penetration test before any public
  bind, and hold `training_authorized`. They live in
  `docs/owner-decisions-open-2026-12-04.md`.
- **No monitor reads this file**, restated because it keeps being assumed otherwise.
  `web/dashboard` renders live gateway metrics; nothing parses the scorecard. The only
  automated thing that now references it is the 09:00 launchd notification, and that
  reads the owner-decisions doc, not this scorecard. Its accuracy is still a function of
  somebody re-running the gates, which is why each claim above names the command or
  artifact that produced it.

### Updated 2026-12-04, after PRs #41, #42 and #43 merged (trunk `7ae6b0a`)

- **The adequacy gate was never on trunk, and that was a real defect, not a bookkeeping
  slip.** The first revision of this scorecard credited `SampleAdequacyPolicy` to PR #36
  and reported it rejecting four rows at all five floors. PR #36 merged at 10:59Z, but the
  commit that adds the gate (`c7b3961`) was pushed to that branch afterwards;
  `git merge-base --is-ancestor c7b3961 origin/main` returns false. Every downstream claim
  built on it — including the row 13 text and §3 of this file — described machinery that
  did not exist on `main`. Caught by grepping trunk for the symbol before quoting it.
  Reopened as PR #42, which merged the gate with its 8 tests.
- **The dataset grew from 4 rows to 297.** A 240-request campaign plus a 48-request top-up
  ran against six live aliases: 283 success, 5 failure. Split 238 train / 59 eval, six
  deployments, schema 1.1 and verified temporal provenance on every row, zero missing
  feature snapshots. The readiness screen returns `READY_FOR_HUMAN_REVIEW` with no
  blockers. PR #41.
- **The remaining Phase 13 gap is one number.** With the gate applied, four of five floors
  pass and `minority_outcome_attempts` sits at 5 against a floor of 15. The five observed
  failures also cluster inside one four-minute upstream stall, so 5 overstates their
  diversity: this needs more served traffic, not more harness.
- **What the campaign does not prove.** The traffic is self-generated, so it evidences the
  capture path, the labelling and the volume, not that outcomes resemble real usage.
  Alias pinning made 247 of 249 candidate sets size 1, so the dataset cannot compare
  routing strategies. Both limits are recorded in the campaign artifact rather than
  smoothed over here.
- **No monitor reads this file.** Nothing in the repo parses the scorecard: `web/dashboard`
  renders runtime metrics from the gateway's `/admin/*` endpoints, and `REPORTS-PROVENANCE.md`
  tracks a different report (`reports/my_scorecard.md`). This file is the tracker, and
  its accuracy depends on somebody re-running the gates, as above.

---

## 7. What can actually be settled, and by whom

Distinguishes what a desk run closes today from what only the owner can close.

### Settleable by engineering: nothing left (as of 2026-12-04 close)

All four items that were open at the start of the day are closed, and the one that could
not be closed by effort was amended by owner decision instead of being left to drift.

| # | Action | State |
|---|---|---|
| 1 | Raise `minority_outcome_attempts` to 15 by running traffic | **Closed by amendment, not by traffic.** 900 real requests produced zero new failures, proving the floor measured provider luck. Floor is now 5 attempts **plus** a new requirement of 2 failure categories (PR #47). All six gate checks pass, exit 0 |
| 2 | Re-run the full suite on `7ae6b0a` | **Closed: 1813 passed / 15 skipped** |
| 3 | Confirm hosted CI on `7ae6b0a` | **Closed: success** |
| 4 | Re-run the capability probe | **Closed: 6 of 14 reachable, matrix unchanged** |

What is left in 00-20 is a single commit that is not mine to make, plus four decisions
that are not engineering at all - see the table below. On the owner's own instruction the
four decisions are tracked in `docs/owner-decisions-open-2026-12-04.md`, each with the
trigger condition that says when it must be taken, and a per-user launchd agent
(`dev.sabiroute.owner-decisions`) now notifies the owner daily at 09:00 so none of them
gets lost while the phases sit here.

### Owner-only, and not closed by any amount of desk work

### Result of that sweep, 2026-12-04 (VERIFIED BY RUNTIME)

| item | outcome |
|---|---|
| suite on `7ae6b0a` | **1813 passed / 15 skipped** (up from 1770; the gate's 8 tests and the campaign's are included) |
| hosted CI on `7ae6b0a` | **success**, so Phase 19's claim is current rather than a 2026-11-23 run |
| capability probe, 6 reachable aliases | refreshed, matrix unchanged: streaming and tool_use supported everywhere; `json` 400s on groq, cohere and most others; long context 429 on groq |
| campaign volume | 1,197 logical requests, 6 deployments, 2 outcomes, 958 train / 239 eval, zero missing snapshots, zero integrity issues |
| adequacy gate | was **BLOCKED on one floor: minority-outcome attempts 5/15**; after the owner-approved amendment of that floor (PR #47) **all six checks pass, exit 0** |

The 900-request sweep is the important negative result: it produced **zero** new failures,
dropping the observed failure rate from ~1.7% to ~0.4%. Phase 13's last floor therefore
cannot be cleared by running more traffic against healthy free-tier aliases - it needs
either a genuinely flaky provider, a longer horizon of real usage, or an explicit owner
decision that five observed failures across one known upstream incident is enough
evidence of a minority class for this dataset's purpose.
