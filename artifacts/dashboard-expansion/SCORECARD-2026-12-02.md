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

The console renders in the spec's region order, with the map directly above the
request list. It is not certified: no live authenticated render exists, and §2,
part of §8, and §10 remain open. Nothing is merged. `main` is untouched.

---

## 1. Scorecard

| Track | Done | Partial | Not started | Blocked |
|---|---|---|---|---|
| Dashboard expansion (register 1) | Stages 1–4 | Stage 5 Build | — | — |
| Planning slices (register 2) | — | — | S0, D1, A, Kit, B | Later (deferred) |
| Stage-5 UI conformance | §1, §3, §4, §5, §6, §7, §9 | §2, §8, §10 | — | — |
| Accessibility (§8 A-A checks) | A-A7, A-A9, A-A10 | A-A11 partial; A-A1–A-A6, A-A8, A-A12, A-A13 open | — | — |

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
| Slice B UI, accessibility (§8) | PARTIAL — A-A7, A-A9, A-A10 landed; A-A11 partial (nav + `.btn` only) |
| Slice B UI, home layout (§3) | DONE (static) — Region 1 built and the panel order restructured to the spec; stat-triad removal still open |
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
| 3 | Home layout | DONE (static) | dimensions: 1180px page, 232px rail (the audit's "236" is wrong — the spec's diagram and prose both say 232), 24px gutter, breaks at 1024/900/640, Region 4 restacks to one column below 1024. **Order follows §3** (owner-approved 2026-12-02): Region 1 `StatusLine` + `AsOf`; Region 2 topology hero with its filter and detail strip; Region 3 recent requests full width **directly beneath the map**, requesting the spec's 10 rows explicitly rather than the server's default 20; Region 4 daily strip (2fr) beside quick start (1fr). The stale "spec section 1 order" comment is gone, and `.home-row.two` is the spec's 2fr/1fr rather than 60/40. **Residual decision:** the stat triad still renders, now below Region 4, because §3 argues for a sentence *instead of* a triad but never orders it removed; deleting it is a one-way door and stays the owner's call. **Second residual:** a tokens figure sourced from `/admin/usage` still renders on Home, in the tail; it carries the required "since process start" caption, but §3's layout says no `/admin/usage` figure appears on Home at all. Pinned by `test_home_follows_the_spec_region_order` (mutation-checked) |
| 4 | Count-bearing map filter | DONE | — |
| 5 | Daily column strip | DONE (static) | densification and the left edge match §5.3; per-column accessible names and arrow-key navigation landed in `5150cfe` (one tab stop, Left/Right/Home/End, focused day echoed in a fixed `aria-live` line). Fixes a latent defect: the old column title read a hoisted `total`, so every column announced the last day's count. Four mutation-checked contracts. Still open and tracked in §10: the left-edge truncation contract |
| 6 | Freshness / Stale | DONE (static) | all panels dated, retention split, C11 built (commit `feat(console): render unreachable panels as unknown, not zero`); no live render |
| 7 | Detail strip / unreachable | DONE (static) | `aria-atomic`, PINNED caption (`98cf064`); C11 panel (commit `feat(console): render unreachable panels as unknown, not zero`) |
| 8 | Accessibility | PARTIAL | landed: **A-A7** (`#stage` drops `aria-live` at init, so the fixed detail strip is the map's one announcer), **A-A9** (reduced-transparency and more-contrast recomposite composite fills through `color-mix`, keeping the hue channel), **A-A10** (≤380px reflow collapses both grids to one column and lets the spine fill the width), **A-A11 partial** (44px floor on `.nav-item` and `.btn`; 44px padded hit area on the 34px spine node). **A-A11 is not closed:** the map-filter radios and usage-window controls are uncovered, and the static test pins selectors, not an inventory. Also open: A-A1, A-A2, A-A3, A-A4, A-A5, A-A6, A-A8, A-A12, A-A13 |
| 9 | API contract | DONE | — |
| 10 | Open items | PARTIAL | **item 1 stated:** `POLL_MS = 15000`, `STALE_AFTER_MS = POLL_MS * 2` (30 s) — pinned by contract. **item 3 verified:** the empty ledger says "The ledger begins with the first request.", distinguishes an empty *window* from an empty *ledger*, states whether the left edge has started, and keeps unavailable / 422 / empty as three separate messages — pinned by contract. **Still open:** the truncation contract (needs a decision), and `serving=healthy` vs `available` (**owner's call**, §10 item 2: one predicate, two labels, may never disagree) |

---

## 5. Accessibility findings

| ID | Finding | Severity | Status |
|---|---|---|---|
| P1-1 | `#stage` is a polite live region, rebuilt every poll | access-breaking | DONE — `aria-live` is removed at init; the detail strip announces |
| P1-2 | The rebuild destroys keyboard focus | access-breaking | OPEN — the stage is still rebuilt wholesale every 15s |
| P2-3 | Light-scheme colour literals; missing tokens | medium | DONE — §1 sweep, plus a `prefers-contrast: more` token block |
| P2-4 | Lifecycle dialog: focus on destructive action, no trap, no restore | medium | CLASSIFIED ONLY — D-08 says the control is out of scope |
| P2-5 | Chart has no text alternative; colour-only, 2.40:1 / 1.28:1 | medium | DONE — per-column names and arrow-key echo, `5150cfe` |
| P2-6 | Topology strip churns on hover | low | OPEN |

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
| `qitem-20261202043005-b6e037bed2d9882a` — C1 `StatusLine` + C8 `AsOf` | dev-design@factory | **done** — 7 contracts |
| `qitem-20261202043105-d1075202243dd598` — §8 A-A7/A-A9/A-A10/A-A11 | dev-build@factory | **done** — 4 contracts |
| `qitem-s5-a11y-qa-20261202` — verify the six fixes by keyboard + a11y tree | dev-qa@factory | **blocked** — never ran |
| `qitem-s5-a11y-build-20261202` — the original six-finding build | dev-build@factory | **blocked** on the owner's D-08 ruling |
| `qitem-slice0-hygiene-20261202` | dev-build@factory | **blocked** on external inputs the agent cannot invent |
| `qitem-d1-fs001-discovery-20261202` | orch-advisor@factory | in progress; a recovery row says it stalled |
| `qitem-sliceA-specs-20261202` | dev-design@factory | **done** — FS-002/003/004 written, status `Proposed` |

Two owner decisions now gate the accessibility line [V]:

1. **D-08 lifecycle ruling.** The console still renders Restart / Shut down,
   default-enabled, in a slice D-08 declares read-only. The build row will not
   move past it: remove the controls, or keep and secure them.
2. **Slice-0 inputs.** Target tree, the Action SHAs to pin, the uv image
   digest, and the LiteLLM version floor.

`review-r2@factory` is out of service with `provider_auth_error`; nothing is
routed to it. Every other seat is `idle` with `needsInput 0` [V].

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

Gate evidence at the 2026-12-02 accessibility landing: `pytest tests/ -q`
returns **1609 passed, 15 skipped, exit 0** [V]. The 15 skips are the
`SABIROUTE_TEST_REDIS_URL` / `SABIROUTE_TEST_PG_URL` environment gates, none a
contract skip.

No authenticated render of the console has ever been captured against a live
gateway [U]. Every conformance verdict above is static reading plus headless
`TestClient` assertions — [V] for the server, not for the page as an operator
sees it. The accessibility work is being verified by keyboard and
accessibility-tree evidence, still not by a real screen reader.

---

## 10. What remains for Phase 15

Ordered by what unblocks the most, not by section number.

**Blocking the word "Complete" (CLAUDE.md §11: implemented + tested +
live-verified):**

1. **A live authenticated render** [U]. Nothing here has been captured against a
   real gateway. More static work cannot close this.
2. **A real screen-reader pass** [U]. Keyboard and a11y-tree evidence is not
   NVDA or VoiceOver.
3. **D-08 lifecycle ruling** [V]. Owner decision; blocks
   `qitem-s5-a11y-build-20261202`.

**Build work still open:**

4. **Stat-triad removal** [V — owner's call]. §3 argues for the sentence
   instead of a triad, and the triad now sits below Region 4 rather than in the
   reading path. Nothing is deleted; the call is whether it should go.
5. **A-A11 completion** [V]. 44px covers `.nav-item` and `.btn` only. Map-filter
   radios, usage-window controls and row actions are uncovered, and a static
   test cannot prove an inventory.
6. **A-A1, A-A2, A-A3, A-A4, A-A5, A-A6, A-A8, A-A13** [U]. Not attempted.
   A-A5 needs contrast measured in light and dark independently; it never has
   been.
7. **A-A12 / A-T1** [V]. Run the A-T1 grep: no `rgba(` or hex outside the three
   token scopes. §1's sweep covered colour literals, not a formal A-T1 pass.
8. **§2 component conformance** [V]. The inventory exists. C1 and C8 are now
   built. C13 `ThemeToggle` is still unbuilt and still undecided — §3's diagram
   gives it no place, and A-A5 would have to be verified in both themes it
   introduces.
9. **§10 truncation contract** [V]. The left-edge contract is stated; the
   "response says truncated" footer is not decided.
10. **§10 `serving=healthy` vs `available`** [V]. Owner's call. One predicate
    with two labels must never disagree. Recommended: `healthy`, because
    `available` can be true while a deployment is recovering from cooldown.
11. **P1-2 focus destroyed on every poll** [V]. The stage is still rebuilt
    wholesale, so a focused control loses focus every 15s. Removing `aria-live`
    does not fix this.

**Housekeeping:**

12. `docs/planning/APPROVALS.md` status lines still read `Proposed` and the
    checkboxes are unchecked. Agents may not edit either.
13. `console-merge-20261201` is **12 commits ahead of `38dd272` at `2db044b`**
    [V]; the docs commit recording this sits on top. Nothing is pushed. A push
    needs fresh owner authorization.
