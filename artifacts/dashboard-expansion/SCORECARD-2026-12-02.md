# SabiRoute scorecard — 2026-12-02

Living status document. Update it whenever a slice changes state; do not let it
drift from the tree.

Evidence labels: [V] verified in the tree or by command output this session ·
[W] reported elsewhere, spot-checked · [I] inference · [U] unknown.

Branch of record for the console: `console-merge-20261201` at `38dd272`
(`review/dashboard-expansion-20261201`, pushed). Planning tree: main checkout
`feat/sabiroute-routing-foundation` at `fd78413`.

---

## 0. The one-line picture

The console renders; it is not yet conformant and not yet accessible. The
planning register is signed as of today and the first three slices are
dispatched. Nothing is merged. `main` is untouched.

---

## 1. Scorecard

| Track | Done | Partial | Not started | Blocked |
|---|---|---|---|---|
| Dashboard expansion (register 1) | Stages 1–4 | Stage 5 Build | — | — |
| Planning slices (register 2) | — | — | S0, D1, A, Kit, B | Later (deferred) |
| Stage-5 UI conformance | §1, §4, §5, §6, §7, §9 | §2, §3, §8, §10 | — | — |
| Accessibility (six findings) | — | build in progress | QA | — |

---

## 2. Register 1 — dashboard expansion stages

| Stage | Status | Evidence |
|---|---|---|
| 1 Investigation | DONE | `STAGE-1-INVESTIGATION-2026-11-30.md` |
| 2 Three blind assessments | DONE | `STAGE-2-ASSESSMENT-{DESIGN,ADVISOR,BUILD}` |
| 3 Joint agreement | DONE | `STAGE-3-AGREEMENT`, Decisions 1–3, D-07/D-08 |
| 4 Owner approval | DONE | D-07/D-08 recorded in `SCOPE_v1.md` |
| 5 Build | PARTIAL | backend landed `fd78413`; UI in progress |

Stage 5 splits into:

| Part | Status |
|---|---|
| Slice A backend (read-only usage analytics) | DONE — `fd78413`, endpoint tests |
| Slice B UI, D-07 map filter (§4) | DONE |
| Slice B UI, daily column strip (§5) | DONE (static) — keyboard nav and echo landed `5150cfe`; truncation footer still open (§10) |
| Slice B UI, freshness/Stale (§6) | DONE — every data panel dated since `fe1..38dd272`; Unreachable panel open |
| Slice B UI, detail strip / unreachable (§7) | PARTIAL |
| Slice B UI, accessibility (§8) | IN PROGRESS — dispatched 2026-12-02 |
| Slice B UI, home layout (§3) | NOT STARTED — AlertBadge absent |
| Slice B UI, token layer (§1) | PARTIAL |
| Slice B UI, component inventory (§2) | PARTIAL |
| Slice B UI, API contract (§9) | DONE |

---

## 3. Register 2 — planning slices

`docs/planning/APPROVALS.md` carries **owner signatures dated 2026-12-02** on
all three documents [V, main checkout]. Two mechanical steps are still open:
the checkboxes are unchecked, and the document status lines still read
`Proposed` [V]. Agents may not edit either, so these wait on the owner.

| Document | Signature | Status line | Checkboxes |
|---|---|---|---|
| `SCOPE_v1.md` | signed 2026-12-02 | still `Proposed` | unchecked |
| `ADR-001` | signed 2026-12-02 | still `Proposed` | unchecked |
| `FS-001` | signed 2026-12-02, condition: re-estimate after discovery | still `Proposed` | unchecked |

| Slice | Contents | Status today |
|---|---|---|
| S0 | A4 Phase 0 hygiene | DISPATCHED — was not started |
| D1 | FS-001 discovery (read-only) | DISPATCHED — was not started |
| A | Features 1–4; specs FS-002/003/004 | DISPATCHED (Part 1, specs only) |
| A-2, A-3 | Cost provenance, failure drills | BLOCKED on A-1 / FS-002 |
| Kit | A1–A3 + feature 9 | NOT STARTED |
| B | Memory (features 5, 8, 6) | NOT STARTED |
| Later | Features 10, 7, 11, 12, local models | DEFERRED by owner |

The name "Slice A/B" collides between the two registers. Above it means the
planning slices; in §2 it means dashboard backend and UI.

---

## 4. Stage-5 UI conformance (§1–§10)

Source: `STAGE-5-CONFORMANCE-AUDIT-2026-12-01.md` plus the 2026-12-02 batch.

| § | Area | Verdict | What remains |
|---|---|---|---|
| 1 | Token layer | DONE (static) | the literal/alpha sweep is complete: **0** colour literals remain outside token declarations (verified by grep over `dashboard.css`). 55 `rgba()` and the stray hex were hoisted into `:root` under role names (`--lime-edge`, `--bad-node-edge`, `--scrim`, `--ink-01`…). Safe because those literals sat in *component* rules, so they were already theme-agnostic; theme-specific values such as `--lime-dim` stay per-theme |
| 2 | Component inventory | PARTIAL — inventory complete, conformance not | `COMPONENT-INVENTORY-2026-12-02.md` replaces "incomplete inventory". It finds C1 `StatusLine` and C13 `ThemeToggle` unbuilt, 8 more components short a named state, and 14 spec/code disagreements. §2 cannot close on an inventory alone |
| 3 | Home layout | PARTIAL | dimensions landed: 1180px page, 232px rail (the audit's "236" is wrong — the spec's diagram and prose both say 232), 24px gutter, breaks at 1024/900/640, Region 4 restacks below 1024 (corrected a source-order bug where the media rule preceded the base rule). **Open: the spec's Region 1–4 panel order.** The code cites a stale "spec section 1 order", and §3 would move every panel plus replace the stat triad with a C1 sentence — a design change that needs a decision, not a guess |
| 4 | Count-bearing map filter | DONE | — |
| 5 | Daily column strip | DONE (static) | densification and the left edge match §5.3; per-column accessible names and arrow-key navigation landed in `5150cfe` (one tab stop, Left/Right/Home/End, focused day echoed in a fixed `aria-live` line). Fixes a latent defect: the old column title read a hoisted `total`, so every column announced the last day's count. Four mutation-checked contracts. Still open and tracked in §10: the left-edge truncation contract |
| 6 | Freshness / Stale | DONE (static) | all panels dated, retention split, C11 built (commit `feat(console): render unreachable panels as unknown, not zero`); no live render |
| 7 | Detail strip / unreachable | DONE (static) | `aria-atomic`, PINNED caption (`98cf064`); C11 panel (commit `feat(console): render unreachable panels as unknown, not zero`) |
| 8 | Accessibility | PARTIAL | six findings dispatched |
| 9 | API contract | DONE | — |
| 10 | Open items | PARTIAL | **item 1 stated:** `POLL_MS = 15000`, `STALE_AFTER_MS = POLL_MS * 2` (30 s) — pinned by contract. **item 3 verified:** the empty ledger says "The ledger begins with the first request.", distinguishes an empty *window* from an empty *ledger*, states whether the left edge has started, and keeps unavailable / 422 / empty as three separate messages — pinned by contract. **Still open:** the truncation contract (needs a decision), and `serving=healthy` vs `available` (**owner's call**, §10 item 2: one predicate, two labels, may never disagree) |

---

## 5. Accessibility findings

| ID | Finding | Severity | Status |
|---|---|---|---|
| P1-1 | `#stage` is a polite live region, rebuilt every poll | access-breaking | in build |
| P1-2 | The rebuild destroys keyboard focus | access-breaking | in build |
| P2-3 | Light-scheme colour literals; missing tokens | medium | in build |
| P2-4 | Lifecycle dialog: focus on destructive action, no trap, no restore | medium | in build as a **classification**; D-08 says the control is out of scope |
| P2-5 | Chart has no text alternative; colour-only, 2.40:1 / 1.28:1 | medium | in build |
| P2-6 | Topology strip churns on hover | low | in build |

---

## 6. Phase table (00–20)

Reproduced from `CLAUDE.md` §11, which is a snapshot. Where it disagrees with
the tree, the tree wins and both should be corrected.

```
00 Architecture & Environment   Complete
01 Basic LiteLLM Gateway        Complete — fallback tested only
02 Provider Expansion           In progress — 3 of 14 aliases have runtime evidence
03 Model Registry               Complete
04 Virtual Models               Complete
05 Fallback Engine              Implemented — no live failure-injection evidence
06 Health Monitoring            Implemented — passive cooldown only
07 Observability                Implemented
08 PostgreSQL                   Complete — exercised by the documented run
09 Authentication & API Keys    Complete — exercised on that run
10 Budgets & Rate Limits        Implemented — live rejection paths not exercised
11 Routing Intelligence         Implemented — capability evidence incomplete
12 Model Scoring                Implemented — benchmark evidence synthetic
13 ML Router                    BLOCKED — training not authorized
14 Benchmarking                 Planned
15 Admin Dashboard              In progress — D-08 overrides the BUILD_MAP gate
16 Remote Access / Tailscale    Planned
17 Security Hardening           Planned
18 Testing & Regression         Planned
19 CI/CD                        Implemented — hosted run unverified
20 Production Architecture      Planned
```

Phase 15 is the one row this scorecard changes relative to `CLAUDE.md`: D-08
orders the dashboard built now, and it is.

---

## 7. Running right now

| Row | Seat | State |
|---|---|---|
| `qitem-s5-a11y-build-20261202` | dev-build@factory | in progress, **held at a permission prompt** |
| `qitem-s5-a11y-qa-20261202` | dev-qa@factory | blocked on the build |
| `qitem-slice0-hygiene-20261202` | dev-build@factory | queued behind the accessibility build |
| `qitem-d1-fs001-discovery-20261202` | orch-advisor@factory | picked up |
| `qitem-sliceA-specs-20261202` | dev-design@factory | picked up |

**Blocker [V]:** `dev-build@factory` reports `needs-input x1, permission_prompt`
with 7 work items. The accessibility build cannot advance until that prompt is
answered. Only the owner can answer it: open the rig TUI (`rig tui`, attention
view) or Steering. An agent must not type into a permission prompt on the
owner's behalf.

`review-r2@factory` is out of service with `provider_auth_error`; nothing is
routed to it.

---

## 8. How to refresh this

```bash
rig ps --nodes --rig factory
rig queue list | jq -r '.[] | "\(.state)\t\(.destinationSession)\t\(.summary)"'
git log --oneline -5
./.venv/bin/python -m pytest tests/ -q | tail -3
```

---

## 9. What remains unverified

Gate evidence at `98cf064`, run 2026-12-02: `pytest tests/ -q` returns
**1587 passed, 15 skipped, exit 0** [V]. The 15 skips are the
`SABIROUTE_TEST_REDIS_URL` / `SABIROUTE_TEST_PG_URL` environment gates, none a
contract skip.

No authenticated render of the console has ever been captured against a live
gateway [U]. Every conformance verdict above is static reading plus headless
`TestClient` assertions — [V] for the server, not for the page as an operator
sees it. The accessibility work is being verified by keyboard and
accessibility-tree evidence, still not by a real screen reader.
